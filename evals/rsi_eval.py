#!/usr/bin/env python3
"""
Reusable RSI (Recursive Self-Improvement) Evaluation Harness for gaussdb-bug-generalize.
Zero third-party dependencies (Python 3 stdlib only).

Subcommands:
  snapshot   Create an immutable content-addressed snapshot of a skill directory.
  run        Run Claude Code (`claude -p`) across benchmark cases using a skill snapshot/dir.
  reanalyze  Recompute compliance & transcript/subagent telemetry for an existing run dir.
  compare    Print a Champion vs Challenger Markdown scoreboard from two run directories.
"""

import argparse
import collections
import concurrent.futures
import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path


EXCLUDE_NAMES = {".git", ".rsi-workspace", "__pycache__", ".pytest_cache", ".mypy_cache"}
EXCLUDE_SUFFIXES = (".pyc", ".pyo")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def should_exclude(rel_parts: tuple[str, ...], name: str) -> bool:
    if any(part in EXCLUDE_NAMES for part in rel_parts):
        return True
    return name.endswith(EXCLUDE_SUFFIXES)


def cmd_snapshot(args: argparse.Namespace) -> int:
    skill_dir = Path(args.skill_dir).resolve()
    out_dir = Path(args.out_dir).resolve()
    snap_dir = out_dir / "snapshots" / args.name

    if not (skill_dir / "SKILL.md").exists():
        print(f"Error: SKILL.md not found in {skill_dir}", file=sys.stderr)
        return 2

    if snap_dir.exists():
        shutil.rmtree(snap_dir)
    snap_dir.mkdir(parents=True, exist_ok=True)

    file_hashes = {}
    agg = hashlib.sha256()

    for root, dirs, files in os.walk(skill_dir):
        rel_root = Path(root).relative_to(skill_dir)
        dirs[:] = sorted(d for d in dirs if d not in EXCLUDE_NAMES)
        for fname in sorted(files):
            rel_path = (rel_root / fname) if str(rel_root) != "." else Path(fname)
            if should_exclude(rel_path.parts, fname):
                continue
            src_file = Path(root) / fname
            dst_file = snap_dir / rel_path
            dst_file.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_file, dst_file)

            rel_posix = rel_path.as_posix()
            digest = sha256_file(dst_file)
            file_hashes[rel_posix] = digest
            agg.update(f"{rel_posix}:{digest}\n".encode("utf-8"))

    manifest = {
        "schema_version": "1.0",
        "name": args.name,
        "source_dir": str(skill_dir),
        "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "aggregate_sha256": agg.hexdigest(),
        "file_count": len(file_hashes),
        "files": file_hashes,
    }
    (snap_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    print(
        json.dumps(
            {
                "status": "ok",
                "snapshot_dir": str(snap_dir),
                "aggregate_sha256": manifest["aggregate_sha256"],
                "file_count": len(file_hashes),
            },
            ensure_ascii=False,
        )
    )
    return 0


def resolve_claude_bin() -> str:
    """Resolve native claude.exe directly on Windows to avoid cmd.exe wrapper child-orphan hangs."""
    if os.name == "nt":
        cmd_path = shutil.which("claude.cmd")
        if cmd_path:
            exe_candidate = Path(cmd_path).parent / "node_modules" / "@anthropic-ai" / "claude-code" / "bin" / "claude.exe"
            if exe_candidate.is_file():
                return str(exe_candidate)
        exe_which = shutil.which("claude.exe")
        if exe_which:
            return exe_which
        if cmd_path:
            return cmd_path
    found = shutil.which("claude")
    if not found:
        raise FileNotFoundError("Could not locate `claude.exe`, `claude.cmd`, or `claude` on PATH.")
    return found


def kill_process_tree(pid: int) -> None:
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(pid)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=15,
        )
    else:
        try:
            os.kill(pid, 9)
        except OSError:
            pass


