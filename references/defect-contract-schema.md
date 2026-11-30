# Stage 1: Defect Contract Schema & Calibration (v2.0)

Before scanning any other file, distill the seed bugfix into a **Defect Contract** and
load matching team invariants from `memory/learned-invariants.json`.

## Template

```yaml
defect_contract:
  seed_commit: "<sha or issue id>"
  seed_location: "<file:line-range>"
  bug_class: "<lifetime-registry | enum-state-handling | concurrency-thread-init | integer-overflow-bounds | error-path-cleanup | privilege-ownership | protocol-boundary | other>"

  invariant: >
    One or two precise sentences stating the kernel invariant that was violated.

  trigger_conditions:
    - "C1: <concrete state or precondition>"
    - "C2: <concrete action or transition>"
    - "C3: <concrete failure / consequence>"

  exclusions:
    - "E1: <situation that looks superficially similar but is SAFE by design>"
    - "E2: <loaded from memory/learned-invariants.json if applicable>"

  patch_bypass_hypotheses: # Feeds Axis 0 directly!
    - "B1: <e.g., Does an assign_hook / check_hook / helper write the same state before the new guard?>"
    - "B2: <e.g., Does another AST node / enum value / caller surface enter the same consumer?>"

  calibration_check:
    pre_fix_location: "<seed file:line>"
    matches_all_conditions: true
    excluded_by_any_exclusion: false
    notes: "Confirm how C1..Cn map to exact pre-fix lines."
```

## Why `exclusions` + `patch_bypass_hypotheses` Matter

- **`exclusions`** stop LLM overcorrection early (eliminating safe idioms like
  single-threaded `!IsUnderPostmaster` init, same-`MemoryContext` teardown, or bounded
  buffer geometry).
- **`patch_bypass_hypotheses`** force the agent to check whether the seed fix itself left
  a second channel open — historically one of the highest-ROI sources of real sibling bugs
  in C++ database kernels.
