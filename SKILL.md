---
name: gaussdb-bug-generalize
description: >-
  Post-fix AND pre-fix bug generalization ("举一反三" / variant analysis / sibling bug hunting)
  for GaussDB and openGauss C++ database kernel codebases. Trigger whenever the user
  has found or fixed a kernel bug — whether they provide a commit hash, a diff/MR patch, OR
  only an unfixed bug's root cause and source location (`file:line` / function) before writing
  a fix — and wants to systematically hunt for similar/sibling bugs across the codebase without
  relying on high-false-positive AST/static rules. Also trigger on phrases like
  "举一反三", "同类问题排查", "排查同类bug", "variant analysis", "sibling bug",
  "修完这个bug查一下其他地方有没有类似问题", "还没修", "刚定位到根因", "修之前帮我举一反三", or "充分排查".
---

# GaussDB / openGauss Bug Generalization Skill (v4.1)

Systematically hunt for sibling bugs, patch bypasses, fix-induced regressions, and semantic
variants in a C++ database kernel — **both post-fix (from a commit/diff) and pre-fix (from
an unfixed root cause + `file:line`, before writing a patch)** — engineered for **high-recall
deep mining**, **zero false-positive noise**, **multi-file diff awareness**, and **CI/SARIF delivery**.

## Core Design Principles

