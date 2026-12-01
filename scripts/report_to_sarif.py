#!/usr/bin/env python3
"""
Commercial CI Exporter for gaussdb-bug-generalize (v3.0).
Converts a Stage 5 Markdown report into SARIF 2.1.0 or structured CI JSON.
Zero third-party dependencies (Python 3 stdlib only).
"""

import argparse
import collections
import json
import re
import sys
from pathlib import Path


SARIF_SCHEMA = "https://json.schemastore.org/sarif-2.1.0.json"

RULES_CATALOG = {
    "GAUSS-GEN-P0": {
        "id": "GAUSS-GEN-P0",
        "name": "VerifiedKernelSiblingBug",
        "shortDescription": {"text": "Dynamically verified kernel sibling bug or patch bypass (P0)."},
        "defaultConfiguration": {"level": "error"},
    },
    "GAUSS-GEN-P1": {
        "id": "GAUSS-GEN-P1",
        "name": "HighConfidenceKernelSiblingBug",
        "shortDescription": {"text": "High-confidence release-impacting kernel sibling bug (P1)."},
        "defaultConfiguration": {"level": "error"},
    },
    "GAUSS-GEN-P2": {
        "id": "GAUSS-GEN-P2",
        "name": "SecondaryOrConditionalKernelBug",
        "shortDescription": {"text": "Secondary, narrow-scope, or debug-only kernel sibling bug (P2)."},
        "defaultConfiguration": {"level": "warning"},
    },
}


def parse_location_spec(loc_line: str) -> tuple[str, int, int | None]:
    """Extract (file_uri, start_line, end_line) from a Location bullet line."""
    # Prefer backtick-wrapped or plain path:line(-end)
    m = re.search(r"([A-Za-z0-9_./\\-]+\.(?:c|cpp|cc|h|hpp|l|y|sql|sh)):(\d+)(?:-(\d+))?", loc_line)
    if m:
        uri = m.group(1).replace("\\", "/").lstrip("./")
        start = max(1, int(m.group(2)))
        end = int(m.group(3)) if m.group(3) else None
        if end is not None and end < start:
            end = start
        return uri, start, end
    m_file = re.search(r"([A-Za-z0-9_./\\-]+\.(?:c|cpp|cc|h|hpp|l|y|sql|sh))", loc_line)
    if m_file:
        return m_file.group(1).replace("\\", "/").lstrip("./"), 1, None
    return "unknown", 1, None


def extract_field(block: str, label: str) -> str:
    m = re.search(rf"^\s*-\s*\*\*{re.escape(label)}[^*]*\*\*\s*:\s*(.+)$", block, re.M | re.I)
    return m.group(1).strip() if m else ""


def parse_report_markdown(report_text: str) -> dict:
    seed_match = re.search(r"^#\s*Bug Generalization Report\s*[—-]\s*`?([^`\n]+)`?", report_text, re.M)
    seed_commit = seed_match.group(1).strip() if seed_match else "unknown"

    # Isolate Section 2 if present to avoid picking up headings from other sections
    sec2_match = re.search(r"##\s*2\.[^\n]*\n([\s\S]*?)(?:\n##\s*3\.|\n##\s*4\.|\n##\s*5\.|\Z)", report_text)
    sec2_text = sec2_match.group(1) if sec2_match else report_text

    heading_re = re.compile(r"^###\s*\[(P[012])(?:\s+[^\]]*)?\]\s*(.+)$", re.M)
    matches = list(heading_re.finditer(sec2_text))

    findings: list[dict] = []
    for idx, match in enumerate(matches):
        sev = match.group(1)
        title = match.group(2).strip()
        start_pos = match.end()
        end_pos = matches[idx + 1].start() if idx + 1 < len(matches) else len(sec2_text)
        block = sec2_text[start_pos:end_pos]

        axis = extract_field(block, "Axis")
        loc_raw = extract_field(block, "Location")
        scope = extract_field(block, "Scope")
        fix = extract_field(block, "Recommended Fix")
        uri, start_line, end_line = parse_location_spec(loc_raw)

        findings.append({
            "severity": sev,
            "rule_id": f"GAUSS-GEN-{sev}",
            "title": title,
            "axis": axis,
            "location_raw": loc_raw,
            "file": uri,
            "start_line": start_line,
            "end_line": end_line,
            "scope": scope,
            "recommended_fix": fix,
        })

    ledger_rows = 0
    ledger_match = re.search(r"##\s*4\.[^\n]*Coverage Ledger.*?\n([\s\S]*?)(\n##\s*5\.|\Z)", report_text, re.I)
    if ledger_match:
        for line in ledger_match.group(1).splitlines():
            s = line.strip()
            if s.startswith("|") and not re.match(r"^\|\s*:?---", s) and not re.search(r"^\|\s*Axis\s*\|", s, re.I):
                ledger_rows += 1

    counts = collections.Counter(f["severity"] for f in findings)
    return {
        "schema_version": "3.0",
        "seed_commit": seed_commit,
        "counts": {
            "P0": counts.get("P0", 0),
            "P1": counts.get("P1", 0),
            "P2": counts.get("P2", 0),
            "total": len(findings),
        },
        "ledger_row_count": ledger_rows,
        "findings": findings,
    }


