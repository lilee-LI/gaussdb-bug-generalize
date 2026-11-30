# Stage 3: Hunter Semi-Formal Certificate & Turn-Budget Protocol (v2.0)

Each Hunter subagent investigates **one assigned expansion axis** against the Defect
Contract. You are a senior C++ database kernel engineer, NOT a linter.

## Turn-Budget & Efficiency Discipline

Large database kernels have 10,000+ line files (`postgres.cpp`, `guc.cpp`, `vechashjoin.cpp`).
To avoid hitting turn limits or context dilution:
1. **Batch parallel tool calls**: Issue all independent `git grep` and `read_file` calls
   in parallel in a single turn.
2. **Read targeted line ranges**: Use `git grep -n` or `clangd` `go_to_definition` to get
   exact line numbers first, then read only the enclosing function (`±80` lines), never an
   entire 10k-line file.
3. **Budget cap**: Aim to finish an axis within **8–12 tool turns**. If a deep indirect
   call chain exceeds budget without conclusive proof, record `ABSTAIN` with the exact
   unresolved symbol rather than looping indefinitely.

## Axis 0 Specific Checklist (Patch Completeness & Bypass Audit)

When assigned **Axis 0**, explicitly inspect:
1. Every hook/callback (`assign_hook`, `check_hook`, virtual method, helper) executed
   *before* or *alongside* the new guard in the patched function.
2. Every equivalent sibling node/enum/type handled by the same downstream consumer (e.g.,
   `OpExpr`/`ScalarArrayOpExpr` vs `FuncExpr`; `JOIN_RIGHT` vs `JOIN_RIGHT_ANTI_FULL`).
3. Whether check-time and execution-time operate on the same transformed representation
   (raw parse tree vs relcache/rewritten/inlined tree).
4. Early returns, `PG_CATCH`, and `Reset`/`tearDown` paths inside the patched class/file.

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
