# Stage 4b: Dynamic Sandbox Verification Protocol (Optional, P1 → P0)

Inspired by Google Big Sleep's empirical proof loop: when a Debug + Assert (ideally
ASan/TSan/UBSan) openGauss or GaussDB test instance is available, dynamically verify
SQL-triggerable `SURVIVED` (`P1`) findings to eliminate all remaining static uncertainty.

## When to Run Stage 4b

Run Stage 4b ONLY when **both** conditions hold:
1. A non-production sandbox database is explicitly configured via environment variables
   (`GAUSS_SANDBOX_HOST`, `GAUSS_SANDBOX_PORT`, `GAUSS_SANDBOX_DB`, `GAUSS_SANDBOX_USER`)
   or CLI flags — **never** run against a production or shared staging cluster.
2. The `SURVIVED` finding is triggerable via SQL / GUC / multi-session queries (e.g.,
   executor wrong results, expression index privilege errors, GUC reload races, parser/
   optimizer crashes).

## How to Run

1. Write a minimal, self-contained SQL reproducer (create isolated temp schema/tables,
   run trigger query, clean up in a final `DROP SCHEMA ... CASCADE`).
2. Execute via the bundled runner:
   ```bash
   python "<skill-dir>/scripts/verify_sql_repro.py" \
     --sql "<path-to-repro.sql>" \
     --expect-mode "<crash|error|wrong-result>" \
     --pattern "<optional regex for expected error/wrong output>"
   ```
3. Interpret exit JSON:
   - `status: "VERIFIED_P0"` → Upgrade finding from `P1` to **`P0 Verified`** (0% FP!) and
     embed the exact minimal `.sql` + observed output/crash signature in the final report.
   - `status: "NOT_REPRODUCED"` → Keep as `P1` or downgrade to `ABSTAIN`, attaching the
     observed output so the developer sees why the repro didn't trip (e.g., planner chose
     a different join plan, GUC flag needed).
   - `status: "NO_SANDBOX_CONFIGURED"` → Skip Stage 4b cleanly and report `P1` static
     verdict.
