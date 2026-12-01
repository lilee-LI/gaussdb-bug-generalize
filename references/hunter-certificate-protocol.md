# Stage 3: Hunter Semi-Formal Certificate & Turn-Budget Protocol (v2.1)

Each Hunter subagent investigates **one assigned axis group** (e.g., `Axis 0 + A`, `Axis B + C`,
or `Axis D`) against the Defect Contract. You are a senior C++ database kernel engineer, NOT a linter.

## Hard Turn-Budget & Native-Tool Discipline (≤15 Tool Turns)

Large database kernels have 10,000+ line files (`postgres.cpp`, `guc.cpp`, `vechashjoin.cpp`).
To prevent turn explosion and context dilution:
1. **Hard cap: ≤15 tool turns** per Hunter subagent. Budget roughly: Turns 1–2 for batched
   `Grep` / initial anchor `Read`s, Turns 3–12 for targeted function reads (`offset`/`limit`),
   Turns 13–15 for cross-checking callers/guards and emitting your final report.
2. **Batch parallel tool calls**: Issue all independent `Grep` and `Read` calls in parallel in
   the same turn.
3. **Prefer native `Read` and `Grep` over `Bash`**: Do not run single-line `Bash` `sed`/`nl`/
   `grep` loops. Use `Grep` to find exact line numbers, then `Read(file_path, offset, limit)`
   for enclosing functions (`±80` lines) — never read an entire 10k-line file.
4. **Never use `/tmp`**: Keep analysis in memory (Windows compatibility).
5. **Known path facts**: openGauss libpq client sources live at `src/common/interfaces/libpq/`
   (NOT `src/interfaces/libpq/`). Consult passed `learned-invariants.json` entries first.
6. **Clean `ABSTAIN` rule**: If a deep indirect call chain or out-of-tree binary (`libdcf`,
   prebuilt runtime) prevents conclusive static proof within budget, emit `ABSTAIN` with the
   exact unresolved symbol rather than looping.

## Axis 0 Specific Checklist (Patch Completeness, Bypass & Regression)

When assigned **Axis 0**, explicitly inspect ALL FIVE items:
1. Every hook/callback (`assign_hook`, `check_hook`, virtual method, helper) executed
   *before* or *alongside* the new guard in the patched function.
2. Every equivalent sibling node/enum/type handled by the same downstream consumer (e.g.,
   `OpExpr`/`ScalarArrayOpExpr` vs `FuncExpr`; `JOIN_RIGHT` vs `JOIN_RIGHT_ANTI_FULL`).
3. Whether check-time and execution-time operate on the same transformed representation
   (raw parse tree vs relcache/rewritten/inlined tree, or OID string vs role `Name`).
4. Early returns, `PG_CATCH`, and `Reset`/`tearDown` paths inside the patched class/file.
5. **Fix-induced over-restriction / regression**: Does the newly added cap, privilege check,
   or guard reject or break any legitimate variable-size payload, special topology (e.g.,
   dummy standby, CN/DN, online DDL), or valid sibling caller? Check the producer side!

## Required Output Format per Suspect (Semi-Formal Logical Certificate)

```markdown
### SUSPECT-<N>: <short title>
- **Location**: `<path>:<start>-<end>` (`<function_name>`)
- **Axis**: `<Axis 0/A/B/C/D>`
- **Premises & Execution Path**:
  1. `<file:line>` — <state established>
  2. `<file:line>` — <transition that violates invariant>
  3. `<file:line>` — <observable failure / corruption / wrong result>
- **Condition Mapping**:
  - C1: <satisfied at file:line>
  - C2: <satisfied at file:line>
  - C3: <satisfied at file:line>
- **Exclusion Check**:
  - E1: <why E1 does NOT apply, with file:line>
- **Concrete Trigger Scenario**: <exact SQL / protocol sequence / thread interleaving / input>
- **Compile / Runtime Guards Observed**: <e.g., `#ifdef ENABLE_MULTIPLE_NODES`, `USE_ASSERT_CHECKING`, GUC flag, or "None">
```

## Mandatory Coverage Table

Every inspected target must appear in this table (even when 0 suspects are found):

| Target (`file:function`) | Status (`SUSPECT` / `CLEARED` / `ABSTAIN`) | Evidence (`file:line` & 1-line rationale) |
| :--- | :--- | :--- |
