# gaussdb-bug-generalize

> Post-fix bug generalization (**举一反三** / Variant Analysis / Sibling Bug Hunting) Agent Skill for **GaussDB** and **openGauss** C++ database kernels — **v4.0 Quality-First Commercial GA**, validated across **3 RSI rounds (10 unseen commits: 7 Dev + 3 Blind Holdouts, plus 5 Golden Set cases = 15 total commits, 0 False Positives)** with balanced multi-file extraction, 1-hop cross-module symmetry graphs, strict invariant drift verification (`verify-invariants`), SARIF 2.1.0 CI export, and automated stdlib regression tests.

## Why This Skill Exists

When a database kernel team fixes a bug and understands its root cause, traditional static/AST rules either miss semantic variants (different variable names, parallel engines, multi-phase DDL ordering, equivalent AST nodes, cross-module binary parsers) or flood kernel developers with 80–95% false positives because syntax rules ignore domain invariants (`LWLock`, `MemoryContext`, `#ifdef ENABLE_MULTIPLE_NODES`, `ATController` pass ordering, `IsInplaceUpgrade` catalog rules).

**`gaussdb-bug-generalize` (v4.0)** replaces rule scanning with a 5-stage multi-agent investigation pipeline:

```text
Seed Commit / Pre-Commit Diff (--diff) + RCA
  │
  ▼ Stage 0 (One-Shot Python v4.0): balanced multi-file diff, file_diff_stats, round-robin pre-fix snippets, non-static callers, 1-hop related symmetry families & verified invariants
  ▼ Stage 1 (Semantic Defect Contract): semantic trust/resource/lifetime invariant + explicit exclusions + pre-fix calibration
  ▼ Stage 2 (Multi-Axis Planner): Axis 0 (Bypass, Pass-Order & Over-Restriction Regression) + Axes A–D
  ▼ Stage 3 (Thin Orchestrator ≤8 Turns → 3 Foreground Hunters ≤22 Turns Each): deep check-before-alloc & multi-surface verification
  ▼ Stage 4 (Adversarial Skeptic ≤20 Turns + Optional SQL Sandbox): independent 7-dim statement-order refutation + P1→P0 repro
  ▼ Stage 5 (Delivery & CI/Flywheel): P0/P1/P2 report + Coverage Ledger + SARIF 2.1.0 / JSON export + verify-invariants drift check
```

## Project Layout

```text
gaussdb-bug-generalize/
├── SKILL.md                                     # Main Agent Skill thin-orchestrator (v4.0)
├── CHANGELOG.md                                 # v2.0 → v2.1 → v3.0 → v4.0 RSI evolution log
├── scripts/
│   ├── extract_seed_context.py                  # Stage 0 v4.0: balanced multi-file diff, round-robin snippets, 1-hop related families
│   ├── manage_memory.py                         # Knowledge Flywheel CLI + `verify-invariants --strict` drift verifier
│   ├── report_to_sarif.py                       # Commercial CI exporter (SARIF 2.1.0 & structured JSON)
│   └── verify_sql_repro.py                      # Optional Stage 4b SQL/ASan sandbox reproducer harness
├── references/
│   ├── kernel-symmetry-map.json                 # 17 GaussDB/openGauss architectural symmetry families + 1-hop edges (v4.0)
│   ├── defect-contract-schema.md                # Defect Contract & calibration schema
│   ├── hunter-certificate-protocol.md           # Semi-formal proof, ≤22-turn deep-mining & check-before-alloc protocol (v4.0)
│   ├── skeptic-verification-protocol.md         # Independent 7-dim checklist, ≤20-turn statement-order refutation (v4.0)
│   ├── dynamic-verifier-protocol.md             # Optional Stage 4b SQL sandbox verification guide
│   ├── clangd-integration.md                    # Optional clangd-mcp + compile_commands.json setup
│   └── report-template.md                       # Tiered report & auditable Coverage Ledger template (v4.0)
├── memory/
│   ├── learned-invariants.json                  # 17 verified openGauss/GaussDB kernel invariants (100% verify-invariants PASS)
│   └── contracts/                               # Archive for confirmed Defect Contracts
├── tests/
│   └── test_skill_scripts.py                    # Deterministic stdlib unittest suite (8 tests)
└── evals/
    ├── golden_set.json                          # 5 verified openGauss benchmark cases (Recall/Precision)
    ├── rsi_suite.json                           # 10 unseen openGauss RSI cases (7 dev + 3 blind holdout)
    ├── rsi_eval.py                              # Reusable Claude Code Champion/Challenger RSI harness
    └── README.md                                # Regression & 3-round RSI evaluation guide
```

## Quick Start

### Install as an Agent Skill

- **Antigravity**: Copy this directory to `~/.gemini/config/skills/gaussdb-bug-generalize`
- **Claude Code**: Copy this directory to `~/.claude/skills/gaussdb-bug-generalize`
- **Project-local**: Copy to `<your-kernel-repo>/.agents/skills/gaussdb-bug-generalize`