def build_task_prompt(case: dict, repo_path: Path, skill_dir: Path, patch_path: Path | None = None) -> str:
    commit = case["commit"]
    skill_posix = skill_dir.resolve().as_posix()
    repo_posix = repo_path.resolve().as_posix()
    if patch_path is not None:
        patch_posix = patch_path.resolve().as_posix()
        target_desc = f"local patch `{patch_posix}` (representing a post-fix diff against `{repo_posix}`)"
        stage0_cmd = f"   - `python \"{skill_posix}/scripts/extract_seed_context.py\" --repo \"{repo_posix}\" --diff \"{patch_posix}\"`"
    else:
        target_desc = f"commit `{commit}` in repository `{repo_posix}`"
        stage0_cmd = f"   - `python \"{skill_posix}/scripts/extract_seed_context.py\" --repo \"{repo_posix}\" --commit \"{commit}\"`"

    return (
        f"Execute a complete post-fix bug generalization (Stages 0 through 5) for {target_desc}.\n\n"
        f"Strict execution requirements:\n"
        f"1. Use ONLY the `gaussdb-bug-generalize` skill located at `{skill_posix}`. "
        f"Read `{skill_posix}/SKILL.md` and its referenced protocol files under `{skill_posix}/references/`. "
        f"Do NOT read or use any other copy of the skill in `~/.claude/skills` or `~/.gemini`.\n"
        f"2. Run the deterministic Stage 0 extractor explicitly from `{skill_posix}/scripts/`:\n"
        f"{stage0_cmd}\n"
        f"   (v3.0 embeds `matched_invariants` and `pre_fix_calibration_snippets` automatically; also run `manage_memory.py query-invariants` if additional subsystems are needed.)\n"
        f"3. Construct and calibrate the Stage 1 Defect Contract against the pre-fix seed code.\n"
        f"4. Audit Stage 2 Axis 0 (Patch Completeness & Bypass) and all applicable Axes A-D.\n"
        f"5. Launch Hunter investigation(s) and spawn an independent Stage 4a Skeptic subagent (using the Agent tool) "
        f"to adversarially verify every suspect before reporting.\n"
        f"6. Do NOT modify, write, or delete any files in `{repo_posix}` or in `{skill_posix}` (skip `add-invariant` / `save-contract` writes; list suggested invariants in Section 5 instead).\n"
        f"7. Format your entire final response strictly according to `{skill_posix}/references/report-template.md`, "
        f"including Seed & Defect Contract, Verified Findings (`P0`/`P1`/`P2`), Auditable Coverage Ledger, and Signal Summary.\n"
    )


def parse_claude_json_stdout(stdout: str) -> dict | None:
    lines = [ln.strip() for ln in stdout.splitlines() if ln.strip()]
    for line in reversed(lines):
        if not line.startswith("{"):
            continue
        try:
            obj = json.loads(line)
            if isinstance(obj, dict) and (obj.get("type") == "result" or "result" in obj):
                return obj
        except json.JSONDecodeError:
            continue
    try:
        obj = json.loads(stdout.strip())
        if isinstance(obj, dict):
            return obj
    except json.JSONDecodeError:
        pass
    return None


