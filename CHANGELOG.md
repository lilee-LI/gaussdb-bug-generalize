# Changelog

## v4.1.0 — Native Pre-Fix RCA Mode (`--location`)
- **Pre-Fix / Unfixed Root-Cause Mode (`scripts/extract_seed_context.py` v4.1)**:
  - Added `--location <rel_path[:line|start-end]>` (repeatable), `--func`, `--symbol`, and `--rca` flags so engineers can run full 5-stage bug generalization **before writing a patch**.
  - Emits an isomorphic Stage 0 JSON (`schema_version: "4.1"`, `mode: "pre_fix_rca"`) directly from current workspace source files, automatically resolving enclosing function headers, `pre_fix_calibration_snippets` (`source: "workspace_current"`), `same_file_sibling_functions`, `matched_symmetry_families`, 1-hop `related_symmetry_families`, `matched_invariants`, `historical_cochange_files`, and `caller_cooccurrence`.
- **Dual-Mode Axis 0 & Trigger Guidance (`SKILL.md`, `references/hunter-certificate-protocol.md`, `references/report-template.md`)**:
  - Updated triggers and workflow to cover both post-fix patch auditing (`--commit`/`--diff`) and pre-fix design-surface auditing (`--location`: enumerating equivalent channels, pass ordering, check-vs-exec surfaces, and over-restriction hazards before coding).
- **Tests & Live Verification**:
  - Added `test_pre_fix_location_rca_mode` to `tests/test_skill_scripts.py` (9/9 PASS) and verified end-to-end Pre-Fix RCA execution via Claude Code on an unfixed `openGauss-server` bug.

## v4.0.0 — Quality-First Commercial GA (RSI Round 3)
- **Zero-Starvation Multi-File Stage 0 Extractor (`scripts/extract_seed_context.py` v4.0)**:
  - Balanced per-file diff budgeting (`--max-diff-lines` default `360`) + `file_diff_stats` so every modified file in 5–10 file kernel commits remains visible.
  - Round-robin multi-file `pre_fix_calibration_snippets` (up to 6) and `same_file_sibling_functions` (up to 20 across 6 source files ordered by substantive hunk weight).
  - Expanded `CPP_STOPWORDS` (filtering `u_sess`, `g_instance`, `StringInfo*`, `appendStringInfo*`) and non-`static` prioritization in `caller_cooccurrence`.
  - Added 1-hop `related_symmetry_families` resolution from `references/kernel-symmetry-map.json` for cross-module Axis D recall.
- **Quality-First Deep Mining & Thin-Orchestrator Discipline (`SKILL.md`, `references/*` v4.0)**:
  - Restored strict `≤8` main-turn thin-orchestrator role separation while expanding deep-mining budgets to **3 foreground Hunters (`≤22` turns each)** and **1 consolidated Skeptic (`≤20` turns)**.
  - Added mandatory Hunter **Deep Verification Checklist** (check-before-alloc ordering, `uint32 len+1` wrap & `size_t` underflow, all-exits cleanup symmetry, multi-surface serialization, 1-hop Axis D audit) and Skeptic statement-order verification before applying learned-invariant exemptions.
  - Added explicit Windows `/tmp` prohibition in Stage 0 and mandatory `Axis 0 Patch-Bypass & Regression Audit` summary line in `references/report-template.md`.
- **Invariant Drift Protection & Symmetry Expansion**:
  - Added `scripts/manage_memory.py verify-invariants --repo <path> [--strict]` (caught and fixed 2 drifted file paths in `INV-003` and `INV-009` immediately).
  - Tightened `INV-009` (`pq_copymsgbytes` does not protect pre-call `palloc`) and added `INV-014`..`INV-017` (17/17 strict PASS against `openGauss-server`).
  - Added `external_command_exec` family and 1-hop `related_families` edges to `references/kernel-symmetry-map.json` (17 families total).
- **Testing & RSI Round 3 Verification**:
  - Expanded `tests/test_skill_scripts.py` to 8 deterministic stdlib tests and `evals/rsi_suite.json` to 10 unseen cases (7 Dev + 3 Blind Holdouts).
  - Verified 4/4 `comp=OK`, `0` timeouts, `0` tool errors, `0` FPs across `dev-1` (`1 → 5` TPs incl. new HTAP `ParsePopulateImcsParam`), `dev-6`, `dev-7` (P1 cross-user escalation), and Blind Holdout 3 (`53c15e87c0`).

## v3.0.0 — Commercial Release (RSI Round 2)
- **One-Shot Stage 0 (`scripts/extract_seed_context.py`)**:
  - Filters build/error macro noise (`ENABLE_*`, `USE_*`, `HAVE_*`, `PGXC`, `ERRCODE_*`, `MOD_*`) from `top_diff_identifiers` and `caller_cooccurrence`.
  - Adds `anchors.fallback_body_identifiers` for tiny/1-line diffs.
  - Embeds `pre_fix_calibration_snippets` (for both `--commit` and `--diff` modes) and `matched_invariants` (`--with-invariants`, default enabled) so Stage 0 completes in a single call.
- **Anti-Stall & Tight 4-Turn Orchestrator Cadence (`SKILL.md`, `references/*`)**:
  - Explicitly forbids `Write`/`Edit` and ad-hoc temp-directory scanner scripts (eliminated 40-turn stall on 1-line control-flow audits).
  - Enforces 2–3 foreground Hunters (`≤14` turns each) and 1 consolidated foreground Skeptic (`≤14` turns, auditing `SUSPECT` certificates only), plus `Glob`-before-`Read` path hygiene and explicit negative-control precision.
- **Knowledge & Symmetry Expansion**:
  - Added `htap_imcs_ddl` and `fenced_udf_admin_builtins` to `references/kernel-symmetry-map.json` (16 families total).
  - Added `INV-011` (`IsInplaceUpgrade` builtin `proacl` rule), `INV-012` (threadpool signal & xlog delay gates), and `INV-013` (`ATController` Phase-1 prep vs ascending Phase-2 pass ordering & shm-only IMCS descriptors) to `memory/learned-invariants.json`.
- **Commercial CI & Verification Tooling**:
  - Added `scripts/report_to_sarif.py` (SARIF 2.1.0 & structured JSON exporter).
  - Added `tests/test_skill_scripts.py` (deterministic stdlib `unittest` suite).
  - Expanded `evals/rsi_suite.json` to 7 unseen cases (5 Dev + 2 Blind Holdouts) and upgraded `evals/rsi_eval.py` with streaming-chunk turn deduplication and `--diff` mode support.

## v2.1.0 — RSI Round 1 Evolution
- Eliminated background-subagent premature exits in headless `claude -p` mode via strict foreground parallel dispatch (`run_in_background: false`).
- Added Axis 0 item #5 (fix-induced over-restriction / regression check) and strict Section 2 vs Section 3 scope separation.
- Upgraded `extract_seed_context.py` to strip C comments/strings, prioritize newly added functions, and surface `same_file_sibling_functions`.
- Added `job_scheduler_events` and `wlm_internode_protocol` families and `INV-008`~`INV-010`.
- Built `evals/rsi_eval.py` and `evals/rsi_suite.json` with Windows `claude.exe` process-tree cleanup.

## v2.0.0 — Initial Release
- 5-stage Hunter/Skeptic pipeline, Stage 0 extractor, Knowledge Flywheel (`manage_memory.py`), optional Stage 4b SQL reproducer (`verify_sql_repro.py`), 12-family symmetry map, and 5-case openGauss `golden_set.json`.
