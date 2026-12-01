# Changelog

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
