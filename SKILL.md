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

# GaussDB / openGauss Bug Generalization Skill (v2.0)

Systematically hunt for sibling bugs, patch bypasses, and semantic variants in a C++
database kernel after a bug has been fixed and its root cause is understood — aiming for
**high auditable recall**, **low false-positive noise**, and **cross-session learning**
without writing brittle AST pattern rules.

## Core Design Principles (Why This Workflow Works)

1. **Invariant over Syntax**: Database kernel bugs violate semantic invariants (lock
   ordering, hash-table/lifetime consistency, enum completeness across execution engines,
   thread-vs-session state isolation), not simple syntax templates. Always abstract the
   *violated invariant* and *explicit exclusions* before searching.
2. **Audit the Patch Itself First (Axis 0)**: Real kernel fixes frequently plug one write
   or lookup path while leaving an equivalent bypass channel open (e.g., `assign_hook`
   running before a variable guard, `OpExpr` bypassing a `FuncExpr` walker, raw parse tree
   vs relcache-inlined tree). Always check patch completeness before fanning out.
3. **Scoped Multi-Axis Recall + Coverage Ledger**: Scanning 4,500+ C++ files blindly
   dilutes context and causes turn exhaustion. Decompose recall into explicit orthogonal
   axes (Patch Bypass, Same-Object Lifecycle, Symmetry & Co-Occurrence Siblings, Symbol
   Anchors, Cross-Module Semantics) and log every checked target in an auditable
   **Coverage Ledger**.
4. **Decouple Hunting from Judging (+ Optional Dynamic Proof)**: An agent told to "find
   bugs" has an overcorrection bias. Every Hunter suspect must survive an independent
   **Skeptic** subagent loaded with team `learned-invariants.json` whose sole job is to
   disprove it. When a Debug/ASan test instance is available, dynamically run minimal SQL
   reproducers to upgrade `P1` suspects to **0-FP `P0 Verified`**.
5. **Navigation Tools & Turn Discipline**: Prefer `clangd-mcp` (see
   `references/clangd-integration.md`) when available; otherwise combine
   `extract_seed_context.py` + batched `git grep` + targeted `read_file` by line range.

---

## End-to-End Workflow (Stages 0 – 5)

### Stage 0: Extract Seed Context & Load Team Memory (Deterministic)

Run the bundled scripts first so the agent starts with ground-truth facts instead of blind
grepping:

```bash
python "<skill-dir>/scripts/extract_seed_context.py" --repo "<repo-path>" --commit "<commit-sha>"
python "<skill-dir>/scripts/manage_memory.py" query-invariants --subsystems "<matched-subsystems>"
```

`extract_seed_context.py` outputs:
- Commit metadata, unified diff, changed function line spans, and identifier anchors,
- Matched architectural families from `references/kernel-symmetry-map.json`,
- **Real historical git co-change files** (files repeatedly modified in the same commits),
- **Caller co-occurrence siblings** (sibling symbols/functions appearing near the seed
  symbols in callers, even if absent from the static symmetry map).

If the user supplies a patch file instead of a commit SHA, pass `--diff "<patch-file>"`.

---

### Stage 1: Extract Defect Contract & Calibrate

Read `references/defect-contract-schema.md` and construct a structured **Defect Contract**:

- `invariant`: The exact kernel contract that was violated.
- `trigger_conditions` (`C1..Cn`): Concrete state transitions / preconditions required.
- `exclusions` (`E1..En`): Explicit safe idioms that must NOT be flagged (incorporate
  relevant entries from `memory/learned-invariants.json`).
- `calibration_check`: Verify against the **pre-fix** code of the seed bug that every
  `C1..Cn` maps to exact lines and no `E1..En` triggers. Refine if calibration fails.

---

### Stage 2: Build Multi-Axis Expansion Plan (Axes 0 + A–D)

Plan **2 to 5 orthogonal expansion axes** (skip axes that genuinely do not apply):

- **Axis 0 — Patch Completeness & Bypass Audit (Mandatory)**:
  Audit the seed fix itself for:
  1. Equivalent write/read channels bypassing the new guard (e.g., `assign_hook` / `check_hook`
     / helper wrappers),
  2. Equivalent AST/enum/type siblings missed in the fix (e.g., `OpExpr` vs `FuncExpr`,
     `JOIN_RIGHT` vs `JOIN_RIGHT_ANTI_FULL`),
  3. Surface mismatch between check-time and execution-time representations (e.g., raw tree
     vs relcache/inlined/rewritten tree),
  4. Error/early-return paths (`PG_CATCH`, `ereport`, `Reset`, `tearDown`) inside the same
     function or class.
- **Axis A — Same-Object / Same-Subsystem Full Lifecycle**: Every remaining branch,
  cleanup, rescan, abort, redo/undo, and session-switch touching the same struct, enum,
  hash table, lock, or buffer.
