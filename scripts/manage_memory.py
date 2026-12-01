#!/usr/bin/env python3
"""
Knowledge Flywheel CLI for gaussdb-bug-generalize (v2.0).
Manages:
  1. memory/learned-invariants.json (verified kernel facts & FP exemptions loaded by Skeptic)
  2. memory/contracts/ (archived Defect Contracts for reuse & MR incremental review)

Zero third-party dependencies (Python 3 stdlib only).
"""

import argparse
import datetime
import json
import re
import sys
from pathlib import Path


SKILL_DIR = Path(__file__).resolve().parent.parent
INVARIANTS_PATH = SKILL_DIR / "memory" / "learned-invariants.json"
CONTRACTS_DIR = SKILL_DIR / "memory" / "contracts"


def load_invariants() -> dict:
    if not INVARIANTS_PATH.exists():
        return {"schema_version": "1.0", "invariants": []}
    with INVARIANTS_PATH.open("r", encoding="utf-8") as f:
        return json.load(f)


def save_invariants(data: dict) -> None:
    INVARIANTS_PATH.parent.mkdir(parents=True, exist_ok=True)
    with INVARIANTS_PATH.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def cmd_query_invariants(args: argparse.Namespace) -> int:
    data = load_invariants()
    invariants = data.get("invariants", [])
    if args.subsystems:
        tokens = [t.strip().lower() for t in args.subsystems.split(",") if t.strip()]
        filtered = []
        for inv in invariants:
            inv_subs = [s.lower() for s in inv.get("subsystems", [])]
            if "global" in inv_subs or any(
                tok in sub or sub in tok for tok in tokens for sub in inv_subs
            ):
                filtered.append(inv)
        invariants = filtered
    print(json.dumps({"count": len(invariants), "invariants": invariants}, ensure_ascii=False, indent=2))
    return 0


def cmd_add_invariant(args: argparse.Namespace) -> int:
    data = load_invariants()
    invariants = data.setdefault("invariants", [])
    new_id = args.id or f"INV-{len(invariants) + 1:03d}"
    entry = {
        "id": new_id,
        "subsystems": [s.strip() for s in args.subsystems.split(",") if s.strip()],
        "statement": args.statement,
        "evidence": args.evidence,
        "impact": args.impact,
        "added_at": datetime.date.today().isoformat(),
    }
    invariants.append(entry)
    save_invariants(data)
    print(json.dumps({"status": "added", "entry": entry}, ensure_ascii=False, indent=2))
    return 0


def cmd_save_contract(args: argparse.Namespace) -> int:
    CONTRACTS_DIR.mkdir(parents=True, exist_ok=True)
    content = Path(args.file).read_text(encoding="utf-8") if args.file else args.content
    if not content:
        print("Error: provide --file or --content", file=sys.stderr)
        return 2
    out_path = CONTRACTS_DIR / f"{args.name}.md"
    out_path.write_text(content, encoding="utf-8")
    print(json.dumps({"status": "saved", "path": str(out_path)}, ensure_ascii=False))
    return 0


def cmd_list_contracts(_: argparse.Namespace) -> int:
    CONTRACTS_DIR.mkdir(parents=True, exist_ok=True)
    files = sorted(p.name for p in CONTRACTS_DIR.glob("*.md") if p.name != "README.md")
    print(json.dumps({"count": len(files), "contracts": files}, ensure_ascii=False, indent=2))
    return 0


_GENERIC_SYMBOL_TOKENS = {
    "gaussdb", "opengauss", "postgresql", "thread_local", "read_only",
    "in_contract", "pre_fix", "post_fix", "multi_node", "single_node",
}


def _parse_evidence_items(evidence: str) -> list[tuple[str, list[tuple[int, int]]]]:
    """Parse semicolon-separated `path[:line|start-end,...]` evidence entries."""
    items: list[tuple[str, list[tuple[int, int]]]] = []
    for raw in evidence.split(";"):
        part = raw.strip()
        if not part:
            continue
        m = re.match(r"^(.+?):([\d,\-\s]+)$", part)
        if not m:
            items.append((part.replace("\\", "/"), []))
            continue
        rel_path = m.group(1).strip().replace("\\", "/")
        spans: list[tuple[int, int]] = []
        for tok in m.group(2).split(","):
            tok = tok.strip()
            if not tok:
                continue
            if "-" in tok:
                a_str, b_str = tok.split("-", 1)
                if a_str.isdigit() and b_str.isdigit():
                    spans.append((int(a_str), int(b_str)))
            elif tok.isdigit():
                n = int(tok)
                spans.append((n, n))
        items.append((rel_path, spans))
    return items


def _extract_statement_symbols(statement: str) -> list[str]:
    """Extract distinctive code identifier tokens (>=5 chars with _ or CamelCase) from a statement."""
    syms: list[str] = []
    for tok in re.findall(r"\b[A-Za-z_][A-Za-z0-9_]{4,}\b", statement):
        if tok.lower() in _GENERIC_SYMBOL_TOKENS or tok in syms:
            continue
        if "_" in tok or any(c.isupper() for c in tok[1:]):
            syms.append(tok)
    return syms


