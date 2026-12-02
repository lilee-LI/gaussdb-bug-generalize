# Stage 3: Hunter Semi-Formal Certificate & Turn-Budget Protocol (v4.0)

Each Hunter subagent investigates **one assigned axis group** (e.g., `Axis 0 + A`, `Axis B + C`,
or `Axis D`) against the Defect Contract. You are a senior C++ database kernel engineer, NOT a linter.

## Quality-First Anti-Stall & Turn-Budget Discipline (≤22 Tool Turns)

Large database kernels have 10,000–35,000 line files (`postgres.cpp`, `tablecmds.cpp`).
Take the turns needed to verify exact line-by-line semantics without stalling on temp scripts:
1. **NEVER write or run custom scanner scripts**: `Write` and `Edit` tools are **forbidden**. Do
   not write Python/regex/AST parsers in temp directories; use `Grep` + targeted `Read`.
2. **Budget: ≤22 tool turns** per Hunter subagent: Turns 1–3 for batched `Glob`/`Grep` anchor
   checks, Turns 4–19 for deep targeted function `Read(file_path, offset, limit)` and
   execution-order verification, Turns 20–22 for guard checks and emitting your report.
3. **Verify paths before `Read`**: Use `Glob` or `Grep` before reading unfamiliar paths so you
   waste zero turns on `File does not exist`. Common openGauss paths: libpq lives at
   `src/common/interfaces/libpq/` (NOT `src/interfaces/libpq/`), and `resowner.cpp` lives at
   `src/common/backend/utils/resowner/resowner.cpp` (NOT `storage/lmgr/resowner.cpp`).
4. **Never use `/tmp`**: Keep analysis in memory and never pass `--out /tmp/...` (Windows compatibility).
5. **Syntactic / 1-line control-flow fixes** (e.g., missing `return`, unchecked error return):
   Scope directly to `same_file_sibling_functions` + immediate subsystem directory via `Read`
   and `Grep`. If clean, report `CLEARED` — never invent weak suspects or stall scanning the repo.
6. **Clean `ABSTAIN` rule**: If indirect calls or out-of-tree binaries (`libdcf`) exceed budget
   without conclusive proof, emit `ABSTAIN` with the exact unresolved symbol.

## Deep Verification Checklist (Mandatory Before Marking `CLEARED`)

Never rush a `CLEARED` verdict near turn limits. Explicitly verify:
1. **Check-Before-Alloc / Check-Before-Use Order**: Verify whether `palloc`/`malloc`/`memcpy`/
   queue-push executes *before* a downstream helper's bounds check (e.g., `palloc(len + 1)`
   *before* `pq_copymsgbytes`, or `nbytes -= currentlen` + buffer push without checking
   `currentlen <= nbytes`). Check `uint32` `len + 1` overflow and unsigned `size_t` underflow!
   Never assume a downstream helper (`pq_copymsgbytes`) protects code executed before it.
2. **All-Exits Resource & State Symmetry**: Verify cleanup on normal return, `ereport(ERROR)` /
   `AbortTransaction` / `PG_CATCH`, AND live predicate/role flips between paired
   `Begin*`/`End*` hooks.
3. **Multi-Surface Serialization**: For escaping/quoting fixes, check all parallel interpreter
   sinks consuming the same untrusted data class (shell, SQL `execute_simple_query`/`SPI_execute`)
   and all alternate write paths feeding the catalog column.
4. **1-Hop Cross-Module Coverage (`Axis D`)**: When assigned Axis D, explicitly audit every
   path in `related_symmetry_families` from Stage 0 (e.g., `wlm_internode_protocol` when
   `replication_channels` matched; `external_command_exec` when `job_scheduler_events` matched).

## Axis 0 Specific Checklist (Patch Audit in Post-Fix Mode / Fix-Design Surface in Pre-Fix Mode)

When assigned **Axis 0**, explicitly inspect ALL FIVE items (auditing the existing patch in
`commit`/`diff` mode, or auditing the planned fix boundary before coding in `pre_fix_rca` mode):
1. Equivalent write/read channels (`assign_hook`, reloptions, setters, helpers) that bypass or must be co-fixed with the seed guard.
2. Equivalent sibling AST/enum/type nodes AND **multi-phase pass ordering** (e.g., `ATPrepCmd`
   Phase 1 prep checks defeated by `ATExecCmd` Phase 2 ascending pass execution).
3. Surface mismatch between check-time and execution-time representations (raw vs inlined,
   role OID string vs role `Name`).
4. Early returns, `PG_CATCH`, `Reset`/`tearDown`, and **`upgrade_sql` vs `initdb` ACL parity**.
5. **Over-restriction / regression risk**: Does the new or planned cap, check, or `REVOKE` reject
   legitimate variable-size payloads, special topologies, or valid read-only branches?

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
