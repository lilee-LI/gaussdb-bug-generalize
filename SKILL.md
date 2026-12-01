---
name: gaussdb-bug-generalize
description: >-
  Post-fix bug generalization ("举一反三" / variant analysis / sibling bug hunting)
  for GaussDB and openGauss C++ database kernel codebases. Trigger whenever the user
  has found or fixed a kernel bug (with a commit hash, diff, or root cause analysis)
  and wants to systematically hunt for similar/sibling bugs across the codebase without
  relying on high-false-positive AST/static rules. Also trigger on phrases like
  "举一反三", "同类问题排查", "排查同类bug", "variant analysis", "sibling bug",
  "修完这个bug查一下其他地方有没有类似问题", or "充分排查".
---

# GaussDB / openGauss Bug Generalization Skill (v2.1)

Systematically hunt for sibling bugs, patch bypasses, fix-induced regressions, and semantic
variants in a C++ database kernel after a bug has been fixed and its root cause is
understood — aiming for **high auditable recall**, **low false-positive noise**, **tight
turn/cost discipline**, and **cross-session learning** without brittle AST rules.

## Core Design Principles

1. **Invariant over Syntax**: Kernel bugs violate semantic invariants (lock ordering,
   lifetime/registry consistency, enum completeness, thread-vs-session isolation, bounds vs
   payload framing). Abstract the *violated invariant* and *explicit exclusions* before scanning.
2. **Audit the Patch Itself First (Axis 0)**: Kernel fixes often leave an equivalent bypass
   channel open OR introduce an **over-restriction regression** that breaks legitimate
   variable-size callers, special topologies, or valid sibling paths.
3. **Orchestrator / Hunter / Skeptic Separation**: The main orchestrator MUST NOT perform
   exhaustive code scanning itself (target **≤12 main turns**). Delegate axis sweeps to
   **2–3 foreground parallel Hunters** (≤15 tool turns each), then route all `SUSPECT`s to
   **1 independent foreground Skeptic** (≤18 tool turns) loaded with `learned-invariants.json`.
4. **Foreground Parallelism & Native Tools**: Always spawn subagents in the **foreground**
   (`run_in_background: false`) in a single batched turn — never launch background subagents
   and never end a turn with "waiting for subagents" text (which terminates headless `-p` runs
   prematurely). Prefer batched native `Read(offset, limit)` and `Grep` over `Bash` loops, and
   never write temp files to `/tmp` (not portable on Windows).
5. **Strict Contract Scope & Tiering**: Only findings within the Defect Contract (or Axis 0
   bypass/regression) belong in Section 2 (`P0`/`P1`/`P2`). Out-of-scope bugs noticed along
   the way go into Section 3 ("Incidental / Out-of-Scope Observations").

---

## End-to-End Workflow (Stages 0 – 5)

### Stage 0: Extract Seed Context & Load Team Memory (Single Turn)

In **one parallel batch**, read needed reference files and run BOTH bundled scripts:

```bash
python "<skill-dir>/scripts/extract_seed_context.py" --repo "<repo-path>" --commit "<commit-sha>"
python "<skill-dir>/scripts/manage_memory.py" query-invariants --subsystems "<matched-subsystems>"
```

`extract_seed_context.py` (v2.1) outputs compact JSON containing:
- Commit metadata, unified diff, clean `changed_hunk_spans`, and comment/string-stripped
  `anchors` (with newly added functions prioritized in `modified_function_names`),
- `same_file_sibling_functions` (nearby/prefix-matching siblings in the edited files),
- `matched_symmetry_families` from `references/kernel-symmetry-map.json`,
- `historical_cochange_files` and `caller_cooccurrence`.

If the user supplies a patch file instead of a commit SHA, pass `--diff "<patch-file>"`.
If subsystems are not yet known, pass `--subsystems "global"` first, then re-query once matched.

---

### Stage 1: Extract Defect Contract & Calibrate

Read `references/defect-contract-schema.md` and construct a structured **Defect Contract**:
- `invariant`: Exact kernel contract violated.
- `trigger_conditions` (`C1..Cn`): Concrete state transitions / preconditions required.
- `exclusions` (`E1..En`): Safe idioms that must NOT be flagged (include relevant entries
  from `memory/learned-invariants.json`).
- `patch_bypass_hypotheses`: Alternate writers/readers/AST surfaces AND over-restriction
  hypotheses for Axis 0.
- `calibration_check`: Verify against the **pre-fix** seed code (`git show <sha>^:<file>` or
  diff `-` lines) that every `C1..Cn` maps to exact lines and no `E1..En` triggers.

---

### Stage 2: Build Multi-Axis Expansion Plan (Axes 0 + A–D)

Plan **2 to 5 orthogonal expansion axes** (skip axes that genuinely do not apply):

- **Axis 0 — Patch Completeness, Bypass & Regression Audit (Mandatory)**:
  1. Equivalent write/read channels bypassing the new guard (`assign_hook`, helpers, setters),
  2. Equivalent AST/enum/type siblings missed (`OpExpr` vs `FuncExpr`, `JOIN_RIGHT` vs `JOIN_RIGHT_ANTI_FULL`),
  3. Surface mismatch between check-time and execution-time representations (raw vs inlined/relcache),
  4. Error/early-return paths (`PG_CATCH`, `ereport`, `Reset`, `tearDown`),
  5. **Fix-induced over-restriction / regression**: Does the added cap, check, or guard break
     legitimate variable-size payloads, special topologies, or valid sibling callers?