def analyze_report_compliance(report_text: str) -> dict:
    has_defect_contract = bool(re.search(r"(##\s*1\.|Defect Contract|Violated Invariant)", report_text, re.I))
    has_calibration = bool(re.search(r"(Pre-Fix Calibration|calibration_check|Calibration)", report_text, re.I))
    has_axis_0 = bool(re.search(r"Axis\s*0", report_text, re.I))
    has_coverage_ledger = bool(re.search(r"(##\s*4\.|Coverage Ledger)", report_text, re.I))
    has_signal_summary = bool(re.search(r"(##\s*5\.|Signal Summary|Planned Targets)", report_text, re.I))

    ledger_row_count = 0
    ledger_match = re.search(r"Coverage Ledger.*?\n([\s\S]*?)(\n##\s*5\.|\Z)", report_text, re.I)
    if ledger_match:
        for line in ledger_match.group(1).splitlines():
            s = line.strip()
            if s.startswith("|") and not re.match(r"^\|\s*:?---", s) and not re.search(r"^\|\s*Axis\s*\|", s, re.I):
                ledger_row_count += 1

    finding_matches = re.findall(r"^###\s*\[(P[012])(?:\s+[^\]]*)?\]\s*(.+)$", report_text, re.M)
    counts = collections.Counter(sev for sev, _ in finding_matches)
    findings_titles = [f"[{sev}] {title.strip()}" for sev, title in finding_matches]

    sig_match = re.search(
        r"\*{0,2}Planned Targets\*{0,2}\s*:\s*[`*\s]*(\d+)[`*\s]*\|"
        r"\s*\*{0,2}Hunter Suspects\*{0,2}\s*:\s*[`*\s]*(\d+)[`*\s]*\|"
        r"\s*\*{0,2}Skeptic Refuted[^:]*\*{0,2}\s*:\s*[`*\s]*(\d+)[`*\s]*",
        report_text,
        re.I,
    )
    reported_signal = None
    if sig_match:
        reported_signal = {
            "planned_targets": int(sig_match.group(1)),
            "hunter_suspects": int(sig_match.group(2)),
            "skeptic_refuted": int(sig_match.group(3)),
        }

    return {
        "report_chars": len(report_text),
        "has_defect_contract": has_defect_contract,
        "has_calibration": has_calibration,
        "has_axis_0": has_axis_0,
        "has_coverage_ledger": has_coverage_ledger,
        "ledger_row_count": ledger_row_count,
        "has_signal_summary": has_signal_summary,
        "p0_count": counts.get("P0", 0),
        "p1_count": counts.get("P1", 0),
        "p2_count": counts.get("P2", 0),
        "findings_titles": findings_titles,
        "reported_signal": reported_signal,
    }


def find_session_transcript(session_id: str) -> Path | None:
    if not session_id:
        return None
    projects_dir = Path.home() / ".claude" / "projects"
    if not projects_dir.exists():
        return None
    matches = list(projects_dir.rglob(f"{session_id}.jsonl"))
    return matches[0] if matches else None


def parse_jsonl_tools_and_turns(jsonl_path: Path) -> tuple[int, int, collections.Counter[str], list[dict], bool, bool, int]:
    events = 0
    seen_turn_ids: set[str] = set()
    seen_tool_use_ids: set[str] = set()
    seen_error_tool_ids: set[str] = set()
    tool_counts: collections.Counter[str] = collections.Counter()
    tool_errors: list[dict] = []
    tool_id_to_name: dict[str, str] = {}
    tool_id_to_input_summary: dict[str, str] = {}
    used_extract_seed = False
    used_manage_memory = False
    skill_reads = 0

    with jsonl_path.open("r", encoding="utf-8", errors="replace") as f:
        for line_idx, line in enumerate(f):
            line = line.strip()
            if not line:
                continue
            events += 1
            try:
                ev = json.loads(line)
            except json.JSONDecodeError:
                continue
            msg = ev.get("message")
            if ev.get("type") == "assistant":
                msg_id = (msg.get("id") if isinstance(msg, dict) else None) or ev.get("uuid") or f"line-{line_idx}"
                seen_turn_ids.add(str(msg_id))
            if not isinstance(msg, dict):
                continue
            content = msg.get("content")
            if not isinstance(content, list):
                continue
            for item_idx, item in enumerate(content):
                if not isinstance(item, dict):
                    continue
                itype = item.get("type")
                if itype == "tool_use":
                    tname = item.get("name", "unknown")
                    tid = str(item.get("id") or f"anon-{line_idx}-{item_idx}")
                    if tid in seen_tool_use_ids:
                        continue
                    seen_tool_use_ids.add(tid)
                    tinp = item.get("input", {})
                    tool_counts[tname] += 1
                    tool_id_to_name[tid] = tname
                    if isinstance(tinp, dict):
                        cmd = str(tinp.get("command", ""))
                        fpath = str(tinp.get("file_path", ""))
                        pat = str(tinp.get("pattern", ""))
                        summary = fpath or pat or cmd[:80]
                        if summary:
                            tool_id_to_input_summary[tid] = summary
                        if "extract_seed_context.py" in cmd:
                            used_extract_seed = True
                        if "manage_memory.py" in cmd:
                            used_manage_memory = True
                        if "gaussdb-bug-generalize" in fpath:
                            skill_reads += 1
                elif itype == "tool_result" and item.get("is_error"):
                    tid = str(item.get("tool_use_id") or f"err-{line_idx}-{item_idx}")
                    if tid in seen_error_tool_ids:
                        continue
                    seen_error_tool_ids.add(tid)
                    tool_errors.append({
                        "tool": tool_id_to_name.get(tid, "unknown"),
                        "input": tool_id_to_input_summary.get(tid, ""),
                        "error": str(item.get("content", ""))[:240],
                    })
    return len(seen_turn_ids), events, tool_counts, tool_errors, used_extract_seed, used_manage_memory, skill_reads


