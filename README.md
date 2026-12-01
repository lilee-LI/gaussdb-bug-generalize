# gaussdb-bug-generalize

> Post-fix bug generalization (**举一反三** / Variant Analysis / Sibling Bug Hunting) Agent Skill for **GaussDB** and **openGauss** C++ database kernels — designed for **high auditable recall** and **low false-positive noise** without relying on brittle, high-FP AST/static rules.

## Why This Skill Exists

When a database kernel team fixes a bug and understands its root cause, traditional static/AST rules either miss semantic variants (different variable names, parallel engines, equivalent AST nodes) or flood kernel developers with 80–95% false positives because syntax rules ignore domain invariants (`LWLock`, `MemoryContext`, `#ifdef ENABLE_MULTIPLE_NODES`, single-threaded init phases).

**`gaussdb-bug-generalize`** replaces rule scanning with a 5-stage multi-agent investigation pipeline:

```text
Seed Commit / Diff + RCA
  │
  ▼ Stage 0 (Deterministic Python): diff, hunk spans, git co-change, caller co-occurrence, symmetry map
  ▼ Stage 1 (Defect Contract): violated invariant + explicit exclusions + pre-fix calibration
  ▼ Stage 2 (Multi-Axis Planner): Axis 0 (Patch Bypass) + Axes A–D (Lifecycle, Symmetry, Anchors, Semantics)
  ▼ Stage 3 (Parallel Hunters): semi-formal Logical Certificates (file:line proofs + ABSTAIN rule)
  ▼ Stage 4 (Adversarial Skeptic + Optional SQL Sandbox): independent 7-dim refutation + P1→P0 repro
  ▼ Stage 5 (Delivery & Flywheel): P0/P1/P2 report + Auditable Coverage Ledger + learned-invariants memory
```

## Project Layout

```text
gaussdb-bug-generalize/
├── SKILL.md                                     # Main Agent Skill orchestrator (v2.1)
├── scripts/
│   ├── extract_seed_context.py                  # Stage 0: diff, spans, co-change, caller co-occurrence (v2.1)
│   ├── manage_memory.py                         # Knowledge Flywheel CLI (invariants & archived contracts)
│   └── verify_sql_repro.py                      # Optional Stage 4b SQL/ASan sandbox reproducer harness
├── references/
│   ├── kernel-symmetry-map.json                 # 14 GaussDB/openGauss architectural symmetry families
│   ├── defect-contract-schema.md                # Defect Contract & calibration schema
│   ├── hunter-certificate-protocol.md           # Semi-formal proof & ≤15-turn discipline
│   ├── skeptic-verification-protocol.md         # Independent 7-dim checklist & tier rubric
│   ├── dynamic-verifier-protocol.md             # Optional Stage 4b SQL sandbox verification guide
│   ├── clangd-integration.md                    # Optional clangd-mcp + compile_commands.json setup
│   └── report-template.md                       # Tiered report & auditable Coverage Ledger template
├── memory/
│   ├── learned-invariants.json                  # Pre-seeded verified openGauss/GaussDB kernel invariants
│   └── contracts/                               # Archive for confirmed Defect Contracts
└── evals/
    ├── golden_set.json                          # 5 verified openGauss benchmark cases (Recall/Precision)
    ├── rsi_suite.json                           # 3 unseen openGauss RSI dev/holdout cases
    ├── rsi_eval.py                              # Reusable Claude Code Champion/Challenger harness
    └── README.md                                # Regression & RSI evaluation guide
```

## Quick Start

### Install as an Agent Skill

- **Antigravity**: Copy this directory to `~/.gemini/config/skills/gaussdb-bug-generalize`
- **Claude Code**: Copy this directory to `~/.claude/skills/gaussdb-bug-generalize`
- **Project-local**: Copy to `<your-kernel-repo>/.agents/skills/gaussdb-bug-generalize`

### Run Stage 0 Deterministically

Zero third-party Python dependencies (Python 3 stdlib only):

```bash
python scripts/extract_seed_context.py --repo /path/to/openGauss-server --commit <commit-sha>
python scripts/manage_memory.py query-invariants --subsystems "execution_engines,threadpool_session_guc"
```

### Trigger in Conversation

In Antigravity or Claude Code, simply say:

> 帮我针对 commit `<sha>` 在 `<repo-path>` 里做一次举一反三充分排查

### Optional Upgrades

1. **Compiler-Grade Navigation (`clangd-mcp`)**: Connect your CI `compile_commands.json` per [`references/clangd-integration.md`](references/clangd-integration.md) to cut Hunter/Skeptic turn count in half on macro-heavy C++ code.
2. **Dynamic SQL Sandbox Proof (Stage 4b)**: Set `GAUSS_SANDBOX_HOST`, `GAUSS_SANDBOX_PORT`, `GAUSS_SANDBOX_DB`, and `GAUSS_SANDBOX_USER` pointing to a non-production Debug/ASan instance to upgrade SQL-triggerable `P1` findings to **0-FP `P0 Verified`** via `scripts/verify_sql_repro.py`.

## Validation Highlights (openGauss-server)

Tested across 5 real, diverse openGauss bugfix commits (recorded in [`evals/golden_set.json`](evals/golden_set.json)) with independent Hunter + Skeptic agents and cross-model verification via Claude Code:

- **`9dc1b0a342` (OpFusion UAF)** → Uncovered unfixed sibling UAF in distributed CN `lightProxy::storeLightProxy` (`ENABLE_MULTIPLE_NODES`).
- **`20f473e9e1` (VecHashJoin `RIGHT_ANTI_FULL`)** → Uncovered unfixed row-executor `nodeHashjoin.cpp` twin rescan bug, `hj_PreTuple` bucket-head corruption, and `vechashjoin` `JOIN_RIGHT` match-flag reset bug (3/3 cross-model confirmed).
- **`b08093bccb` (CStore Numeric Repeat Overflow)** → Uncovered `StringCoder`/`DicCoder` `uint16` truncation and `hashValue % 0` (`SIGFPE`), while Skeptic accurately flagged upstream 60k / `COMPRESS_NO` gates.
- **`b8d47ce376` (GUC `g_instance` Thread-Init Race)** → Uncovered Axis 0 bypass where `assign_hook` (`assign_ss_*`) still overwrites `g_instance` before the new guard (cross-model confirmed).
- **`cbec7dc9d6` (Expression Index Owner Resolution)** → Executed natively in Claude Code; Skeptic refuted 2 false positives (`index_concurrently_create_copy`, `CHECK`/`ii_Predicate`) while surfacing `OpExpr` walker omission and raw-vs-relcache inline surface mismatch.