- **Axis A — Same-Object / Same-Subsystem Full Lifecycle**: Remaining branches, cleanup,
  rescan, abort, redo/undo, and session-switch touching the same struct/enum/lock/table.
- **Axis B — Kernel Symmetry & Co-Occurrence Siblings**: `matched_symmetry_families`,
  `same_file_sibling_functions`, `historical_cochange_files`, and `caller_cooccurrence`.
- **Axis C — Symbol / API / Type Anchors**: Targeted `clangd` `find_references` (if
  configured) or `Grep` on the exact enum, API primitive, macro, or typedef.
- **Axis D — Cross-Module Semantic Siblings**: Other kernel modules implementing the same
  semantic pattern under different names.

---

### Stage 3: Consolidated Foreground Hunters (≤15 Turns Each)

Read `references/hunter-certificate-protocol.md`.

Consolidate planned axes into **2–3 foreground Hunter subagents** (`run_in_background: false`,
launched together in **one** orchestrator turn):
- **Hunter 1**: Axis 0 (Patch Bypass & Over-Restriction Regression) + Axis A (Same-Object Lifecycle)
- **Hunter 2**: Axis B (Symmetry / Co-Change / Same-File Siblings) + Axis C (Symbol Anchors)
- **Hunter 3 (optional)**: Axis D (Cross-Module Semantics — only if applicable)

Give each Hunter the Defect Contract, exact target list, Stage 0 file/line anchors, relevant
`learned-invariants.json` entries, and an explicit **≤15 tool-turn budget** using batched native
`Read(offset, limit)` and `Grep`. Every `SUSPECT` **must** carry a Semi-Formal Logical
Certificate (`file:line` chain, `C1..Cn` mapping, `E1..En` rebuttal, trigger, `#ifdef`/GUC guards),
plus a Coverage Table of all checked targets.

---

### Stage 4: Adversarial Skeptic Verification + Optional Dynamic Proof

#### Stage 4a — Consolidated Independent Skeptic (Mandatory, ≤18 Turns)
Read `references/skeptic-verification-protocol.md`.

**Never report raw Hunter suspects directly.** Spawn **1 independent foreground Skeptic
subagent** (`run_in_background: false`; split into 2 only if `>8` suspects) with fresh context,
giving it:
- All Hunter `SUSPECT` certificates,
- Relevant entries from `memory/learned-invariants.json`,
- Explicit **≤18 tool-turn budget** (batch native `Read` calls across all suspects first),
- Sole objective: **disprove each suspect** along all 7 adversarial dimensions and assign
  `SURVIVED` (`P1` / `P2` / `INCIDENTAL`), `REFUTED`, or `ABSTAIN`.

#### Stage 4b — Dynamic Sandbox Verification (Optional, P1 → P0)
Read `references/dynamic-verifier-protocol.md`. Only run if `GAUSS_SANDBOX_HOST`,
`GAUSS_SANDBOX_PORT`, `GAUSS_SANDBOX_DB`, and `GAUSS_SANDBOX_USER` are explicitly set;
otherwise state `NO_SANDBOX_CONFIGURED` and proceed directly to Stage 5.

---

### Stage 5: Final Report, Coverage Ledger & Knowledge Flywheel

Format the final report strictly using `references/report-template.md`:
1. Seed Summary & Defect Contract (with Calibration status),
2. Verified Findings (`P0` / `P1` / `P2` — `SURVIVED` and **within Defect Contract scope** only),
3. Abstained items & Incidental / Out-of-Scope Observations (if any),
4. Auditable Coverage Ledger (all axes, `SURVIVED` / `REFUTED` / `CLEARED` / `ABSTAIN` with `file:line`),
5. Signal Summary & Suggested New Invariants (run `manage_memory.py add-invariant` /
   `save-contract` only when persisting user-confirmed facts or when not in read-only mode).

---

## Bundled Resources

- `scripts/extract_seed_context.py` — Deterministic Stage 0 extractor v2.1 (Python 3 stdlib).
- `scripts/manage_memory.py` — Knowledge Flywheel CLI (`memory/learned-invariants.json`, `memory/contracts/`).
- `scripts/verify_sql_repro.py` — Optional Stage 4b SQL sandbox reproducer harness.
- `references/kernel-symmetry-map.json` — 14 GaussDB/openGauss architectural symmetry families.
- `references/defect-contract-schema.md` — Stage 1 schema & calibration rules.
- `references/hunter-certificate-protocol.md` — Stage 3 semi-formal proof & ≤15-turn budget.
- `references/skeptic-verification-protocol.md` — Stage 4a 7-dim checklist, ≤18-turn budget & tier rubric.
- `references/dynamic-verifier-protocol.md` — Optional Stage 4b SQL/ASan verification guide.
- `references/clangd-integration.md` — Optional `compile_commands.json` + `clangd-mcp` setup.
- `references/report-template.md` — Stage 5 report & Coverage Ledger template.
- `evals/golden_set.json` & `evals/rsi_suite.json` — Benchmark suites; `evals/rsi_eval.py` — Claude RSI harness.