def summarize_transcript(transcript_path: Path | None, session_id: str) -> dict:
    if not transcript_path or not transcript_path.exists():
        return {"found": False}

    (
        main_turns,
        total_events,
        tool_counts,
        tool_errors,
        used_extract_seed,
        used_manage_memory,
        skill_reads,
    ) = parse_jsonl_tools_and_turns(transcript_path)

    sub_dir = transcript_path.parent / session_id / "subagents"
    subagent_total_turns = 0
    subagent_total_tool_calls = 0
    per_subagent_turns: list[dict] = []
    if sub_dir.is_dir():
        for sf in sorted(sub_dir.glob("*.jsonl")):
            sturns, _, stools, serrors, _, _, _ = parse_jsonl_tools_and_turns(sf)
            subagent_total_turns += sturns
            scalls = sum(stools.values())
            subagent_total_tool_calls += scalls
            meta_file = sf.with_suffix("").with_name(sf.stem + ".meta.json")
            desc = ""
            if meta_file.exists():
                try:
                    desc = str(json.loads(meta_file.read_text(encoding="utf-8")).get("description", ""))
                except Exception:
                    pass
            per_subagent_turns.append({
                "agent": sf.stem,
                "description": desc[:80],
                "turns": sturns,
                "tool_calls": scalls,
                "tool_errors": len(serrors),
            })

    return {
        "found": True,
        "transcript_path": str(transcript_path),
        "total_events": total_events,
        "main_assistant_turns": main_turns,
        "subagent_total_turns": subagent_total_turns,
        "subagent_total_tool_calls": subagent_total_tool_calls,
        "total_turns_combined": main_turns + subagent_total_turns,
        "per_subagent_turns": per_subagent_turns,
        "tool_counts": dict(tool_counts.most_common()),
        "used_extract_seed_context": used_extract_seed,
        "used_manage_memory": used_manage_memory,
        "skill_files_read_count": skill_reads,
        "tool_error_count": len(tool_errors),
        "tool_errors_sample": tool_errors[:10],
    }


