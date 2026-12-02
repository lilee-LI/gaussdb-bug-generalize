#!/usr/bin/env python3
"""
Deterministic seed-context extractor (v4.1) for gaussdb-bug-generalize skill.
Zero third-party dependencies (Python 3 stdlib only).

Supports 3 input modes:
  1. --commit <sha>                   Post-fix git commit
  2. --diff <patch-file>              Pre-commit / MR unified diff
  3. --location <file[:start-end]>    Pre-fix / unfixed RCA-only mode (no patch required!)
     [--func <name>] [--symbol <sym>] [--rca "<summary>"]

Upgrades in v4.1:
- Native Pre-Fix RCA-only mode (`--location`, `--func`, `--symbol`, `--rca`): builds an
  isomorphic Stage 0 JSON directly from current workspace source files so users can run
  full multi-axis generalization BEFORE writing a fix.

Retains v4.0 capabilities: balanced multi-file diff budgeting (--max-diff-lines default 360),
round-robin pre_fix_calibration_snippets & same_file_sibling_functions, non-static
caller_cooccurrence, 1-hop related_symmetry_families, macro/comment filtering, and
matched_invariants (--with-invariants default True).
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
    "u_sess", "g_instance", "t_thrd", "StringInfoData", "StringInfo", "initStringInfo",
    "appendStringInfo", "appendStringInfoString", "appendStringInfoChar",
    "appendBinaryStringInfo", "resetStringInfo", "buffer", "data", "entry", "entries",
    "reason", "detail", "close", "pid_t", "len", "size", "count", "index", "result",
    "ret", "status", "temp", "tmp", "info", "path", "file", "line", "str", "buf", "ptr",
    "val", "key", "arg", "args", "num", "oid", "rel", "relid", "relOid", "curr", "next",
    "prev", "head", "tail", "start", "end", "begin", "finish", "check", "valid",
    "invalid", "error", "warn", "debug", "log", "msg", "item", "elem", "slot", "idx",
    "pos", "off", "offset", "rc", "res", "out", "in",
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


def find_related_symmetry_families(matched_families: list[dict], sym_map: dict, repo: str) -> list[dict]:
    """Resolve 1-hop related_families from matched symmetry families for Axis D."""
    matched_ids = {m["id"] for m in matched_families}
    fam_by_id = {f["id"]: f for f in sym_map.get("families", []) if "id" in f}
    seen_related: set[str] = set()
    related: list[dict] = []

    for m in matched_families:
        src_fam = fam_by_id.get(m["id"], {})
        for rel_id in src_fam.get("related_families", []):
            if rel_id in matched_ids or rel_id in seen_related:
                continue
            rel_fam = fam_by_id.get(rel_id)
            if not rel_fam:
                continue
            seen_related.add(rel_id)
            all_paths = [
                p.replace("\\", "/")
                for p in (rel_fam.get("paths", []) + rel_fam.get("sibling_files", []))
            ]
            existing = [tp for tp in all_paths if (Path(repo) / tp).exists()]
            related.append({
                "id": rel_fam["id"],
                "name": rel_fam["name"],
                "hint": rel_fam["hint"],
                "triggered_by": m["id"],
                "existing_sibling_paths": existing,
            })
    return related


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


def is_static_decl(code_line: str) -> bool:
    return bool(re.match(r"^\s*static\b", code_line))


def finalize_hunk(
    hunk: dict | None,
    hunk_spans: list[dict],
    hunk_funcs: list[str],
    added_func_names: list[str],
    header_func_names: list[str],
    static_func_names: set[str],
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
        "substantive_lines": hunk["substantive_lines"],
    })
    if len(hunk_diff_snippets) < 12 and hunk["diff_lines"]:
        hunk_diff_snippets.append({
            "file": hunk["file"],
            "old_range": f"{hunk['old_start']}-{hunk['old_end']}",
            "enclosing_header": hunk["enclosing_header"],
            "substantive_lines": hunk["substantive_lines"],
            "lines": hunk["diff_lines"][:20],
        })
    sig = hunk["enclosing_header"]
    if sig and sig not in hunk_funcs:
        hunk_funcs.append(sig)
    for fn, is_stat in hunk["added_funcs"]:
        if fn not in added_func_names:
            added_func_names.append(fn)
        if is_stat:
            static_func_names.add(fn)
    if sig and not hunk["added_funcs"]:
        fn = extract_func_name_from_sig(sig)
        if fn:
            if fn not in header_func_names:
                header_func_names.append(fn)
            if is_static_decl(sig):
                static_func_names.add(fn)


def extract_anchors_and_spans(diff_text: str) -> tuple[dict, list[dict], list[dict]]:
    hunk_funcs: list[str] = []
    hunk_spans: list[dict] = []
    hunk_diff_snippets: list[dict] = []
    added_func_names: list[str] = []
    header_func_names: list[str] = []
    static_func_names: set[str] = set()
    domain_tokens: collections.Counter[str] = collections.Counter()
    macro_tokens: collections.Counter[str] = collections.Counter()

    current_file: str | None = None
    current_hunk: dict | None = None
    in_block_comment_plus = False
    in_block_comment_minus = False

    for line in diff_text.splitlines():
        if line.startswith("+++ b/"):
            finalize_hunk(
                current_hunk, hunk_spans, hunk_funcs,
                added_func_names, header_func_names, static_func_names, hunk_diff_snippets,
            )
            current_hunk = None
            current_file = line[6:].strip()
            in_block_comment_plus = False
            in_block_comment_minus = False
        elif line.startswith("--- "):
            continue
        elif line.startswith("@@"):
            finalize_hunk(
                current_hunk, hunk_spans, hunk_funcs,
                added_func_names, header_func_names, static_func_names, hunk_diff_snippets,
            )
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
                    "substantive_lines": 0,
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
                current_hunk["substantive_lines"] += 1
                if is_add:
                    added_fn = detect_added_func_def(cleaned)
                    if added_fn and all(existing != added_fn for existing, _ in current_hunk["added_funcs"]):
                        current_hunk["added_funcs"].append((added_fn, is_static_decl(cleaned)))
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

    finalize_hunk(
        current_hunk, hunk_spans, hunk_funcs,
        added_func_names, header_func_names, static_func_names, hunk_diff_snippets,
    )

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
        "static_function_names": [fn for fn in modified_funcs if fn in static_func_names][:12],
        "top_diff_identifiers": top_ids,
    }
    return anchors, hunk_spans[:40], hunk_diff_snippets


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


def _round_robin_by_file(items: list[dict], file_order: list[str], limit: int) -> list[dict]:
    """Select up to `limit` items round-robin across distinct files following `file_order`."""
    buckets: dict[str, list[dict]] = collections.defaultdict(list)
    for item in items:
        buckets[item["file"].replace("\\", "/")].append(item)

    ordered_files = [f for f in file_order if buckets.get(f)]
    for f in buckets:
        if f not in ordered_files:
            ordered_files.append(f)

    picked: list[dict] = []
    while len(picked) < limit and any(buckets[f] for f in ordered_files):
        for f in ordered_files:
            if buckets[f] and len(picked) < limit:
                picked.append(buckets[f].pop(0))
    return picked


def _rank_files_by_weight(changed_files: list[str], hunk_spans: list[dict]) -> list[str]:
    """Rank changed files prioritizing C/C++ sources and substantive hunk weight."""
    weights: collections.Counter[str] = collections.Counter()
    for sp in hunk_spans:
        f = sp["file"].replace("\\", "/")
        weights[f] += max(1, sp.get("substantive_lines", 1))
    all_files = []
    for cf in changed_files:
        nf = cf.replace("\\", "/")
        if nf not in all_files:
            all_files.append(nf)
    for sp in hunk_spans:
        nf = sp["file"].replace("\\", "/")
        if nf not in all_files:
            all_files.append(nf)

    def sort_key(f: str) -> tuple[int, int]:
        is_cpp = 1 if f.endswith((".c", ".cpp", ".cc")) else 0
        return (-is_cpp, -weights.get(f, 0))

    return sorted(all_files, key=sort_key)


def extract_pre_fix_calibration_snippets(
    repo: str,
    commit_sha: str | None,
    changed_files: list[str],
    hunk_spans: list[dict],
    hunk_diff_snippets: list[dict],
) -> list[dict]:
    """Provide pre-fix source snippets distributed round-robin across substantive changed files."""
    file_order = _rank_files_by_weight(changed_files, hunk_spans)
    if not commit_sha:
        selected = _round_robin_by_file(hunk_diff_snippets, file_order, limit=6)
        return [
            {
                "file": item["file"],
                "pre_fix_range": item["old_range"],
                "source": "diff_hunk_context",
                "snippet": "\n".join(ln for ln in item["lines"] if not ln.startswith("+")),
            }
            for item in selected
        ]

    selected_spans = _round_robin_by_file(hunk_spans, file_order, limit=6)
    snippets: list[dict] = []
    cached_files: dict[str, list[str] | None] = {}
    for sp in selected_spans:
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


def find_same_file_siblings(
    repo: str,
    changed_files: list[str],
    modified_funcs: list[str],
    hunk_spans: list[dict] | None = None,
) -> list[dict]:
    """Find up to 20 sibling function signatures balanced round-robin across up to 6 source files."""
    ranked = _rank_files_by_weight(changed_files, hunk_spans or [])
    src_files = [f for f in ranked if f.endswith((".c", ".cpp", ".cc"))][:6]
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
    all_candidates: list[dict] = []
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
        for _, fname, lno, sig in file_candidates[:20]:
            key = (rel, fname)
            if key in seen:
                continue
            seen.add(key)
            all_candidates.append({"file": rel, "line": lno, "function": fname, "signature": sig})

    return _round_robin_by_file(all_candidates, src_files, limit=20)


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
    """Discover external caller files referencing non-static modified functions or domain symbols."""
    changed_set = {f.replace("\\", "/") for f in changed_files}
    static_set = set(anchors.get("static_function_names", []))
    query_syms: list[str] = []

    for s in anchors.get("modified_function_names", []):
        if s not in query_syms and s not in static_set and not is_macro_noise(s) and s not in CPP_STOPWORDS:
            query_syms.append(s)

    candidate_ids = anchors.get("top_diff_identifiers", []) or anchors.get("fallback_body_identifiers", [])
    for s in candidate_ids:
        if len(query_syms) >= 12:
            break
        if (
            ("_" in s or any(c.isupper() for c in s[1:]))
            and s not in query_syms
            and s not in static_set
            and not is_macro_noise(s)
            and s not in CPP_STOPWORDS
        ):
            query_syms.append(s)

    if not query_syms:
        for s in anchors.get("static_function_names", []):
            if s not in query_syms and not is_macro_noise(s):
                query_syms.append(s)

    results = []
    for sym in query_syms[:12]:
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
            if len(results) >= 5:
                break
    return results


def parse_file_diff_blocks(diff_text: str) -> list[dict]:
    """Split unified diff into per-file blocks with add/remove line statistics."""
    blocks: list[dict] = []
    cur_lines: list[str] = []
    cur_file: str | None = None

    def flush() -> None:
        if not cur_lines:
            return
        added = sum(1 for ln in cur_lines if ln.startswith("+") and not ln.startswith("+++ "))
        removed = sum(1 for ln in cur_lines if ln.startswith("-") and not ln.startswith("--- "))
        blocks.append({
            "file": cur_file or "unknown",
            "added": added,
            "removed": removed,
            "total_lines": len(cur_lines),
            "lines": list(cur_lines),
        })

    for line in diff_text.splitlines():
        if line.startswith("diff --git "):
            flush()
            cur_lines = [line]
            m = re.search(r"\bb/(.+)$", line)
            cur_file = m.group(1).strip() if m else None
        else:
            cur_lines.append(line)
            if line.startswith("+++ b/"):
                cur_file = line[6:].strip()
    flush()
    return blocks


def build_balanced_diff_excerpt(diff_text: str, max_diff_lines: int) -> tuple[str, list[dict], bool]:
    """Guarantee every changed file appears in `diff` while prioritizing substantive code diffs."""
    diff_lines = diff_text.splitlines()
    blocks = parse_file_diff_blocks(diff_text)
    stats = [
        {"file": b["file"], "added": b["added"], "removed": b["removed"], "total_lines": b["total_lines"]}
        for b in blocks
    ]

    if len(diff_lines) <= max_diff_lines or not blocks:
        return diff_text, stats, len(diff_lines) > max_diff_lines

    n = len(blocks)
    floor = min(18, max(6, max_diff_lines // n))
    allocs = [min(b["total_lines"], floor) for b in blocks]
    remaining = max(0, max_diff_lines - sum(allocs))

    if remaining > 0:
        # Allocate extra budget proportionally to remaining block size, weighting C/C++ sources 2x.
        needs = []
        for idx, b in enumerate(blocks):
            slack = max(0, b["total_lines"] - allocs[idx])
            if slack > 0:
                weight = slack * (2 if b["file"].endswith((".c", ".cpp", ".cc", ".h", ".hpp")) else 1)
                needs.append((idx, slack, weight))
        total_weight = sum(w for _, _, w in needs)
        if total_weight > 0:
            used = 0
            for idx, slack, weight in needs:
                extra = min(slack, (remaining * weight) // total_weight)
                allocs[idx] += extra
                used += extra
            leftover = remaining - used
            for idx, b in enumerate(blocks):
                if leftover <= 0:
                    break
                slack = b["total_lines"] - allocs[idx]
                if slack > 0:
                    give = min(slack, leftover)
                    allocs[idx] += give
                    leftover -= give

    excerpt_lines: list[str] = []
    for idx, b in enumerate(blocks):
        cap = allocs[idx]
        if cap >= b["total_lines"]:
            excerpt_lines.extend(b["lines"])
        else:
            omitted = b["total_lines"] - cap
            excerpt_lines.extend(b["lines"][:cap])
            excerpt_lines.append(f"# ... [truncated {omitted} lines in {b['file']}] ...")

    return "\n".join(excerpt_lines), stats, True


def parse_location_spec(spec: str) -> tuple[str, int | None, int | None]:
    """Parse `<rel_path>[:<line>|<start>-<end>]` into (posix_path, start_line, end_line)."""
    raw = spec.strip()
    m = re.match(r"^(.+?):(\d+)(?:-(\d+))?$", raw)
    if m:
        rel = m.group(1).strip().replace("\\", "/").lstrip("./")
        lo = int(m.group(2))
        hi = int(m.group(3)) if m.group(3) else lo
        if hi < lo:
            lo, hi = hi, lo
        return rel, lo, hi
    return raw.replace("\\", "/").lstrip("./"), None, None


def _find_enclosing_function(lines: list[str], target_line: int) -> tuple[str, str | None, bool]:
    """Scan upward from `target_line` (1-based) to locate the enclosing C/C++ function header."""
    start_idx = min(len(lines), max(1, target_line)) - 1
    floor_idx = max(0, start_idx - 200)
    for idx in range(start_idx, floor_idx - 1, -1):
        line = lines[idx]
        if not line or line.startswith((" ", "\t", "#", "/", "*", "}", "{")):
            continue
        m = FUNC_DEF_RE.match(line)
        if not m:
            continue
        fname = m.group(1).split("::")[-1]
        if len(fname) < 4 or fname in CPP_STOPWORDS or fname in CONTROL_KEYWORDS or fname.isupper():
            continue
        return line.strip()[:120], fname, is_static_decl(line)
    return "", None, False


def extract_pre_fix_location_context(
    repo: str,
    locations: list[str],
    funcs: list[str],
    symbols: list[str],
) -> tuple[list[str], dict, list[dict], list[dict]]:
    """Build changed_files, anchors, hunk_spans, and calibration snippets directly from workspace files."""
    changed_files: list[str] = []
    hunk_spans: list[dict] = []
    snippets: list[dict] = []
    hunk_headers: list[str] = []
    modified_funcs: list[str] = []
    static_funcs: set[str] = set()
    domain_tokens: collections.Counter[str] = collections.Counter()

    for fn in funcs:
        clean_fn = fn.strip()
        if clean_fn and clean_fn not in modified_funcs:
            modified_funcs.append(clean_fn)

    for spec in locations:
        rel, lo, hi = parse_location_spec(spec)
        fpath = Path(repo) / rel
        if not fpath.is_file():
            raise FileNotFoundError(f"Location file not found in repo: {rel}")
        if rel not in changed_files:
            changed_files.append(rel)

        lines = fpath.read_text(encoding="utf-8", errors="replace").splitlines()
        total = len(lines)
        if total == 0:
            continue

        if lo is None:
            # Try locating a user-provided --func inside this file before defaulting to top 80 lines.
            found_line = None
            for fn in funcs:
                for idx, line in enumerate(lines, start=1):
                    if line.startswith((" ", "\t", "#", "/", "*")):
                        continue
                    m = FUNC_DEF_RE.match(line)
                    if m and m.group(1).split("::")[-1] == fn:
                        found_line = idx
                        break
                if found_line is not None:
                    break
            if found_line is not None:
                lo = found_line
                hi = min(total, found_line + 40)
            else:
                lo = 1
                hi = min(total, 80)
        else:
            lo = max(1, min(total, lo))
            hi = max(lo, min(total, hi or lo))

        enc_header, enc_name, enc_static = _find_enclosing_function(lines, lo)
        if enc_header and enc_header not in hunk_headers:
            hunk_headers.append(enc_header)
        if enc_name:
            if enc_name not in modified_funcs:
                modified_funcs.append(enc_name)
            if enc_static:
                static_funcs.add(enc_name)

        hunk_spans.append({
            "file": rel,
            "start_line": lo,
            "end_line": hi,
            "old_start": lo,
            "old_end": hi,
            "enclosing_header": enc_header,
            "substantive_lines": max(1, hi - lo + 1),
        })

        win_lo = max(1, lo - 15)
        win_hi = min(total, hi + 15)
        in_block = False
        for line in lines[win_lo - 1 : win_hi]:
            cleaned, in_block = strip_comments_and_strings(line, in_block)
            for tok in re.findall(r"\b[A-Za-z_][A-Za-z0-9_]{3,}\b", cleaned):
                if tok in CPP_STOPWORDS or tok in CONTROL_KEYWORDS or is_macro_noise(tok):
                    continue
                domain_tokens[tok] += 1

        if len(snippets) < 6:
            body = "\n".join(f"{ln_no}: {lines[ln_no - 1]}" for ln_no in range(win_lo, win_hi + 1))
            snippets.append({
                "file": rel,
                "pre_fix_range": f"{win_lo}-{win_hi}",
                "enclosing_header": enc_header,
                "source": "workspace_current",
                "snippet": body,
            })

    top_ids: list[str] = []
    for sym in symbols:
        s = sym.strip()
        if s and s not in top_ids:
            top_ids.append(s)
    for tok, _ in domain_tokens.most_common(20):
        if tok not in top_ids:
            top_ids.append(tok)
        if len(top_ids) >= 20:
            break

    anchors = {
        "hunk_headers": hunk_headers[:20],
        "modified_function_names": modified_funcs[:12],
        "static_function_names": [fn for fn in modified_funcs if fn in static_funcs][:12],
        "top_diff_identifiers": top_ids,
    }
    return changed_files, anchors, hunk_spans[:40], snippets


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract seed bug context (v4.1) for generalization.")
    parser.add_argument("--repo", required=True, help="Path to git repository")
    parser.add_argument("--commit", help="Git commit SHA of the bugfix (post-fix mode)")
    parser.add_argument("--diff", help="Path to a unified diff file (pre-commit / MR mode)")
    parser.add_argument(
        "--location",
        action="append",
        default=[],
        help="Pre-fix RCA seed location `<rel_path>[:<line>|<start>-<end>]` (repeatable; no patch required)",
    )
    parser.add_argument("--func", action="append", default=[], help="Optional seed function name(s) for --location mode")
    parser.add_argument("--symbol", action="append", default=[], help="Optional domain symbol(s) for --location mode")
    parser.add_argument("--rca", default="", help="Optional root-cause summary for --location mode")
    parser.add_argument("--max-diff-lines", type=int, default=360, help="Max diff lines in output (default: 360)")
    parser.add_argument("--with-invariants", action="store_true", default=True, help="Include matched learned invariants (default: True)")
    parser.add_argument("--no-invariants", dest="with_invariants", action="store_false", help="Omit learned invariants from output")
    parser.add_argument("--out", default="", help="Optional path to write JSON output instead of stdout only")
    args = parser.parse_args()

    skill_dir = Path(__file__).resolve().parent.parent
    sym_map = load_symmetry_map(skill_dir)

    mode_count = sum(bool(x) for x in (args.commit, args.diff, args.location))
    if mode_count != 1:
        print("Error: specify exactly one of --commit, --diff, or --location", file=sys.stderr)
        return 2

    if args.commit:
        mode = "commit"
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
        diff_lines = diff_text.splitlines()
        anchors, hunk_spans, hunk_diff_snippets = extract_anchors_and_spans(diff_text)
        if not anchors.get("top_diff_identifiers"):
            anchors["fallback_body_identifiers"] = extract_fallback_body_identifiers(args.repo, hunk_spans)
        pre_fix_snippets = extract_pre_fix_calibration_snippets(
            args.repo, args.commit, changed_files, hunk_spans, hunk_diff_snippets
        )
        balanced_diff, file_diff_stats, diff_truncated = build_balanced_diff_excerpt(diff_text, args.max_diff_lines)
    elif args.diff:
        mode = "diff"
        commit_info = {"sha": "local-diff", "subject": os.path.basename(args.diff), "body": ""}
        diff_text = Path(args.diff).read_text(encoding="utf-8", errors="replace")
        changed_files = re.findall(r"^\+\+\+ b/(.+)$", diff_text, flags=re.MULTILINE)
        diff_lines = diff_text.splitlines()
        anchors, hunk_spans, hunk_diff_snippets = extract_anchors_and_spans(diff_text)
        if not anchors.get("top_diff_identifiers"):
            anchors["fallback_body_identifiers"] = extract_fallback_body_identifiers(args.repo, hunk_spans)
        pre_fix_snippets = extract_pre_fix_calibration_snippets(
            args.repo, None, changed_files, hunk_spans, hunk_diff_snippets
        )
        balanced_diff, file_diff_stats, diff_truncated = build_balanced_diff_excerpt(diff_text, args.max_diff_lines)
    else:
        mode = "pre_fix_rca"
        try:
            changed_files, anchors, hunk_spans, pre_fix_snippets = extract_pre_fix_location_context(
                args.repo, args.location, args.func, args.symbol
            )
        except FileNotFoundError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 2
        if not anchors.get("top_diff_identifiers"):
            anchors["fallback_body_identifiers"] = extract_fallback_body_identifiers(args.repo, hunk_spans)
        commit_info = {
            "sha": "pre-fix-rca",
            "subject": f"Pre-fix RCA seed ({', '.join(args.location)})",
            "body": args.rca.strip(),
        }
        diff_lines = []
        balanced_diff = ""
        file_diff_stats = []
        diff_truncated = False

    matched_families = match_symmetry_families(changed_files, sym_map, args.repo)
    related_families = find_related_symmetry_families(matched_families, sym_map, args.repo)
    matched_invariants = (
        query_matched_invariants(skill_dir, matched_families, changed_files) if args.with_invariants else []
    )

    result = {
        "schema_version": "4.1",
        "mode": mode,
        "repo": args.repo,
        "commit": commit_info,
        "changed_files": changed_files,
        "file_diff_stats": file_diff_stats,
        "changed_hunk_spans": hunk_spans,
        "anchors": anchors,
        "same_file_sibling_functions": find_same_file_siblings(
            args.repo, changed_files, anchors.get("modified_function_names", []), hunk_spans
        ),
        "matched_symmetry_families": matched_families,
        "related_symmetry_families": related_families,
        "matched_invariants": matched_invariants,
        "pre_fix_calibration_snippets": pre_fix_snippets,
        "historical_cochange_files": find_cochange_files(args.repo, changed_files),
        "caller_cooccurrence": find_caller_cooccurrence(args.repo, changed_files, anchors),
        "diff_truncated": diff_truncated,
        "diff_total_lines": len(diff_lines),
        "diff": balanced_diff,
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
