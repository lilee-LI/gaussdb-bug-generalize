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

# GaussDB / openGauss Bug Generalization Skill (v3.0)

Systematically hunt for sibling bugs, patch bypasses, fix-induced regressions, and semantic
variants in a C++ database kernel after a bug has been fixed and its root cause is
understood — engineered for **high auditable recall**, **zero false-positive noise**,
**anti-stall efficiency**, and **CI/SARIF delivery**.

## Core Design Principles

1. **Invariant over Syntax**: Kernel bugs violate semantic invariants (lock/pass ordering,
   lifetime/registry consistency, enum/ACL completeness, thread-vs-session isolation, bounds
   vs payload framing). Abstract the *violated invariant* and *explicit exclusions* first.
2. **Audit the Patch Itself First (Axis 0)**: Kernel fixes often leave an equivalent bypass
   channel open (including multi-phase DDL/command pass ordering) OR introduce an
   **over-restriction regression** that breaks valid callers, special topologies, or upgrade ACLs.
3. **Hard Anti-Stall & Read-Only Rule**: NEVER use `Write`/`Edit` tools or write/debug
   ad-hoc Python/regex/AST scanner scripts in temp directories during an audit. For small
   syntactic/control-flow fixes (e.g., missing `return`), scope directly to
   `same_file_sibling_functions` + immediate subsystem directory via batched `Read` + `Grep`.
4. **4-Turn Orchestrator Cadence (Target: ≤10 Main Turns)**:
   - **Turn 1**: Run `extract_seed_context.py` once (returns diff, `pre_fix_calibration_snippets`,
     `matched_symmetry_families`, `matched_invariants`, and siblings in one call) while reading
     needed protocols in parallel. Skip `ls -R`, skip separate `manage_memory.py` unless
     querying extra subsystems, and skip `dynamic-verifier-protocol.md` unless `GAUSS_SANDBOX_HOST` is set.
   - **Turn 2**: Calibrate Defect Contract from `pre_fix_calibration_snippets` and dispatch
     **2–3 foreground Hunters** (`run_in_background: false`; use **2** Hunters for narrow/single-subsystem
     fixes and **3** for cross-module fixes; hard cap **≤14 turns** each).
   - **Turn 3**: Dispatch **1 consolidated foreground Skeptic** (`run_in_background: false`, hard
     cap **≤14 turns**) auditing **only `SUSPECT` certificates** (do not re-read `CLEARED` rows).
   - **Turn 4**: Emit Stage 5 Report strictly per `references/report-template.md`.
5. **Strict Contract Scope & Negative-Control Discipline**: Only in-contract findings (or
   Axis 0 bypass/regression) belong in Section 2 (`P0`/`P1`/`P2`). Out-of-scope bugs go in
   Section 3. If 0 suspects survive Skeptic, state `"No unfixed sibling bugs survived Skeptic verification."` cleanly.

---

## End-to-End Workflow (Stages 0 – 5)

### Stage 0: One-Shot Seed Context & Memory (Turn 1)

In **one parallel batch**, read `references/defect-contract-schema.md`,
`references/hunter-certificate-protocol.md`, `references/skeptic-verification-protocol.md`, and
`references/report-template.md`, and run:

```bash
python "<skill-dir>/scripts/extract_seed_context.py" --repo "<repo-path>" --commit "<commit-sha>"
```

For pre-commit / MR patches without a commit SHA, pass `--diff "<patch-file>"` instead.
`extract_seed_context.py` (v3.0) already filters macro noise (`ENABLE_*`, `ERRCODE_*`),
provides `fallback_body_identifiers` for 1-line diffs, embeds `matched_invariants` from
`memory/learned-invariants.json`, and embeds `pre_fix_calibration_snippets`.

---

### Stage 1: Defect Contract & Calibration

Construct a structured **Defect Contract** (`invariant`, `trigger_conditions` `C1..Cn`,
`exclusions` `E1..En` incorporating `matched_invariants`, and `patch_bypass_hypotheses`)
and verify `calibration_check` directly against `pre_fix_calibration_snippets`.

---

