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