def verify_invariants_against_repo(data: dict, repo_path: Path) -> dict:
    """Validate learned invariants against a target source repository for drift and dead lines."""
    invariants = data.get("invariants", [])
    seen_ids: set[str] = set()
    failures: list[dict] = []
    warnings: list[dict] = []
    passed = 0
    file_cache: dict[str, list[str] | None] = {}

    for inv in invariants:
        inv_id = inv.get("id", "<missing-id>")
        inv_fail = False
        inv_warn = False

        if not inv_id or inv_id in seen_ids:
            failures.append({"id": inv_id, "reason": f"duplicate_or_missing_id:{inv_id}"})
            inv_fail = True
        seen_ids.add(inv_id)

        evidence_items = _parse_evidence_items(inv.get("evidence", ""))
        if not evidence_items:
            failures.append({"id": inv_id, "reason": "missing_evidence"})
            inv_fail = True

        loaded_windows: list[str] = []
        for rel_path, spans in evidence_items:
            if rel_path not in file_cache:
                fpath = repo_path / rel_path
                if fpath.is_file():
                    file_cache[rel_path] = fpath.read_text(encoding="utf-8", errors="replace").splitlines()
                else:
                    file_cache[rel_path] = None
            lines = file_cache[rel_path]
            if lines is None:
                failures.append({"id": inv_id, "reason": f"missing_file:{rel_path}"})
                inv_fail = True
                continue

            total_lines = len(lines)
            if not spans:
                loaded_windows.append("\n".join(lines))
                continue

            for lo, hi in spans:
                if lo < 1 or hi < lo or hi > total_lines:
                    failures.append({
                        "id": inv_id,
                        "reason": f"line_out_of_range:{rel_path}:{lo}-{hi} (max={total_lines})",
                    })
                    inv_fail = True
                else:
                    win_lo = max(1, lo - 60)
                    win_hi = min(total_lines, hi + 60)
                    loaded_windows.append("\n".join(lines[win_lo - 1 : win_hi]))

        if not inv_fail and loaded_windows:
            syms = _extract_statement_symbols(inv.get("statement", ""))
            if syms:
                haystack = "\n".join(loaded_windows)
                if not any(sym in haystack for sym in syms):
                    warnings.append({
                        "id": inv_id,
                        "reason": f"no_statement_symbol_matched_near_evidence:{syms[:5]}",
                    })
                    inv_warn = True

        if not inv_fail and not inv_warn:
            passed += 1

    status = "FAIL" if failures else ("WARN" if warnings else "PASS")
    return {
        "status": status,
        "total": len(invariants),
        "passed": passed,
        "warnings": warnings,
        "failures": failures,
    }


def cmd_verify_invariants(args: argparse.Namespace) -> int:
    repo_path = Path(args.repo).resolve()
    if not repo_path.is_dir():
        print(json.dumps({"status": "FAIL", "error": f"Repo directory not found: {repo_path}"}), file=sys.stderr)
        return 2
    data = load_invariants()
    report = verify_invariants_against_repo(data, repo_path)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if report["failures"] or (args.strict and report["warnings"]):
        return 1
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Manage GaussDB bug-generalize memory.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    q = sub.add_parser("query-invariants", help="Query learned kernel invariants")
    q.add_argument("--subsystems", default="", help="Comma-separated subsystem keywords")
    q.set_defaults(func=cmd_query_invariants)

    a = sub.add_parser("add-invariant", help="Append a verified kernel invariant / FP exemption")
    a.add_argument("--id", default="", help="Optional invariant ID")
    a.add_argument("--subsystems", required=True, help="Comma-separated subsystems (or 'global')")
    a.add_argument("--statement", required=True, help="Concise verified kernel fact")
    a.add_argument("--evidence", required=True, help="Exact file:line evidence")
    a.add_argument("--impact", default="skeptic-exemption", help="skeptic-exemption | build-fact | reachability-gate")
    a.set_defaults(func=cmd_add_invariant)

    v = sub.add_parser("verify-invariants", help="Verify learned invariants against a target source repository")
    v.add_argument("--repo", required=True, help="Path to openGauss / GaussDB repository")
    v.add_argument("--strict", action="store_true", help="Exit non-zero on symbol warnings as well as failures")
    v.set_defaults(func=cmd_verify_invariants)

    s = sub.add_parser("save-contract", help="Archive a confirmed Defect Contract")
    s.add_argument("--name", required=True, help="Contract slug (e.g., 20f473e9e1_right_anti_full)")
    s.add_argument("--file", default="", help="Source file path")
    s.add_argument("--content", default="", help="Inline contract content")
    s.set_defaults(func=cmd_save_contract)

    l = sub.add_parser("list-contracts", help="List archived Defect Contracts")
    l.set_defaults(func=cmd_list_contracts)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
