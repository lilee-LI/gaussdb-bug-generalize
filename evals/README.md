# Regression Evaluation Guide (`evals/`)

`golden_set.json` contains 5 real, verified openGauss-server bugfix cases spanning
5 distinct kernel defect classes (memory UAF, executor state machine, storage codec
overflow, multi-thread GUC race, DDL expression privilege).

## Metrics to Track Across Skill Iterations

When modifying `SKILL.md`, reference protocols, or switching underlying models:
1. **Sibling Recall**: Fraction of `expected_true_siblings` recovered by the Skill.
2. **Skeptic Precision**: Fraction of `SURVIVED` findings that are genuine (and 100%
   rejection of `known_false_positives_to_reject`).
3. **Turn Efficiency**: Average tool turns per Hunter/Skeptic run (target: ≤ 12 turns
   per Hunter with `clangd-mcp` or batched reads).

## Extending for Internal GaussDB

Add 5–10 internal GaussDB historical bugs where an initial patch missed a sibling path
(e.g., Ustore/DSS/DMS/distributed 2PC) into `golden_set.json` to keep the skill
calibrated to your internal codebase.
