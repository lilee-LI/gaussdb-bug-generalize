# Regression & RSI Evaluation Guide (`evals/`)

- `golden_set.json` — 5 foundational openGauss-server benchmark cases spanning 5 defect classes (memory UAF, executor state machine, storage codec overflow, multi-thread GUC race, DDL expression privilege).
- `rsi_suite.json` — 10 unseen openGauss-server benchmark cases (`7 dev` + `3 blind holdout`) used to drive Champion/Challenger RSI iterations with `rsi_eval.py`.

## Metrics to Track Across Skill Iterations

1. **Sibling Recall & Patch-Regression Recall**: True sibling bugs, bypasses, and fix-induced regressions recovered within the Defect Contract.
2. **Skeptic Precision**: Fraction of Section 2 findings that are genuine (zero false positives; out-of-contract observations isolated in Section 3).
3. **Efficiency & Stability**: Deduplicated main + subagent turns, wall-clock seconds, USD cost, zero tool errors, and 100% protocol compliance (including 0-finding negative controls).

## Automated Claude Code RSI Harness (`rsi_eval.py`)

```bash
python evals/rsi_eval.py snapshot --skill-dir . --name v3.0 --out-dir .rsi-workspace
python evals/rsi_eval.py run --run-id v3.0 --suite evals/rsi_suite.json --repo /path/to/openGauss-server --skill-dir .
python evals/rsi_eval.py compare --champion .rsi-workspace/runs/v2.1-round2-baseline --challenger .rsi-workspace/runs/v3.0-challenger
```

### Round 1 Scoreboard (`v2.0 → v2.1`, deduplicated telemetry)

| Case | Split | v2.0-champion | v2.1-challenger |
| :--- | :--- | :--- | :--- |
| `dev-1-repl-msg-cap` (`6bbabeb1ff`) | `dev` | `32+140=172` turns · `1521.3s` · `\$14.28` · `3 TPs` | **`24+62=86` turns** (`-50%`) · `1037.1s` · `\$10.63` · **`4 TPs`** (`P1=1, P2=3`) |
| `dev-2-job-cred-owner` (`867867e9de`) | `dev` | `41+70=111` turns · `1623.9s` · `\$14.89` · `3` (1 out-of-contract) | **`30+63=93` turns** · `1180.5s` · `\$12.31` · **`2 in-contract TPs`** |
| `holdout-1-opfusion-describe` (`e48a0516c3`) | `holdout` | `33+182=215` turns · `1477.3s` · `\$21.10` · `comp=MISS` · `0 TPs` | **`18+55=73` turns** (`-66%`) · `803.0s` · `\$8.38` · **`comp=OK` · `3 TPs`** (`P1=2, P2=1`) |

### Round 2 Scoreboard (`v2.1 → v3.0`, deduplicated telemetry)

| Case | Split | v2.1 Baseline | v3.0 Commercial |
| :--- | :--- | :--- | :--- |
| `dev-3-online-ddl-return` (`7a7c8e6d23`) | `dev` | Stalled at `--max-turns 40` (>19m, ad-hoc script) | **`18+51=69` turns** · `632.0s` · `\$6.74` · `comp=OK` · `0` err · `0 FPs` |
| `dev-4-fenced-udf-priv` (`969a39a4d3`) | `dev` | `16+68=84` turns · `852.3s` · `\$8.66` · `1 TP` (`P2=1`) | **`19+61=80` turns** · `888.2s` · **`\$7.33`** · **`4 TPs`** (`P2=4`, +3 `cbmfuncs.cpp` bugs) |
| `dev-5-imcs-charset-ddl` (`43e74880d6`) | `dev` | `36+48=84` turns · `1112.6s` · `\$8.63` · `P1=1, P2=1` | `33+68=101` turns · **`958.2s`** · `\$9.79` · **`P2=2`** (severity corrected via IMCS redo proof) |
| `holdout-2-realtime-rto-failover` (`bd61ee7e68`) | `holdout` | `19+68=87` turns · `1158.5s` · `\$10.26` · `comp=MISS` · `0 FPs` | **`13+44=57` turns** (`-34.5%`) · **`939.2s`** · **`\$7.32`** (`-28.7%`) · **`comp=OK` · `0 FPs`** |

### Round 3 Scoreboard (`v3.0 → v4.0` Quality-First GA, deduplicated telemetry)

| Case | Split | v3.0 Champion | v4.0 Quality-First GA |
| :--- | :--- | :--- | :--- |
| `dev-1-repl-msg-cap` (`6bbabeb1ff`) | `dev` | `17+53=70` turns · `671.5s` · `$6.37` · `comp=OK` · `1 TP` (`P2=1`) | **`8+70=78` turns** · `754.7s` · `$7.92` · **`comp=OK` · `0` err · `5 TPs`** (`P1=1, P2=4`: `DataRcvReceive`, `logicalrep_read_tuple`, HTAP `ParsePopulateImcsParam`, WLM `get_computepool_state`, `START_REPLICATION`) |
| `dev-6-btree-root-cache` (`24ca926067`) | `dev` | `15+62=77` turns · `1205.0s` · `$9.56` · `comp=OK` · `1` err · `2 TPs` (`P2=2`) | `17+107=124` turns · **`1133.4s`** · `$13.47` · **`comp=OK` · `0` err · `0 FPs`** (refuted 3 false suspects, verified thread-per-connection) |
| `dev-7-shell-arg-injection` (`42faa1351c`) | `dev` | `18+46=64` turns · `1028.0s` · `$7.66` · `comp=OK` · `1` err · `2 TPs` (`P2=2`) | **`9+76=85` turns** · `1254.1s` · `$8.36` · **`comp=OK` · `0` err · `2 TPs`** (`P1=1, P2=1`: upgraded to cross-user `define_program_argument` + `run_procedure_job` escalation) |
| `holdout-3-recvlogical-bounds` (`53c15e87c0`) | `holdout` | `37+35=72` turns · `682.4s` · `$5.83` · `comp=OK` · `2 TPs` (`P1=1, P2=1`) | **`18+70=88` turns** · **`674.1s`** · `$7.58` · **`comp=OK` · `0` err · `2 TPs`** (`P2=2`: `pg_recvlogical` `'k'` keepalive OOB bypass + `DataRcvReceive` OOB/underflow) |

## Extending for Internal GaussDB

Add 5–10 internal GaussDB historical bugs where an initial patch missed a sibling path
(e.g., Ustore/DSS/DMS/distributed 2PC) into `golden_set.json` or `rsi_suite.json` to keep
the skill calibrated to your internal codebase.
