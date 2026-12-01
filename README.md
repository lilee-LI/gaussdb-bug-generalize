# gaussdb-bug-generalize

> Post-fix bug generalization (**举一反三** / Variant Analysis / Sibling Bug Hunting) Agent Skill for **GaussDB** and **openGauss** C++ database kernels — **v3.0 Commercial Edition**, validated across 2 RSI rounds (7 unseen commits: 5 Dev + 2 Blind Holdouts) with SARIF 2.1.0 CI export and automated regression tests.

## Why This Skill Exists

When a database kernel team fixes a bug and understands its root cause, traditional static/AST rules either miss semantic variants (different variable names, parallel engines, multi-phase DDL ordering, equivalent AST nodes) or flood kernel developers with 80–95% false positives because syntax rules ignore domain invariants (`LWLock`, `MemoryContext`, `#ifdef ENABLE_MULTIPLE_NODES`, `ATController` pass ordering, `IsInplaceUpgrade` catalog rules).

**`gaussdb-bug-generalize` (v3.0)** replaces rule scanning with a 5-stage multi-agent investigation pipeline:

```text
Seed Commit / Pre-Commit Diff (--diff) + RCA
  │
  ▼ Stage 0 (One-Shot Python): diff, hunk spans, comment/macro-filtered anchors, pre-fix snippets, matched invariants, symmetry map
  ▼ Stage 1 (Defect Contract): violated invariant + explicit exclusions + pre-fix calibration
  ▼ Stage 2 (Multi-Axis Planner): Axis 0 (Bypass, Pass-Order & Over-Restriction Regression) + Axes A–D
  ▼ Stage 3 (2–3 Foreground Hunters): semi-formal Logical Certificates (≤14-turn anti-stall budget)
  ▼ Stage 4 (Adversarial Skeptic + Optional SQL Sandbox): independent 7-dim refutation + P1→P0 repro
  ▼ Stage 5 (Delivery & CI/Flywheel): P0/P1/P2 report + Coverage Ledger + SARIF 2.1.0 / JSON export + learned memory
```

## Project Layout

```text
gaussdb-bug-generalize/
├── SKILL.md                                     # Main Agent Skill orchestrator (v3.0)
├── CHANGELOG.md                                 # v2.0 → v2.1 → v3.0 RSI evolution log
├── scripts/
│   ├── extract_seed_context.py                  # Stage 0 v3.0: one-shot diff/commit, pre-fix calibration & invariants
│   ├── manage_memory.py                         # Knowledge Flywheel CLI (invariants & archived contracts)
│   ├── report_to_sarif.py                       # Commercial CI exporter (SARIF 2.1.0 & structured JSON)
│   └── verify_sql_repro.py                      # Optional Stage 4b SQL/ASan sandbox reproducer harness
├── references/
│   ├── kernel-symmetry-map.json                 # 16 GaussDB/openGauss architectural symmetry families (v3.0)
│   ├── defect-contract-schema.md                # Defect Contract & calibration schema
│   ├── hunter-certificate-protocol.md           # Semi-formal proof & ≤14-turn anti-stall discipline
│   ├── skeptic-verification-protocol.md         # Independent 7-dim checklist, ≤14-turn budget & tier rubric
│   ├── dynamic-verifier-protocol.md             # Optional Stage 4b SQL sandbox verification guide
│   ├── clangd-integration.md                    # Optional clangd-mcp + compile_commands.json setup
│   └── report-template.md                       # Tiered report & auditable Coverage Ledger template
├── memory/
│   ├── learned-invariants.json                  # 13 verified openGauss/GaussDB kernel invariants
│   └── contracts/                               # Archive for confirmed Defect Contracts
├── tests/
│   └── test_skill_scripts.py                    # Deterministic stdlib unittest suite
└── evals/
    ├── golden_set.json                          # 5 verified openGauss benchmark cases (Recall/Precision)
    ├── rsi_suite.json                           # 7 unseen openGauss RSI cases (5 dev + 2 blind holdout)
    ├── rsi_eval.py                              # Reusable Claude Code Champion/Challenger RSI harness
    └── README.md                                # Regression & RSI evaluation guide
```

## Quick Start

### Install as an Agent Skill

- **Antigravity**: Copy this directory to `~/.gemini/config/skills/gaussdb-bug-generalize`
- **Claude Code**: Copy this directory to `~/.claude/skills/gaussdb-bug-generalize`
- **Project-local**: Copy to `<your-kernel-repo>/.agents/skills/gaussdb-bug-generalize`

### Run Stage 0, CI SARIF Export & Unit Tests

Zero third-party Python dependencies (Python 3 stdlib only):

```bash
# Stage 0 on a commit SHA (or pass --diff patch.diff for pre-commit MR review)
python scripts/extract_seed_context.py --repo /path/to/openGauss-server --commit <commit-sha>

# Convert any Stage 5 report to SARIF 2.1.0 or JSON for CI/GitLab/GitHub Code Scanning
python scripts/report_to_sarif.py --input report.md --format sarif --out findings.sarif

# Run deterministic unit tests
python -m unittest discover -s tests -v
```

### Trigger in Conversation

In Antigravity or Claude Code, simply say:

> 帮我针对 commit `<sha>` 在 `<repo-path>` 里做一次举一反三充分排查

### Optional Upgrades

1. **Compiler-Grade Navigation (`clangd-mcp`)**: Connect your CI `compile_commands.json` per [`references/clangd-integration.md`](references/clangd-integration.md) to cut Hunter/Skeptic turn count on macro-heavy C++ code.
2. **Dynamic SQL Sandbox Proof (Stage 4b)**: Set `GAUSS_SANDBOX_HOST`, `GAUSS_SANDBOX_PORT`, `GAUSS_SANDBOX_DB`, and `GAUSS_SANDBOX_USER` pointing to a non-production Debug/ASan instance to upgrade SQL-triggerable `P1` findings to **0-FP `P0 Verified`** via `scripts/verify_sql_repro.py`.

## RSI Validation Highlights (12 Verified `openGauss-server` Commits)

- **Golden Set (5 cases)**: `9dc1b0a342` (OpFusion/lightProxy UAF), `20f473e9e1` (VecHashJoin/Row `RIGHT_ANTI_FULL`), `b08093bccb` (CStore `uint16` overflow), `b8d47ce376` (GUC `g_instance` `assign_hook` bypass), `cbec7dc9d6` (Expression index `OpExpr` + relcache inline surface).
- **RSI Suite Round 1 & Round 2 (7 unseen cases: 5 Dev + 2 Blind Holdouts)**:
  - **Round 1 (`v2.0 → v2.1`)**: Verified in-contract TPs `6 → 9` (`+50%`, `0` FPs), protocol compliance `2/3 → 3/3` (fixed blind holdout `e48a0516c3` premature exit, recovering `OpFusion::checkLogStatement`, `OpFusion::auditRecord`, and `lightProxy::runMsg` UAF), deduplicated turns `498 → 252` (`-49.4%`), cost `\$50.27 → \$31.32` (`-37.7%`).
  - **Round 2 (`v2.1 → v3.0`)**: Eliminated 1-line control-flow stall on `7a7c8e6d23` (`69` turns / `632s` / `0` FPs), uncovered 3 additional unfixed `pg_cbm_*` privilege bugs on `969a39a4d3` (`cbmfuncs.cpp`), surfaced `ATController` pass-ordering + `reloptions` `collate` bypasses on 35k-line `tablecmds.cpp` (`43e74880d6`), and improved Blind Holdout 2 (`bd61ee7e68`) compliance `MISS → OK` with `-34.5%` turns and `-28.7%` cost (`0` FPs).