def build_case_metrics(
    case_meta: dict,
    parsed: dict | None,
    report_text: str,
    returncode: int | None,
    timed_out: bool,
    wall_ms: int | None,
) -> dict:
    session_id = parsed.get("session_id", "") if parsed else ""
    transcript_summary = summarize_transcript(find_session_transcript(session_id), session_id)
    compliance = analyze_report_compliance(report_text)
    return {
        "case_id": case_meta["case_id"],
        "split": case_meta.get("split", "unknown"),
        "commit": case_meta["commit"],
        "bug_class": case_meta.get("bug_class", ""),
        "returncode": returncode,
        "timed_out": timed_out,
        "wall_ms": wall_ms,
        "duration_ms": parsed.get("duration_ms") if parsed else None,
        "num_turns": parsed.get("num_turns") if parsed else None,
        "total_cost_usd": parsed.get("total_cost_usd") if parsed else None,
        "session_id": session_id,
        "terminal_reason": parsed.get("terminal_reason") if parsed else None,
        "is_error": parsed.get("is_error", True) if parsed else True,
        "subtype": parsed.get("subtype") if parsed else None,
        "usage": parsed.get("usage") if parsed else None,
        "subagent_stats": parsed.get("subagent_stats") if parsed else None,
        "compliance": compliance,
        "transcript": transcript_summary,
    }


def run_single_case(
    claude_bin: str,
    case: dict,
    repo_path: Path,
    skill_dir: Path,
    run_root: Path,
    max_turns: int,
    timeout: int,
) -> dict:
    case_id = case["id"]
    case_dir = run_root / case_id
    case_dir.mkdir(parents=True, exist_ok=True)

    patch_path: Path | None = None
    if case.get("input_mode") == "diff":
        diff_proc = subprocess.run(
            ["git", "-C", str(repo_path), "show", "--format=", case["commit"]],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
        )
        if diff_proc.returncode != 0:
            raise RuntimeError(f"git show failed for {case['commit']}: {diff_proc.stderr}")
        patch_path = case_dir / "seed.patch"
        patch_path.write_text(diff_proc.stdout, encoding="utf-8")

    prompt = build_task_prompt(case, repo_path, skill_dir, patch_path=patch_path)
    cmd = [
        claude_bin,
        "-p",
        "--output-format",
        "json",
        "--permission-mode",
        "bypassPermissions",
        "--max-turns",
        str(max_turns),
        "--add-dir",
        str(skill_dir.resolve()),
    ]

    env = os.environ.copy()
    env.pop("CLAUDECODE", None)

    t0 = time.monotonic()
    timed_out = False
    proc = subprocess.Popen(
        cmd,
        cwd=str(repo_path),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
    )
    try:
        stdout, stderr = proc.communicate(input=prompt, timeout=timeout)
        returncode = proc.returncode
    except subprocess.TimeoutExpired:
        timed_out = True
        returncode = -1
        kill_process_tree(proc.pid)
        try:
            stdout, stderr = proc.communicate(timeout=15)
        except subprocess.TimeoutExpired:
            stdout, stderr = "", ""
        stderr = (stderr or "") + f"\n[rsi_eval] Killed process tree after {timeout}s timeout\n"

    wall_ms = int((time.monotonic() - t0) * 1000)
    (case_dir / "stderr.log").write_text(stderr or "", encoding="utf-8")

    parsed = parse_claude_json_stdout(stdout or "")
    if parsed is not None:
        (case_dir / "raw_response.json").write_text(json.dumps(parsed, indent=2, ensure_ascii=False), encoding="utf-8")
        report_text = str(parsed.get("result") or "")
    else:
        (case_dir / "raw_stdout.txt").write_text(stdout or "", encoding="utf-8")
        report_text = ""

    (case_dir / "report.md").write_text(report_text, encoding="utf-8")

    metrics = build_case_metrics(
        {"case_id": case_id, "split": case.get("split", "unknown"), "commit": case["commit"], "bug_class": case.get("bug_class", "")},
        parsed,
        report_text,
        returncode,
        timed_out,
        wall_ms,
    )
    (case_dir / "metrics.json").write_text(json.dumps(metrics, indent=2, ensure_ascii=False), encoding="utf-8")
    return metrics