def to_sarif(parsed: dict) -> dict:
    results = []
    used_rules = set()
    for idx, f in enumerate(parsed["findings"], start=1):
        rule_id = f["rule_id"]
        used_rules.add(rule_id)
        level = "error" if f["severity"] in {"P0", "P1"} else "warning"
        region: dict[str, int] = {"startLine": f["start_line"]}
        if f["end_line"] is not None:
            region["endLine"] = f["end_line"]

        msg_parts = [f"[{f['severity']}] {f['title']}"]
        if f["scope"]:
            msg_parts.append(f"Scope: {f['scope']}")
        if f["recommended_fix"]:
            msg_parts.append(f"Recommended Fix: {f['recommended_fix']}")

        results.append({
            "ruleId": rule_id,
            "level": level,
            "message": {"text": " | ".join(msg_parts)},
            "locations": [
                {
                    "physicalLocation": {
                        "artifactLocation": {
                            "uri": f["file"],
                            "uriBaseId": "%SRCROOT%",
                        },
                        "region": region,
                    }
                }
            ],
            "properties": {
                "findingIndex": idx,
                "seedCommit": parsed["seed_commit"],
                "axis": f["axis"],
                "severityTier": f["severity"],
            },
        })

    rules = [RULES_CATALOG[rid] for rid in sorted(used_rules)] if used_rules else list(RULES_CATALOG.values())
    return {
        "$schema": SARIF_SCHEMA,
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "gaussdb-bug-generalize",
                        "semanticVersion": "3.0.0",
                        "informationUri": "https://github.com/lilee-LI/gaussdb-bug-generalize",
                        "rules": rules,
                    }
                },
                "results": results,
                "properties": {
                    "seedCommit": parsed["seed_commit"],
                    "ledgerRowCount": parsed["ledger_row_count"],
                    "counts": parsed["counts"],
                },
            }
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Convert Stage 5 Markdown report to SARIF 2.1.0 or CI JSON.")
    parser.add_argument("--input", required=True, help="Path to Stage 5 report.md")
    parser.add_argument("--format", choices=("sarif", "json"), default="sarif", help="Output format")
    parser.add_argument("--out", default="", help="Optional output file path (defaults to stdout)")
    args = parser.parse_args()

    text = Path(args.input).read_text(encoding="utf-8", errors="replace")
    parsed = parse_report_markdown(text)
    obj = to_sarif(parsed) if args.format == "sarif" else parsed
    payload = json.dumps(obj, ensure_ascii=False, indent=2)

    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(payload, encoding="utf-8")
        print(json.dumps({"status": "ok", "format": args.format, "out": str(out_path), "findings": parsed["counts"]["total"]}))
    else:
        print(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
