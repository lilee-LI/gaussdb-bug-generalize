#!/usr/bin/env python3
"""
Deterministic seed-context extractor (v3.0) for gaussdb-bug-generalize skill.
Zero third-party dependencies (Python 3 stdlib only).

Upgrades in v3.0:
- Filters #ifdef / build-flag / error-code macro noise (ENABLE_*, USE_*, HAVE_*, PGXC,
  ERRCODE_*, MOD_*) from top_diff_identifiers and caller_cooccurrence unless no domain
  symbols exist.
- Adds anchors.fallback_body_identifiers for tiny/1-line diffs (e.g. `+ return true;`)
  by inspecting the modified function body around the hunk.
- Embeds pre_fix_calibration_snippets (pre-fix code around top substantive hunks) so
  Stage 1 calibration needs zero extra git-show calls.
- Embeds matched_invariants from memory/learned-invariants.json (--with-invariants default
  True) so Stage 0 completes in ONE single command.
"""

import argparse
import collections
import json
import os
import re
import subprocess
import sys
from pathlib import Path


SRC_EXTS = (".c", ".cpp", ".cc", ".h", ".hpp", ".l", ".y")

CPP_STOPWORDS = {
    "if", "else", "for", "while", "switch", "case", "return", "break", "continue",
    "static", "const", "void", "int", "bool", "char", "uint32", "uint16", "uint64",
    "int32", "int64", "short", "long", "double", "float", "true", "false", "NULL",
    "nullptr", "struct", "class", "enum", "sizeof", "auto", "unsigned", "signed",
    "default", "goto", "new", "delete", "this", "public", "private", "protected",
    "Assert", "ereport", "errmsg", "errdetail", "errcause", "erraction", "errcode",
    "errmodule", "errhint", "ERROR", "WARNING", "DEBUG1", "DEBUG2", "LOG", "COMMERROR",
    "inline", "extern", "typedef", "size_t", "uint", "node", "state", "value",
    "context", "extra", "newval", "conf", "gconf", "name", "type", "flag", "list",
    "Datum", "Pointer", "catch", "throw", "try", "const_cast", "static_cast",
    "reinterpret_cast", "dynamic_cast", "strlen", "strcmp", "strcasecmp", "pg_strcasecmp",
    "pfree", "pfree_ext", "palloc", "palloc0", "memcpy_s", "memset_s", "securec_check",
    "ifdef", "ifndef", "endif", "define", "undef", "defined", "elif",
}

CONTROL_KEYWORDS = {"if", "for", "while", "switch", "catch", "else", "return", "sizeof", "defined"}

MACRO_NOISE_PREFIXES = ("ENABLE_", "USE_", "HAVE_", "ERRCODE_", "MOD_", "Assert")
MACRO_NOISE_EXACT = {"PGXC", "WIN32", "DEBUG", "DEBUG1", "DEBUG2", "DEBUG5", "ONLINE_DDL_LOG_LEVEL"}

FUNC_DEF_RE = re.compile(
    r"^\s*(?:(?:static|inline|virtual|extern|const|constexpr|unsigned|signed)\s+)*"
    r"[A-Za-z_][A-Za-z0-9_:*&<>\s]*?\b([A-Za-z_~][A-Za-z0-9_:~]*)\s*\([^;]*$"
)


def is_macro_noise(tok: str) -> bool:
    if tok in MACRO_NOISE_EXACT:
        return True
    return any(tok.startswith(p) for p in MACRO_NOISE_PREFIXES)