- **Axis B — Kernel Symmetry & Co-Occurrence Siblings**: Parallel modules from
  `references/kernel-symmetry-map.json` PLUS `historical_cochange_files` and
  `caller_cooccurrence` returned by Stage 0.
- **Axis C — Symbol / API / Type Anchors**: Targeted `clangd` `find_references` (or
  `git grep`) on the specific enum value, API primitive, macro, or typedef.
- **Axis D — Cross-Module Semantic Siblings**: Modules outside the seed directory
  implementing the same semantic pattern under different names.

Initialize the **Coverage Ledger** with all planned targets.

---

### Stage 3: Parallel Hunter Investigation (Semi-Formal Certificates + Budget Guard)

Read `references/hunter-certificate-protocol.md`.

For multi-axis scans, launch parallel read-only **Hunter subagents** (one per axis or
axis group). Enforce **turn discipline**: batch `Read`/`Grep` calls in parallel per turn,
read exact function line spans rather than whole 10k-line files, and emit `ABSTAIN` when
macros/callbacks prevent full verification.

Every `SUSPECT` **must** carry a **Semi-Formal Logical Certificate**:
- Exact `file:line` execution chain,
- Explicit `C1..Cn` satisfaction and `E1..En` rebuttal,
- Concrete trigger scenario (SQL / protocol sequence / thread interleaving / input),
- Observed `#ifdef` compile guards and runtime gates.

---

### Stage 4: Adversarial Skeptic Verification + Optional Dynamic Proof

#### Stage 4a — Independent Skeptic Subagent (Mandatory)
Read `references/skeptic-verification-protocol.md`.

**Never report raw Hunter suspects directly.** Spawn an independent **Skeptic subagent**
with fresh context, giving it:
- The Hunter's `SUSPECT` certificates,
- Relevant entries from `memory/learned-invariants.json`,
- Sole objective: **disprove each suspect** along all 7 adversarial dimensions (line
  accuracy, caller reachability, locking/single-thread phase, `MemoryContext` ownership,
  type width/bounds, `#ifdef`/deployment scope, intentional design tradeoff).

Verdicts: `SURVIVED` (`P1` / `P2`), `REFUTED` (suppressed into Coverage Ledger), or
`ABSTAIN`.

#### Stage 4b — Dynamic Sandbox Verification (Optional, P1 → P0)
Read `references/dynamic-verifier-protocol.md`.

If a Debug/ASan/TSan openGauss/GaussDB test instance is configured (via env vars or user
flag) and a `SURVIVED` finding is triggerable via SQL, generate a minimal `.sql` repro
and execute `scripts/verify_sql_repro.py`:
- Crash / `Assert` / Sanitizer / confirmed wrong result → upgrade to **`P0 Verified`**
  (0% false-positive rate).
- Not reproduced → attach execution output and keep `P1` or downgrade to `ABSTAIN`.

---

### Stage 5: Final Report, Coverage Ledger & Knowledge Flywheel

Format the final report strictly using `references/report-template.md`:
1. Seed Summary & Defect Contract (with Calibration status),
2. Verified & High-Confidence Findings (`P0` / `P1` / `P2` — `SURVIVED` only),
3. Abstained items (if any),
4. Auditable Coverage Ledger (all axes, including `CLEARED` and `REFUTED` with `file:line`),
5. **Knowledge Flywheel Capture**: When the user confirms findings or marks a false
   positive with a kernel invariant, persist it via:
   ```bash
   python "<skill-dir>/scripts/manage_memory.py" add-invariant ...
   python "<skill-dir>/scripts/manage_memory.py" save-contract ...
   ```

---

## Bundled Resources

- `scripts/extract_seed_context.py` — Deterministic diff, function-span, git co-change,
  caller co-occurrence, and symmetry extractor (stdlib Python 3).
- `scripts/manage_memory.py` — Knowledge Flywheel CLI for `memory/learned-invariants.json`
  and `memory/contracts/`.
- `scripts/verify_sql_repro.py` — Optional Stage 4b SQL sandbox reproducer harness.
- `references/kernel-symmetry-map.json` — 12 GaussDB/openGauss architectural families.
- `references/defect-contract-schema.md` — Stage 1 schema & calibration rules.
- `references/hunter-certificate-protocol.md` — Stage 3 semi-formal proof & turn budget.
- `references/skeptic-verification-protocol.md` — Stage 4a adversarial 7-dim checklist.
- `references/dynamic-verifier-protocol.md` — Stage 4b dynamic SQL/ASan verification guide.
- `references/clangd-integration.md` — Plugging in `compile_commands.json` + `clangd-mcp`.
- `references/report-template.md` — Stage 5 report & Coverage Ledger template.
- `evals/golden_set.json` — 5 verified openGauss benchmark cases for regression evaluation.
