# Stage 5: Final Report & Coverage Ledger Template (v2.0)

Always structure the final output as follows:

```markdown
# Bug Generalization Report — `<seed_commit>` (`<short title>`)

## 1. Seed & Defect Contract
- **Seed**: `<commit>` (`<file:line>`) — <1-sentence root cause>
- **Violated Invariant**: <from Defect Contract>
- **Key Exclusions**: <bullets, noting any loaded from `memory/learned-invariants.json`>
- **Pre-Fix Calibration**: Passed (`<seed file:line>`)

## 2. Verified & High-Confidence Findings

> Only findings that survived adversarial Skeptic verification appear here.
> Severity tiers:
> - **`P0 Verified`**: Dynamically reproduced in sandbox (0% FP)
> - **`P1 High-Confidence`**: Statically survived Skeptic, Release impact
> - **`P2 Secondary / Debug`**: Debug-Assert-only or narrow/conditional scope
> If 0 findings survived, state clearly: **"No unfixed sibling bugs survived Skeptic verification."**

### [P0 / P1 / P2] Finding #<N>: <title>
- **Axis**: `<Axis 0 (Patch Bypass) | Axis A | Axis B | Axis C | Axis D>`
- **Location**: `<file:line>` (`<function>`)
- **Scope / Guards**: `<e.g., Centralized & Distributed / #ifdef ENABLE_MULTIPLE_NODES only / Debug-only>`
- **Verified Trigger Chain**:
  1. `<file:line>` — ...
  2. `<file:line>` — ...
- **Skeptic Adversarial Notes**: <defenses checked & why they do not prevent the bug>
- **Dynamic Proof (if Stage 4b ran)**: `<SQL repro & observed crash/error, or "Static only">`
- **Recommended Fix**: <minimal, idiomatic kernel fix>

## 3. Abstained / Needs Confirmation (Optional)
- Include only if genuinely non-trivial ambiguity remains; omit if empty.

## 4. Auditable Coverage Ledger

| Axis | Target (`file:function`) | Verdict (`SURVIVED` / `REFUTED` / `CLEARED` / `ABSTAIN`) | Evidence (`file:line` & concise rationale) |
| :--- | :--- | :--- | :--- |

## 5. Signal Summary & Knowledge Flywheel
- Planned Targets: `<X>` | Hunter Suspects: `<Y>` | Skeptic Refuted (FPs filtered): `<Z>` | Final Findings: `P0=<a/> P1=<b> P2=<c>`
- **Suggested New Invariants to Save** (if Skeptic uncovered reusable kernel facts): <list or "None">
```
