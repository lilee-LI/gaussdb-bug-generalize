#!/usr/bin/env python3
"""
Deterministic seed-context extractor (v2.0) for gaussdb-bug-generalize skill.
Zero third-party dependencies (Python 3 stdlib only).

Upgrades in v2.0:
- FIXED historical git co-change extraction (uses commit SHAs -> full commit file lists,
  instead of `git log --name-only -- <file>` which filtered out sibling files).
- NEW changed_hunk_spans: exact file + line ranges modified so Hunters avoid reading 15k-line files.
- NEW caller_cooccurrence: automatically discovers sibling files/symbols appearing in callers
  of the modified functions (e.g., lightProxy next to opFusion in plancache.cpp).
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
    "Assert", "ereport", "errmsg", "ERROR", "WARNING", "DEBUG1", "DEBUG2", "LOG",
    "inline", "extern", "typedef", "size_t", "uint", "node", "state", "value",
    "context", "extra", "newval", "conf", "gconf", "name", "type", "flag", "list",
}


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


def extract_anchors_and_spans(diff_text: str) -> tuple[dict, list[dict]]:
    hunk_funcs = []
    hunk_spans = []
    added_removed_tokens = collections.Counter()
    current_file = None

    for line in diff_text.splitlines():
        if line.startswith("+++ b/"):
            current_file = line[6:].strip()
        elif line.startswith("@@"):
            m = re.match(r"^@@\s+-(\d+)(?:,(\d+))?\s+\+(\d+)(?:,(\d+))?\s+@@\s*(.*)$", line)
            if m:
                new_start = int(m.group(3))
                new_len = int(m.group(4)) if m.group(4) else 1
                sig = m.group(5).strip()
                if sig and sig not in hunk_funcs:
                    hunk_funcs.append(sig)
                if current_file:
                    hunk_spans.append({
                        "file": current_file,
                        "start_line": new_start,
                        "end_line": new_start + max(new_len, 1) - 1,
                        "enclosing_header": sig,
                    })
        elif (line.startswith("+") or line.startswith("-")) and not line.startswith(("+++", "---")):
            for tok in re.findall(r"\b[A-Za-z_][A-Za-z0-9_]{3,}\b", line[1:]):
                if tok not in CPP_STOPWORDS:
                    added_removed_tokens[tok] += 1

    # Extract function names from hunk headers for caller search
    func_names = []
    for sig in hunk_funcs:
        m = re.search(r"([A-Za-z_][A-Za-z0-9_:~]*)\s*\(", sig)
        if m:
            fname = m.group(1).split("::")[-1]
            if len(fname) >= 4 and fname not in CPP_STOPWORDS and fname not in func_names:
                func_names.append(fname)

    anchors = {
        "hunk_headers": hunk_funcs[:30],
        "modified_function_names": func_names[:15],
        "top_diff_identifiers": [tok for tok, _ in added_removed_tokens.most_common(25)],
    }
    return anchors, hunk_spans[:40]


def find_cochange_files(repo: str, changed_files: list[str], limit_commits: int = 60) -> list[dict]:
    """Fixed v2.0: get commit SHAs touching each seed file, then inspect ALL files in those commits."""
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
            # Batch inspect files touched in those commits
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
                # Skip giant formatting/bulk commits (>25 files) that add co-change noise
                if 1 < len(current_commit_files) <= 25:
                    for f in current_commit_files:
                        if f not in changed_set and f.endswith(SRC_EXTS):
                            counter[f] += 1
                current_commit_files = []
            elif line:
                current_commit_files.append(line)

    return [{"file": f, "cochange_count": cnt} for f, cnt in counter.most_common(15)]


def find_caller_cooccurrence(repo: str, changed_files: list[str], anchors: dict) -> list[dict]:
    """Discover external caller files referencing modified functions or key diff symbols."""
    changed_set = {f.replace("\\", "/") for f in changed_files}
    query_syms = []
    for s in anchors.get("modified_function_names", [])[:4]:
        if s not in query_syms:
            query_syms.append(s)
    for s in anchors.get("top_diff_identifiers", []):
        if len(query_syms) >= 7:
            break
        # Prefer distinctive CamelCase, ALL_CAPS enums, or snake_case symbols
        if ("_" in s or any(c.isupper() for c in s[1:])) and s not in query_syms:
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
                external_hits.append({"file": fpath, "line": int(lno) if lno.isdigit() else 0, "snippet": text[:120]})
                if len(external_hits) >= 10:
                    break
        if external_hits:
            results.append({"symbol": sym, "external_call_sites": external_hits})
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract seed bug context (v2.0) for generalization.")
    parser.add_argument("--repo", required=True, help="Path to git repository")
    parser.add_argument("--commit", help="Git commit SHA of the bugfix")
    parser.add_argument("--diff", help="Path to a unified diff file (if no commit)")
    parser.add_argument("--max-diff-lines", type=int, default=260, help="Max diff lines in output")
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
    anchors, hunk_spans = extract_anchors_and_spans(diff_text)

    result = {
        "schema_version": "2.0",
        "repo": args.repo,
        "commit": commit_info,
        "changed_files": changed_files,
        "changed_hunk_spans": hunk_spans,
        "anchors": anchors,
        "matched_symmetry_families": match_symmetry_families(changed_files, sym_map, args.repo),
        "historical_cochange_files": find_cochange_files(args.repo, changed_files),
        "caller_cooccurrence": find_caller_cooccurrence(args.repo, changed_files, anchors),
        "lifecycle_checklists": sym_map.get("lifecycle_checklists", []),
        "diff_truncated": len(diff_lines) > args.max_diff_lines,
        "diff_total_lines": len(diff_lines),
        "diff": "\n".join(diff_lines[: args.max_diff_lines]),
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