1. **Semantic Invariant over Patch Syntax**: Kernel bugs violate semantic trust, resource,
   or lifetime invariants (e.g., *"peer-supplied wire lengths must be validated against remaining
   buffer/cap before allocation, copy, or unsigned subtraction"*; *"untrusted user data must
   be escaped for every consuming interpreter"*). NEVER narrow the Defect Contract strictly to
   the literal patched function name (`pq_getmessage`) when parallel parsers or sibling sinks
   violate the same semantic invariant.
2. **Audit Axis 0 First (Dual Mode)**:
   - **Post-fix / MR (`--commit` / `--diff`)**: Audit the patch itself for equivalent bypass
     channels (including multi-phase DDL/command pass ordering) OR **over-restriction regressions**
     that break valid callers, special topologies, or upgrade ACLs.
   - **Pre-fix / Unfixed RCA (`--location`)**: Audit the **Fix Design Surface** before coding —
     enumerate every equivalent read/write channel, pass-ordering constraint, check-vs-exec
     surface, cleanup path, and potential over-restriction hazard so the upcoming fix closes
     all channels in one shot without regressions.
3. **Hard Anti-Stall & Read-Only Rule**: NEVER use `Write`/`Edit` tools, NEVER write files
   or `--out` paths under `/tmp` (Windows-incompatible), and NEVER write/debug ad-hoc
   Python/regex/AST scanner scripts during an audit. For small syntactic/control-flow fixes
   (e.g., missing `return`), scope directly to `same_file_sibling_functions` + immediate
   subsystem directory via batched `Read` + `Grep`.
4. **4-Turn Thin-Orchestrator Cadence (Hard Cap: ≤8 Main Turns)**:
   The Main Orchestrator **coordinates** — it NEVER acts as a solo Hunter/Skeptic: NEVER run
   `ls -R`, NEVER run multi-call `git grep`/`sed`/`Read` loops before dispatching Hunters, and
   NEVER run post-Skeptic `sed`/`grep` re-audits. Delegate all deep kernel reading to the
   foreground Hunters (`≤22` turns each) and consolidated Skeptic (`≤20` turns):
   - **Turn 1**: Run `extract_seed_context.py` once to stdout (no `--out /tmp/...`) alongside
     reading needed protocols in parallel. Skip `ls -R`, separate `manage_memory.py` calls,
     and `dynamic-verifier-protocol.md` unless `GAUSS_SANDBOX_HOST` is set.
   - **Turn 2**: Calibrate the semantic Defect Contract directly from Stage 0's `diff` and
     `pre_fix_calibration_snippets` (at most 1 `git show` only if a critical hunk was truncated)
     and **immediately dispatch 3 foreground Hunters** (`run_in_background: false`, cap **≤22
     turns** each; use **2 Hunters** only for trivial single-file control-flow fixes).
   - **Turn 3**: Immediately dispatch **1 consolidated foreground Skeptic** (`run_in_background:
     false`, cap **≤20 turns**) auditing **only `SUSPECT` certificates** (do not re-read
     `CLEARED` rows).
   - **Turn 4**: Immediately emit Stage 5 Report strictly per `references/report-template.md`.
5. **Strict Contract Scope & Negative-Control Discipline**: Only in-contract findings (or
   Axis 0 bypass/regression) belong in Section 2 (`P0`/`P1`/`P2`). Out-of-scope bugs go in
   Section 3. If 0 suspects survive Skeptic, state `"No unfixed sibling bugs survived Skeptic verification."` cleanly.

---

## End-to-End Workflow (Stages 0 – 5)

### Stage 0: One-Shot Seed Context & Memory (Turn 1)

In **one parallel batch**, read `references/defect-contract-schema.md`,
`references/hunter-certificate-protocol.md`, `references/skeptic-verification-protocol.md`, and
`references/report-template.md`, and run (stdout directly — NEVER `--out /tmp/...`):

```bash
# 1. Post-fix commit:
python "<skill-dir>/scripts/extract_seed_context.py" --repo "<repo-path>" --commit "<commit-sha>"

# 2. Pre-commit / MR unified diff:
python "<skill-dir>/scripts/extract_seed_context.py" --repo "<repo-path>" --diff "<patch-file>"

# 3. Pre-fix / unfixed RCA-only (no patch written yet — pass one or more --location flags):
python "<skill-dir>/scripts/extract_seed_context.py" --repo "<repo-path>" \
  --location "<rel-path>:<start>-<end>" [--func "<func-name>"] [--symbol "<sym>"] [--rca "<root-cause>"]
```

`extract_seed_context.py` (v4.1) produces an isomorphic JSON payload across all 3 modes (`mode`:
`commit` / `diff` / `pre_fix_rca`), providing balanced multi-file diff excerpts (`--max-diff-lines 360`),
`file_diff_stats`, macro/comment filtering, round-robin `pre_fix_calibration_snippets` (from `commit^`,
diff context, or current workspace files in `pre_fix_rca` mode), non-static `caller_cooccurrence`,
`matched_symmetry_families`, 1-hop `related_symmetry_families`, and `matched_invariants`.

---

### Stage 1: Defect Contract & Calibration

Construct a structured **Defect Contract** (`invariant`, `trigger_conditions` `C1..Cn`,
`exclusions` `E1..En` incorporating `matched_invariants`, and `patch_bypass_hypotheses`)
and verify `calibration_check` directly against `pre_fix_calibration_snippets`.

---

### Stage 2: Multi-Axis Expansion Plan (Axes 0 + A–D)

- **Axis 0 — Patch Completeness / Bypass / Regression (Post-Fix) OR Fix-Design Surface Audit (Pre-Fix) (Mandatory)**:
  1. Equivalent write/read channels that would bypass the fix (`assign_hook`, reloptions, setters),
  2. Equivalent AST/enum/type siblings & **multi-phase pass ordering** (e.g., `ATPrepCmd` Phase 1 vs `ATExecCmd` Phase 2),
  3. Surface mismatch between check-time and execution-time representations (raw vs inlined, OID vs Name),
  4. Error/early-return/upgrade-vs-initdb paths (`PG_CATCH`, `Reset`, `upgrade_sql` vs `system_views.sql`),
  5. **Over-restriction / regression hazard**: Will capping, tightening, or revoking reject valid callers, variable-size payloads, or special topologies?
- **Axis A — Same-Object / Same-Subsystem Lifecycle**: Remaining branches touching the same struct, enum, lock, or table.
- **Axis B — Kernel Symmetry & Co-Occurrence**: `matched_symmetry_families`, `same_file_sibling_functions`, `historical_cochange_files`, `caller_cooccurrence`.
- **Axis C — Symbol / API / Type Anchors**: Targeted `clangd` `find_references` (if available) or `Grep` on domain symbols.
- **Axis D — Cross-Module Semantic Siblings**: Parallel modules implementing the same semantic pattern.

---

### Stage 3: Consolidated Foreground Hunters (≤22 Turns Each)

Always launch Hunters in **foreground** (`run_in_background: false`) in **Turn 2**:
- **3-Hunter default** (multi-file, protocol, concurrency, DDL, or security commits): Hunter 1 = `Axis 0 + A`; Hunter 2 = `Axis B + C`; Hunter 3 = `Axis D` (including `related_symmetry_families` and cross-module semantic siblings).
- **2-Hunter fast path** (trivial single-file control-flow fixes): Hunter 1 = `Axis 0 + A`; Hunter 2 = `Axis B + C + D`.

Verify paths with `Glob`/`Grep` before `Read(offset, limit)` to avoid file-not-found waste. Every
`SUSPECT` must include a Semi-Formal Logical Certificate; every checked target goes in the
Hunter's Coverage Table.

---

### Stage 4: Consolidated Foreground Skeptic + Optional Dynamic Proof

- **Stage 4a (Mandatory)**: Spawn **1 foreground Skeptic** (`run_in_background: false`, ≤20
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
- Persist user-confirmed invariants via `scripts/manage_memory.py` (and audit invariant
  freshness with `manage_memory.py verify-invariants --repo "<repo-path>" --strict`) only
  when not in read-only mode.

---

## Bundled Resources

- `scripts/extract_seed_context.py` — One-shot Stage 0 extractor v4.1 (`--commit`, `--diff`, and Pre-Fix `--location` modes; Python 3 stdlib).
- `scripts/manage_memory.py` — Knowledge Flywheel & invariant drift verifier CLI (`verify-invariants`).
- `scripts/verify_sql_repro.py` — Optional Stage 4b SQL/ASan sandbox reproducer.
- `scripts/report_to_sarif.py` — Commercial SARIF 2.1.0 & JSON CI exporter.
- `references/` — Symmetry map (17 families + 1-hop edges), contract, Hunter/Skeptic protocols, report template.
- `evals/` & `tests/` — 10-case RSI suite (`rsi_eval.py`), 5-case golden set, stdlib `unittest` suite.