### Stage 2: Multi-Axis Expansion Plan (Axes 0 + A–D)

- **Axis 0 — Patch Completeness, Bypass & Regression Audit (Mandatory)**:
  1. Equivalent write/read channels bypassing the guard (`assign_hook`, reloptions, setters),
  2. Equivalent AST/enum/type siblings & **multi-phase pass ordering** (e.g., `ATPrepCmd` Phase 1 vs `ATExecCmd` Phase 2),
  3. Surface mismatch between check-time and execution-time representations (raw vs inlined, OID vs Name),
  4. Error/early-return/upgrade-vs-initdb paths (`PG_CATCH`, `Reset`, `upgrade_sql` vs `system_views.sql`),
  5. **Fix-induced over-restriction / regression** on valid callers, variable-size payloads, or topologies.
- **Axis A — Same-Object / Same-Subsystem Lifecycle**: Remaining branches touching the same struct, enum, lock, or table.
- **Axis B — Kernel Symmetry & Co-Occurrence**: `matched_symmetry_families`, `same_file_sibling_functions`, `historical_cochange_files`, `caller_cooccurrence`.
- **Axis C — Symbol / API / Type Anchors**: Targeted `clangd` `find_references` (if available) or `Grep` on domain symbols.
- **Axis D — Cross-Module Semantic Siblings**: Parallel modules implementing the same semantic pattern.

---

### Stage 3: Consolidated Foreground Hunters (≤14 Turns Each)

Always launch Hunters in **foreground** (`run_in_background: false`) in **Turn 2**:
- **2-Hunter default** (narrow/single-subsystem seeds): Hunter 1 = `Axis 0 + A`; Hunter 2 = `Axis B + C + D`.
- **3-Hunter split** (broad/cross-module seeds): Hunter 1 = `Axis 0 + A`; Hunter 2 = `Axis B + C`; Hunter 3 = `Axis D`.

Verify paths with `Glob`/`Grep` before `Read(offset, limit)` to avoid file-not-found waste. Every
`SUSPECT` must include a Semi-Formal Logical Certificate; every checked target goes in the
Hunter's Coverage Table.

---

### Stage 4: Consolidated Foreground Skeptic + Optional Dynamic Proof

- **Stage 4a (Mandatory)**: Spawn **1 foreground Skeptic** (`run_in_background: false`, ≤14
  turns) with all `SUSPECT` certificates + `matched_invariants`. Skeptic attacks all 7
  dimensions and assigns `SURVIVED` (`P1`/`P2`/`INCIDENTAL`), `REFUTED`, or `ABSTAIN`.
- **Stage 4b (Optional, P1 → P0)**: Run `scripts/verify_sql_repro.py` only when
  `GAUSS_SANDBOX_HOST`, `GAUSS_SANDBOX_PORT`, `GAUSS_SANDBOX_DB`, and `GAUSS_SANDBOX_USER` are
  configured; otherwise report `NO_SANDBOX_CONFIGURED`.

---

### Stage 5: Report, CI/SARIF Export & Knowledge Flywheel

Emit the final report strictly per `references/report-template.md`.
- For CI/MR pipelines, convert saved reports to **SARIF 2.1.0** or JSON via:
  `python "<skill-dir>/scripts/report_to_sarif.py" --input report.md --format sarif --out findings.sarif`
- Persist user-confirmed invariants via `scripts/manage_memory.py` only when not in read-only mode.

---

## Bundled Resources

- `scripts/extract_seed_context.py` — One-shot Stage 0 extractor v3.0 (Python 3 stdlib).
- `scripts/manage_memory.py` — Knowledge Flywheel CLI (`memory/learned-invariants.json`, `memory/contracts/`).
- `scripts/verify_sql_repro.py` — Optional Stage 4b SQL/ASan sandbox reproducer.
- `scripts/report_to_sarif.py` — Commercial SARIF 2.1.0 & JSON CI exporter.
- `references/` — Symmetry map (16 families), contract, Hunter/Skeptic protocols, report template.
- `evals/` & `tests/` — 7-case RSI suite (`rsi_eval.py`), 5-case golden set, stdlib `unittest` suite.