def write_run_summary(run_root: Path, run_id: str, skill_dir: str, repo: str, results: list[dict]) -> dict:
    summary = {
        "schema_version": "1.1",
        "run_id": run_id,
        "skill_dir": skill_dir,
        "repo": repo,
        "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "cases": [
            {
                "case_id": r["case_id"],
                "split": r["split"],
                "commit": r["commit"],
                "is_error": r["is_error"],
                "timed_out": r["timed_out"],
                "terminal_reason": r["terminal_reason"],
                "num_turns": r["num_turns"],
                "main_turns": r["transcript"].get("main_assistant_turns"),
                "subagent_turns": r["transcript"].get("subagent_total_turns"),
                "total_turns": r["transcript"].get("total_turns_combined"),
                "wall_ms": r["wall_ms"],
                "duration_ms": r["duration_ms"],
                "total_cost_usd": r["total_cost_usd"],
                "subagent_spawned": (r.get("subagent_stats") or {}).get("spawned"),
                "p0": r["compliance"]["p0_count"],
                "p1": r["compliance"]["p1_count"],
                "p2": r["compliance"]["p2_count"],
                "ledger_rows": r["compliance"]["ledger_row_count"],
                "used_stage0": r["transcript"].get("used_extract_seed_context"),
                "used_memory": r["transcript"].get("used_manage_memory"),
                "tool_errors": r["transcript"].get("tool_error_count"),
            }
            for r in results
        ],
    }
    (run_root / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    return summary


def cmd_run(args: argparse.Namespace) -> int:
    suite_path = Path(args.suite).resolve()
    repo_path = Path(args.repo).resolve()
    skill_dir = Path(args.skill_dir).resolve()
    out_dir = Path(args.out_dir).resolve() if args.out_dir else (skill_dir / ".rsi-workspace")

    suite = json.loads(suite_path.read_text(encoding="utf-8"))
    cases = suite.get("cases", [])
    if args.cases:
        wanted = {c.strip() for c in args.cases.split(",") if c.strip()}
        cases = [c for c in cases if c["id"] in wanted]
        if not cases:
            print(f"Error: no cases matched --cases={args.cases}", file=sys.stderr)
            return 2

    claude_bin = resolve_claude_bin()
    run_root = out_dir / "runs" / args.run_id
    run_root.mkdir(parents=True, exist_ok=True)

    results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futs = {
            pool.submit(
                run_single_case,
                claude_bin,
                case,
                repo_path,
                skill_dir,
                run_root,
                args.max_turns,
                args.timeout,
            ): case["id"]
            for case in cases
        }
        for fut in concurrent.futures.as_completed(futs):
            results.append(fut.result())

    order = {c["id"]: i for i, c in enumerate(cases)}
    results.sort(key=lambda r: order.get(r["case_id"], 999))
    summary = write_run_summary(run_root, args.run_id, str(skill_dir), str(repo_path), results)
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


def cmd_reanalyze(args: argparse.Namespace) -> int:
    run_root = Path(args.run_dir).resolve()
    old_summary_path = run_root / "summary.json"
    old_summary = json.loads(old_summary_path.read_text(encoding="utf-8")) if old_summary_path.exists() else {}

    results = []
    for p in sorted(run_root.iterdir()):
        if not p.is_dir():
            continue
        mpath = p / "metrics.json"
        rpath = p / "raw_response.json"
        rep_path = p / "report.md"
        if not mpath.exists():
            continue
        old_m = json.loads(mpath.read_text(encoding="utf-8"))
        parsed = json.loads(rpath.read_text(encoding="utf-8")) if rpath.exists() else None
        report_text = rep_path.read_text(encoding="utf-8") if rep_path.exists() else ""
        metrics = build_case_metrics(
            old_m,
            parsed,
            report_text,
            old_m.get("returncode"),
            bool(old_m.get("timed_out", False)),
            old_m.get("wall_ms"),
        )
        mpath.write_text(json.dumps(metrics, indent=2, ensure_ascii=False), encoding="utf-8")
        results.append(metrics)

    summary = write_run_summary(
        run_root,
        old_summary.get("run_id", run_root.name),
        old_summary.get("skill_dir", ""),
        old_summary.get("repo", ""),
        results,
    )
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


def load_run_metrics(run_dir: Path) -> dict[str, dict]:
    out = {}
    for p in sorted(run_dir.iterdir()):
        mpath = p / "metrics.json"
        if p.is_dir() and mpath.exists():
            data = json.loads(mpath.read_text(encoding="utf-8"))
            out[data["case_id"]] = data
    return out


def fmt_metric(m: dict | None) -> str:
    if not m:
        return "N/A"
    c = m.get("compliance", {})
    t = m.get("transcript", {})
    sub = (m.get("subagent_stats") or {}).get("spawned", 0)
    wall_s = round((m.get("wall_ms") or m.get("duration_ms") or 0) / 1000.0, 1)
    cost = m.get("total_cost_usd")
    cost_s = f"${cost:.2f}" if isinstance(cost, (int, float)) else "-"
    main_t = t.get("main_assistant_turns")
    sub_t = t.get("subagent_total_turns")
    tot_t = t.get("total_turns_combined")
    turns_s = f"{main_t}+{sub_t}={tot_t}" if main_t is not None and sub_t is not None else str(m.get("num_turns"))
    comp_ok = all([
        c.get("has_defect_contract"),
        c.get("has_calibration"),
        c.get("has_axis_0"),
        c.get("has_coverage_ledger"),
        c.get("has_signal_summary"),
    ])
    return (
        f"turns(main+sub)={turns_s} wall={wall_s}s cost={cost_s} "
        f"agents={sub} comp={'OK' if comp_ok else 'MISS'} "
        f"ledger={c.get('ledger_row_count')} err={t.get('tool_error_count', '?')} "
        f"P0/1/2={c.get('p0_count')}/{c.get('p1_count')}/{c.get('p2_count')}"
    )


def cmd_compare(args: argparse.Namespace) -> int:
    champ = load_run_metrics(Path(args.champion).resolve())
    chall = load_run_metrics(Path(args.challenger).resolve())
    all_ids = sorted(set(champ.keys()) | set(chall.keys()))

    lines = [
        "# RSI Champion vs Challenger Scoreboard",
        "",
        "| Case ID | Split | Champion | Challenger |",
        "| :--- | :--- | :--- | :--- |",
    ]
    for cid in all_ids:
        a = champ.get(cid)
        b = chall.get(cid)
        split = (b or a or {}).get("split", "?")
        lines.append(f"| `{cid}` | `{split}` | {fmt_metric(a)} | {fmt_metric(b)} |")
    print("\n".join(lines))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="RSI evaluation harness for gaussdb-bug-generalize.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("snapshot", help="Snapshot skill directory with SHA-256 manifest")
    s.add_argument("--skill-dir", required=True)
    s.add_argument("--name", required=True)
    s.add_argument("--out-dir", required=True)
    s.set_defaults(func=cmd_snapshot)

    r = sub.add_parser("run", help="Run Claude Code benchmark cases")
    r.add_argument("--run-id", required=True)
    r.add_argument("--suite", required=True)
    r.add_argument("--repo", required=True)
    r.add_argument("--skill-dir", required=True)
    r.add_argument("--out-dir", default="")
    r.add_argument("--cases", default="", help="Comma-separated case IDs to run")
    r.add_argument("--max-turns", type=int, default=40)
    r.add_argument("--timeout", type=int, default=1200)
    r.add_argument("--workers", type=int, default=3)
    r.set_defaults(func=cmd_run)

    ra = sub.add_parser("reanalyze", help="Recompute metrics and summary for an existing run directory")
    ra.add_argument("--run-dir", required=True)
    ra.set_defaults(func=cmd_reanalyze)

    c = sub.add_parser("compare", help="Compare Champion and Challenger run directories")
    c.add_argument("--champion", required=True)
    c.add_argument("--challenger", required=True)
    c.set_defaults(func=cmd_compare)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
