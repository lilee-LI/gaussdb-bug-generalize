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

## Automated Claude Code RSI Harness (`rsi_eval.py`)

`rsi_suite.json` holds 3 unseen `openGauss-server` commits (2 `dev` + 1 blind `holdout`)
for Champion/Challenger evolution via `rsi_eval.py`:

```bash
python evals/rsi_eval.py snapshot --skill-dir . --name v2.1 --out-dir .rsi-workspace
python evals/rsi_eval.py run --run-id v2.1 --suite evals/rsi_suite.json --repo /path/to/openGauss-server --skill-dir .
python evals/rsi_eval.py compare --champion .rsi-workspace/runs/v2.0-champion --challenger .rsi-workspace/runs/v2.1-challenger
```

### Verified v2.0 → v2.1 Evolution Results (`openGauss-server`)
- **Total verified in-contract TPs**: `6` → **`9`** (+50%; 0 FPs across both versions)
- **Protocol compliance**: `2/3` → **`3/3`** (eliminated v2.0's background-subagent premature exit on blind holdout `e48a0516c3`, which recovered 3 real findings including `OpFusion::checkLogStatement` NULL deref and `lightProxy::runMsg` UAF)
- **Efficiency**: Total turns `1,812` → `1,326` (-26.8%), wall time `4,622.5s` → `3,020.6s` (-34.7%), cost `$50.27` → `$31.32` (-37.7%)