### Run Stage 0, CI SARIF Export & Unit Tests

Zero third-party Python dependencies (Python 3 stdlib only):

```bash
# Stage 0 on a post-fix commit SHA, pre-commit --diff, OR unfixed pre-fix --location:
python scripts/extract_seed_context.py --repo /path/to/openGauss-server --commit <commit-sha>
python scripts/extract_seed_context.py --repo /path/to/openGauss-server --diff patch.diff
python scripts/extract_seed_context.py --repo /path/to/openGauss-server \
  --location src/gausskernel/process/job/gs_job_manager.cpp:1153-1166 \
  --rca "run_procedure_job concatenates argument values into SQL without escaping"

# Verify learned invariants have zero file/line/symbol drift against your target kernel tree
python scripts/manage_memory.py verify-invariants --repo /path/to/openGauss-server --strict

# Convert any Stage 5 report to SARIF 2.1.0 or JSON for CI/GitLab/GitHub Code Scanning
python scripts/report_to_sarif.py --input report.md --format sarif --out findings.sarif

# Run deterministic unit tests
python -m unittest discover -s tests -v
```

### Trigger in Conversation

In Antigravity or Claude Code, simply say (post-fix OR pre-fix before writing a patch):

> 帮我针对 commit `<sha>` 在 `<repo-path>` 里做一次举一反三充分排查
>
> 或者（还没写补丁，刚定位到根因）：
> `src/gausskernel/process/job/gs_job_manager.cpp:1153-1166` 还没修，根因是存储过程作业参数未转义直接拼入 SQL，帮我先举一反三排查同类问题和修复边界

### Optional Upgrades

1. **Compiler-Grade Navigation (`clangd-mcp`)**: Connect your CI `compile_commands.json` per [`references/clangd-integration.md`](references/clangd-integration.md) to cut Hunter/Skeptic turn count on macro-heavy C++ code.
2. **Dynamic SQL Sandbox Proof (Stage 4b)**: Set `GAUSS_SANDBOX_HOST`, `GAUSS_SANDBOX_PORT`, `GAUSS_SANDBOX_DB`, and `GAUSS_SANDBOX_USER` pointing to a non-production Debug/ASan instance to upgrade SQL-triggerable `P1` findings to **0-FP `P0 Verified`** via `scripts/verify_sql_repro.py`.

## RSI Validation Highlights (15 Verified `openGauss-server` Commits, 0 FPs)

- **Golden Set (5 cases)**: `9dc1b0a342` (OpFusion/lightProxy UAF), `20f473e9e1` (VecHashJoin/Row `RIGHT_ANTI_FULL`), `b08093bccb` (CStore `uint16` overflow), `b8d47ce376` (GUC `g_instance` `assign_hook` bypass), `cbec7dc9d6` (Expression index `OpExpr` + relcache inline surface).
- **RSI Suite Rounds 1–3 (10 unseen cases: 7 Dev + 3 Blind Holdouts)**:
  - **Round 1 (`v2.0 → v2.1`)**: Verified in-contract TPs `6 → 9` (`+50%`, `0` FPs), protocol compliance `2/3 → 3/3` (fixed Blind Holdout 1 `e48a0516c3` premature exit, recovering `OpFusion::checkLogStatement`, `OpFusion::auditRecord`, and `lightProxy::runMsg` UAF), deduplicated turns `498 → 252` (`-49.4%`), cost `$50.27 → $31.32` (`-37.7%`).
  - **Round 2 (`v2.1 → v3.0`)**: Eliminated 1-line control-flow stall on `7a7c8e6d23` (`69` turns / `632s` / `0` FPs), uncovered 3 additional unfixed `pg_cbm_*` privilege bugs on `969a39a4d3` (`cbmfuncs.cpp`), surfaced `ATController` pass-ordering + `reloptions` `collate` bypasses on 35k-line `tablecmds.cpp` (`43e74880d6`), and improved Blind Holdout 2 (`bd61ee7e68`) compliance `MISS → OK` with `-34.5%` turns and `-28.7%` cost (`0` FPs).
  - **Round 3 (`v3.0 → v4.0` Quality-First GA)**: Across 4 stress-test cases (`dev-1`, 7-file `dev-6`, security `dev-7`, and 650-line Blind Holdout 3 `53c15e87c0`), achieved **4/4 `comp=OK`, `0` tool errors, `0` timeouts, `0` FPs**, boosting total verified TPs `7 → 9` (`P1`: `1 → 2`): recovered `dev-1` recall **`1 → 5` TPs** (`DataRcvReceive` P1 OOB/underflow + `logicalrep_read_tuple` + brand-new HTAP `ParsePopulateImcsParam` pre-check `palloc` + WLM `get_computepool_state` over-read + logical `START_REPLICATION` regression), upgraded `dev-7` to a **P1 cross-user SQLi escalation chain** (`define_program_argument` + `run_procedure_job`), and independently caught the `pg_recvlogical.cpp` `'k'` keepalive 32-byte OOB patch bypass + `DataRcvReceive` on Blind Holdout 3.