def run_git(repo: str, args: list[str], timeout: int = 30) -> str:
    proc = subprocess.run(
        ["git", "-C", repo] + args,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {proc.stderr.strip()}")
    return proc.stdout


def load_symmetry_map(skill_dir: Path) -> dict:
    map_path = skill_dir / "references" / "kernel-symmetry-map.json"
    if not map_path.exists():
        return {"families": [], "lifecycle_checklists": []}
    with map_path.open("r", encoding="utf-8") as f:
        return json.load(f)


def match_symmetry_families(changed_files: list[str], sym_map: dict, repo: str) -> list[dict]:
    matched = []
    norm_changed = [p.replace("\\", "/") for p in changed_files]
    for fam in sym_map.get("families", []):
        fam_paths = [p.replace("\\", "/") for p in fam.get("paths", [])]
        sib_files = [p.replace("\\", "/") for p in fam.get("sibling_files", [])]
        all_triggers = fam_paths + sib_files
        hit = any(
            cf == tp or cf.startswith(tp.rstrip("/") + "/")
            for cf in norm_changed
            for tp in all_triggers
        )
        if hit:
            existing_siblings = [tp for tp in all_triggers if (Path(repo) / tp).exists()]
            matched.append({
                "id": fam["id"],
                "name": fam["name"],
                "hint": fam["hint"],
                "existing_sibling_paths": existing_siblings,
            })
    return matched


def query_matched_invariants(skill_dir: Path, matched_families: list[dict], changed_files: list[str]) -> list[dict]:
    inv_path = skill_dir / "memory" / "learned-invariants.json"
    if not inv_path.exists():
        return []
    try:
        data = json.loads(inv_path.read_text(encoding="utf-8"))
    except Exception:
        return []

    tokens: set[str] = set()
    for fam in matched_families:
        tokens.add(fam["id"].lower())
    for cf in changed_files:
        for part in Path(cf.replace("\\", "/")).parts:
            stem = Path(part).stem.lower()
            if len(stem) >= 3 and stem not in {"src", "cpp", "include", "common", "backend", "gausskernel"}:
                tokens.add(stem)

    out = []
    for inv in data.get("invariants", []):
        subs = [s.lower() for s in inv.get("subsystems", [])]
        if "global" in subs or any(tok in sub or sub in tok for tok in tokens for sub in subs):
            out.append(inv)
    return out


def strip_comments_and_strings(line: str, in_block_comment: bool) -> tuple[str, bool]:
    """Strip C/C++ block/line comments and string/char literals from a single source line."""
    out: list[str] = []
    i = 0
    n = len(line)
    in_string = False
    in_char = False

    while i < n:
        ch = line[i]
        nxt = line[i + 1] if i + 1 < n else ""

        if in_block_comment:
            if ch == "*" and nxt == "/":
                in_block_comment = False
                i += 2
            else:
                i += 1
            continue

        if in_string:
            if ch == "\\" and i + 1 < n:
                i += 2
            elif ch == '"':
                in_string = False
                i += 1
            else:
                i += 1
            continue

        if in_char:
            if ch == "\\" and i + 1 < n:
                i += 2
            elif ch == "'":
                in_char = False
                i += 1
            else:
                i += 1
            continue

        if ch == "/" and nxt == "*":
            in_block_comment = True
            i += 2
        elif ch == "/" and nxt == "/":
            break
        elif ch == '"':
            in_string = True
            out.append(" ")
            i += 1
        elif ch == "'":
            in_char = True
            out.append(" ")
            i += 1
        else:
            out.append(ch)
            i += 1

    cleaned = "".join(out)
    if re.match(r"^\s*\*(?!\s*=)", cleaned):
        cleaned = ""
    return cleaned, in_block_comment


def extract_func_name_from_sig(sig: str) -> str | None:
    m = re.search(r"([A-Za-z_~][A-Za-z0-9_:~]*)\s*\(", sig)
    if not m:
        return None
    fname = m.group(1).split("::")[-1]
    if len(fname) < 4 or fname in CPP_STOPWORDS or fname in CONTROL_KEYWORDS:
        return None
    return fname


def detect_added_func_def(code_line: str) -> str | None:
    """Detect a newly added C/C++ function definition header line."""
    stripped = code_line.strip()
    if not stripped or stripped.endswith(";") or stripped.startswith("#"):
        return None
    m = FUNC_DEF_RE.match(stripped)
    if not m:
        return None
    raw_name = m.group(1).split("::")[-1]
    if len(raw_name) < 4 or raw_name in CPP_STOPWORDS or raw_name in CONTROL_KEYWORDS:
        return None
    if raw_name.isupper():
        return None
    return raw_name


def finalize_hunk(
    hunk: dict | None,
    hunk_spans: list[dict],
    hunk_funcs: list[str],
    added_func_names: list[str],
    header_func_names: list[str],
    hunk_diff_snippets: list[dict],
) -> None:
    if hunk is None or not hunk["has_substantive_code"]:
        return
    hunk_spans.append({
        "file": hunk["file"],
        "start_line": hunk["start_line"],
        "end_line": hunk["end_line"],
        "old_start": hunk["old_start"],
        "old_end": hunk["old_end"],
        "enclosing_header": hunk["enclosing_header"],
    })
    if len(hunk_diff_snippets) < 4 and hunk["diff_lines"]:
        hunk_diff_snippets.append({
            "file": hunk["file"],
            "old_range": f"{hunk['old_start']}-{hunk['old_end']}",
            "enclosing_header": hunk["enclosing_header"],
            "lines": hunk["diff_lines"][:20],
        })
    sig = hunk["enclosing_header"]
    if sig and sig not in hunk_funcs:
        hunk_funcs.append(sig)
    for fn in hunk["added_funcs"]:
        if fn not in added_func_names:
            added_func_names.append(fn)
    if sig and not hunk["added_funcs"]:
        fn = extract_func_name_from_sig(sig)
        if fn and fn not in header_func_names:
            header_func_names.append(fn)


def extract_anchors_and_spans(diff_text: str) -> tuple[dict, list[dict], list[dict]]:
    hunk_funcs: list[str] = []
    hunk_spans: list[dict] = []
    hunk_diff_snippets: list[dict] = []
    added_func_names: list[str] = []
    header_func_names: list[str] = []
    domain_tokens: collections.Counter[str] = collections.Counter()
    macro_tokens: collections.Counter[str] = collections.Counter()

    current_file: str | None = None
    current_hunk: dict | None = None
    in_block_comment_plus = False
    in_block_comment_minus = False

    for line in diff_text.splitlines():
        if line.startswith("+++ b/"):
            finalize_hunk(current_hunk, hunk_spans, hunk_funcs, added_func_names, header_func_names, hunk_diff_snippets)
            current_hunk = None
            current_file = line[6:].strip()
            in_block_comment_plus = False
            in_block_comment_minus = False
        elif line.startswith("--- "):
            continue
        elif line.startswith("@@"):
            finalize_hunk(current_hunk, hunk_spans, hunk_funcs, added_func_names, header_func_names, hunk_diff_snippets)
            in_block_comment_plus = False
            in_block_comment_minus = False
            m = re.match(r"^@@\s+-(\d+)(?:,(\d+))?\s+\+(\d+)(?:,(\d+))?\s+@@\s*(.*)$", line)
            if m and current_file:
                old_start = int(m.group(1))
                old_len = int(m.group(2)) if m.group(2) else 1
                new_start = int(m.group(3))
                new_len = int(m.group(4)) if m.group(4) else 1
                current_hunk = {
                    "file": current_file,
                    "start_line": new_start,
                    "end_line": new_start + max(new_len, 1) - 1,
                    "old_start": old_start,
                    "old_end": old_start + max(old_len, 1) - 1,
                    "enclosing_header": m.group(5).strip(),
                    "has_substantive_code": False,
                    "added_funcs": [],
                    "diff_lines": [],
                }
            else:
                current_hunk = None
        elif line.startswith("\\ No newline at end of file"):
            continue
        elif (line.startswith("+") or line.startswith("-")) and current_hunk is not None:
            raw_code = line[1:]
            is_add = line.startswith("+")
            if not is_add or len(current_hunk["diff_lines"]) < 20:
                current_hunk["diff_lines"].append(line[:140])
            if is_add:
                cleaned, in_block_comment_plus = strip_comments_and_strings(raw_code, in_block_comment_plus)
            else:
                cleaned, in_block_comment_minus = strip_comments_and_strings(raw_code, in_block_comment_minus)

            stripped = cleaned.strip()
            if stripped and stripped not in {"}", "{", "};"}:
                current_hunk["has_substantive_code"] = True
                if is_add:
                    added_fn = detect_added_func_def(cleaned)
                    if added_fn and added_fn not in current_hunk["added_funcs"]:
                        current_hunk["added_funcs"].append(added_fn)
                for tok in re.findall(r"\b[A-Za-z_][A-Za-z0-9_]{3,}\b", cleaned):
                    if tok in CPP_STOPWORDS or tok in CONTROL_KEYWORDS:
                        continue
                    if is_macro_noise(tok):
                        macro_tokens[tok] += 1
                    else:
                        domain_tokens[tok] += 1
        else:
            if line.startswith(" ") and current_hunk is not None:
                if len(current_hunk["diff_lines"]) < 20:
                    current_hunk["diff_lines"].append(line[:140])
                _, in_block_comment_plus = strip_comments_and_strings(line[1:], in_block_comment_plus)
                in_block_comment_minus = in_block_comment_plus

    finalize_hunk(current_hunk, hunk_spans, hunk_funcs, added_func_names, header_func_names, hunk_diff_snippets)

    modified_funcs: list[str] = []
    for fn in added_func_names + header_func_names:
        if fn not in modified_funcs:
            modified_funcs.append(fn)

    top_ids = [tok for tok, _ in domain_tokens.most_common(20)]
    if not top_ids:
        top_ids = [tok for tok, _ in macro_tokens.most_common(10)]

    anchors = {
        "hunk_headers": hunk_funcs[:20],
        "modified_function_names": modified_funcs[:12],
        "top_diff_identifiers": top_ids,
    }
    return anchors, hunk_spans[:30], hunk_diff_snippets


def extract_fallback_body_identifiers(repo: str, hunk_spans: list[dict]) -> list[str]:
    """For tiny/1-line diffs, extract distinctive callee/type symbols around the hunk."""
    counts: collections.Counter[str] = collections.Counter()
    in_block = False
    for sp in hunk_spans[:3]:
        rel = sp["file"]
        if not rel.endswith(SRC_EXTS):
            continue
        fpath = Path(repo) / rel
        if not fpath.is_file():
            continue
        try:
            lines = fpath.read_text(encoding="utf-8", errors="replace").splitlines()
        except Exception:
            continue
        lo = max(1, sp["start_line"] - 25)
        hi = min(len(lines), sp["end_line"] + 10)
        in_block = False
        for line in lines[lo - 1 : hi]:
            cleaned, in_block = strip_comments_and_strings(line, in_block)
            for tok in re.findall(r"\b[A-Za-z_][A-Za-z0-9_]{4,}\b", cleaned):
                if tok in CPP_STOPWORDS or tok in CONTROL_KEYWORDS or is_macro_noise(tok):
                    continue
                if "_" in tok or any(c.isupper() for c in tok[1:]):
                    counts[tok] += 1
    return [tok for tok, _ in counts.most_common(8)]


def extract_pre_fix_calibration_snippets(
    repo: str,
    commit_sha: str | None,
    hunk_spans: list[dict],
    hunk_diff_snippets: list[dict],
) -> list[dict]:
    """Provide pre-fix source snippets around substantive hunks for Stage 1 calibration."""
    if not commit_sha:
        return [
            {
                "file": item["file"],
                "pre_fix_range": item["old_range"],
                "source": "diff_hunk_context",
                "snippet": "\n".join(ln for ln in item["lines"] if not ln.startswith("+")),
            }
            for item in hunk_diff_snippets[:4]
        ]

    snippets: list[dict] = []
    cached_files: dict[str, list[str] | None] = {}
    for sp in hunk_spans[:4]:
        rel = sp["file"]
        if rel not in cached_files:
            try:
                content = run_git(repo, ["show", f"{commit_sha}^:{rel}"], timeout=15)
                cached_files[rel] = content.splitlines()
            except Exception:
                cached_files[rel] = None
        lines = cached_files[rel]
        if lines is None:
            continue
        lo = max(1, sp["old_start"] - 8)
        hi = min(len(lines), sp["old_end"] + 8)
        body = "\n".join(f"{ln_no}: {lines[ln_no - 1]}" for ln_no in range(lo, hi + 1))
        snippets.append({
            "file": rel,
            "pre_fix_range": f"{lo}-{hi}",
            "enclosing_header": sp.get("enclosing_header", ""),
            "source": f"{commit_sha}^",
            "snippet": body,
        })
    return snippets


def find_same_file_siblings(repo: str, changed_files: list[str], modified_funcs: list[str]) -> list[dict]:
    """Find up to 15 sibling function signatures in the modified source files."""
    src_files = [f.replace("\\", "/") for f in changed_files if f.endswith((".c", ".cpp", ".cc"))][:4]
    if not src_files:
        return []

    prefixes = set()
    for fn in modified_funcs:
        parts = fn.split("_")
        if len(parts) >= 2 and len(parts[0]) >= 3:
            prefixes.add(parts[0].lower() + "_")
        m = re.match(r"^([A-Z][a-z]+)", fn)
        if m and len(m.group(1)) >= 3:
            prefixes.add(m.group(1).lower())

    mod_set = set(modified_funcs)
    siblings: list[dict] = []
    seen: set[tuple[str, str]] = set()

    for rel in src_files:
        fpath = Path(repo) / rel
        if not fpath.is_file():
            continue
        try:
            lines = fpath.read_text(encoding="utf-8", errors="replace").splitlines()
        except Exception:
            continue

        file_candidates: list[tuple[int, str, int, str]] = []
        for idx, line in enumerate(lines, start=1):
            if line.startswith((" ", "\t", "#", "/", "*")):
                continue
            m = FUNC_DEF_RE.match(line)
            if not m:
                continue
            fname = m.group(1).split("::")[-1]
            if fname in mod_set or fname in CONTROL_KEYWORDS or fname in CPP_STOPWORDS or fname.isupper():
                continue
            low = fname.lower()
            score = 1 if any(low.startswith(p) for p in prefixes) else 0
            file_candidates.append((score, fname, idx, line.strip()[:100]))

        file_candidates.sort(key=lambda item: (-item[0], item[2]))
        for _, fname, lno, sig in file_candidates:
            key = (rel, fname)
            if key in seen:
                continue
            seen.add(key)
            siblings.append({"file": rel, "line": lno, "function": fname, "signature": sig})
            if len(siblings) >= 15:
                return siblings
    return siblings


def find_cochange_files(repo: str, changed_files: list[str], limit_commits: int = 60) -> list[dict]:
    """Get commit SHAs touching each seed file, then inspect ALL files in those commits."""
    counter = collections.Counter()
    changed_set = {f.replace("\\", "/") for f in changed_files}
    src_files = [f for f in changed_files if f.endswith(SRC_EXTS)][:5]
    seen_shas = set()

    for cf in src_files:
        try:
            sha_out = run_git(repo, ["log", f"-n{limit_commits}", "--no-merges", "--format=%H", "--", cf], timeout=20)
        except Exception:
            continue
        shas = [s.strip() for s in sha_out.splitlines() if s.strip() and s.strip() not in seen_shas]
        if not shas:
            continue
        seen_shas.update(shas)
        try:
            files_out = run_git(
                repo,
                ["log", "--no-walk", "--name-only", "--pretty=format:__COMMIT__"] + shas[:40],
                timeout=25,
            )
        except Exception:
            continue

        current_commit_files = []
        for line in files_out.splitlines() + ["__COMMIT__"]:
            line = line.strip().replace("\\", "/")
            if line == "__COMMIT__":
                if 1 < len(current_commit_files) <= 25:
                    for f in current_commit_files:
                        if f not in changed_set and f.endswith(SRC_EXTS):
                            counter[f] += 1
                current_commit_files = []
            elif line:
                current_commit_files.append(line)

    return [{"file": f, "cochange_count": cnt} for f, cnt in counter.most_common(12)]


def find_caller_cooccurrence(repo: str, changed_files: list[str], anchors: dict) -> list[dict]:
    """Discover external caller files referencing modified functions or key non-macro diff symbols."""
    changed_set = {f.replace("\\", "/") for f in changed_files}
    query_syms = []
    for s in anchors.get("modified_function_names", [])[:4]:
        if s not in query_syms and not is_macro_noise(s):
            query_syms.append(s)
    candidate_ids = anchors.get("top_diff_identifiers", []) or anchors.get("fallback_body_identifiers", [])
    for s in candidate_ids:
        if len(query_syms) >= 5:
            break
        if ("_" in s or any(c.isupper() for c in s[1:])) and s not in query_syms and not is_macro_noise(s):
            query_syms.append(s)

    results = []
    for sym in query_syms:
        try:
            out = run_git(repo, ["grep", "-n", "-F", sym, "--", "src/"], timeout=15)
        except Exception:
            continue
        external_hits = []
        for line in out.splitlines():
            parts = line.split(":", 2)
            if len(parts) < 3:
                continue
            fpath, lno, text = parts[0].replace("\\", "/"), parts[1], parts[2].strip()
            if fpath not in changed_set and fpath.endswith(SRC_EXTS):
                external_hits.append({"file": fpath, "line": int(lno) if lno.isdigit() else 0, "snippet": text[:100]})
                if len(external_hits) >= 6:
                    break
        if external_hits:
            results.append({"symbol": sym, "external_call_sites": external_hits})
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract seed bug context (v3.0) for generalization.")
    parser.add_argument("--repo", required=True, help="Path to git repository")
    parser.add_argument("--commit", help="Git commit SHA of the bugfix")
    parser.add_argument("--diff", help="Path to a unified diff file (if no commit)")
    parser.add_argument("--max-diff-lines", type=int, default=140, help="Max diff lines in output (default: 140)")
    parser.add_argument("--with-invariants", action="store_true", default=True, help="Include matched learned invariants (default: True)")
    parser.add_argument("--no-invariants", dest="with_invariants", action="store_false", help="Omit learned invariants from output")
    parser.add_argument("--out", default="", help="Optional path to write JSON output instead of stdout only")
    args = parser.parse_args()

    skill_dir = Path(__file__).resolve().parent.parent
    sym_map = load_symmetry_map(skill_dir)

    if args.commit:
        meta = run_git(args.repo, ["show", "-s", "--format=%H%n%an%n%ad%n%s%n%b", args.commit])
        meta_lines = meta.splitlines()
        commit_info = {
            "sha": meta_lines[0] if len(meta_lines) > 0 else args.commit,
            "author": meta_lines[1] if len(meta_lines) > 1 else "",
            "date": meta_lines[2] if len(meta_lines) > 2 else "",
            "subject": meta_lines[3] if len(meta_lines) > 3 else "",
            "body": "\n".join(meta_lines[4:]).strip(),
        }
        files_out = run_git(args.repo, ["diff-tree", "--no-commit-id", "--name-only", "-r", args.commit])
        changed_files = [l.strip() for l in files_out.splitlines() if l.strip()]
        diff_text = run_git(args.repo, ["show", "--format=", args.commit, "--", "src/"])
        if not diff_text.strip():
            diff_text = run_git(args.repo, ["show", "--format=", args.commit])
    elif args.diff:
        commit_info = {"sha": "local-diff", "subject": os.path.basename(args.diff), "body": ""}
        diff_text = Path(args.diff).read_text(encoding="utf-8", errors="replace")
        changed_files = re.findall(r"^\+\+\+ b/(.+)$", diff_text, flags=re.MULTILINE)
    else:
        print("Error: specify either --commit or --diff", file=sys.stderr)
        return 2

    diff_lines = diff_text.splitlines()
    anchors, hunk_spans, hunk_diff_snippets = extract_anchors_and_spans(diff_text)
    if not anchors.get("top_diff_identifiers"):
        anchors["fallback_body_identifiers"] = extract_fallback_body_identifiers(args.repo, hunk_spans)

    matched_families = match_symmetry_families(changed_files, sym_map, args.repo)
    matched_invariants = (
        query_matched_invariants(skill_dir, matched_families, changed_files) if args.with_invariants else []
    )
    pre_fix_snippets = extract_pre_fix_calibration_snippets(
        args.repo, args.commit if args.commit else None, hunk_spans, hunk_diff_snippets
    )

    result = {
        "schema_version": "3.0",
        "repo": args.repo,
        "commit": commit_info,
        "changed_files": changed_files,
        "changed_hunk_spans": hunk_spans,
        "anchors": anchors,
        "same_file_sibling_functions": find_same_file_siblings(
            args.repo, changed_files, anchors.get("modified_function_names", [])
        ),
        "matched_symmetry_families": matched_families,
        "matched_invariants": matched_invariants,
        "pre_fix_calibration_snippets": pre_fix_snippets,
        "historical_cochange_files": find_cochange_files(args.repo, changed_files),
        "caller_cooccurrence": find_caller_cooccurrence(args.repo, changed_files, anchors),
        "diff_truncated": len(diff_lines) > args.max_diff_lines,
        "diff_total_lines": len(diff_lines),
        "diff": "\n".join(diff_lines[: args.max_diff_lines]),
    }
    payload = json.dumps(result, ensure_ascii=False, indent=2)
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(payload, encoding="utf-8")
        print(json.dumps({"status": "ok", "out": str(out_path), "bytes": len(payload)}, ensure_ascii=False))
    else:
        print(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
