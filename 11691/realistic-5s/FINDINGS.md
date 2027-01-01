# Findings

All figures come from 161 runs. Each run had a new PostgreSQL container, database and pool, and ran alone. The baseline is main `3d5633b06`.

## The tests

Every stall or wait lasted 6 seconds. Except in the tests with a 30-second deadline, calls used the default shard I/O deadline of 5 seconds.

| Code | Test | PostgreSQL meanwhile |
|---|---|---|
| A | One `UpdateShard` waits for the answer to PREPARE | frozen |
| E | Two or four such calls at the same time | frozen |
| E2 | 20 callers write without a pause, and the freeze comes at a random moment. Nothing is aligned | frozen |
| B | The calls wait for a row lock in `SELECT … FOR UPDATE` | healthy |
| C | The calls wait for a free connection of the pool | healthy |
| D | Like A, and like E with four calls, but with a deadline of 30 seconds | frozen |
| N1, N2 | Like E with four calls, and like E2, but without the freeze | healthy |

In A, D and E, a proxy held the PREPARE until Docker had confirmed the freeze, then sent it to the frozen server.

## Results on main

| Test | Runs | The call returned | Error that reached `ConvertError` | Pool | Failed calls of other callers |
|---|---:|---|---|---|---|
| A. One call in PREPARE | 10 | 1.05–1.07 s late | `driver.ErrBadConn` | replaced once, missing for 15–23 ms | 0 |
| E. Two calls | 5 | 1.06–1.07 s late | `driver.ErrBadConn` | missing for 0.99–1.00 s | 85 per run |
| E. Four calls | 20 | 1.04–1.08 s late | `driver.ErrBadConn` | missing for 0.97–1.01 s | 84–86 per run |
| E. Four calls through the History shard context | 10 | 1.04–1.08 s late | `driver.ErrBadConn` | missing for 0.98–1.00 s | 336–687 per run |
| E2. Random freeze, with proxy | 10 | 1.02–1.08 s late | `driver.ErrBadConn` for 2 to 7 of 20 calls | missing for 0.97–1.01 s | 84–85 per run |
| E2. Random freeze, no proxy, production code unchanged | 10 | 1.03–1.08 s late | not recorded | not recorded | 85 in 7 runs, 0 in 3 |
| B. Row lock | 6 | 1–5 ms late | SQLSTATE `57014` | untouched | 0 |
| C. No free connection | 6 | 0–1 ms late | none; `context deadline exceeded` | untouched | 0 |
| D. 30-second deadline | 6 | successfully | none | untouched | 0 |
| N1, N2. No stall | 9 | successfully | none | untouched | 0 |

- "Late" means after the deadline. `lib/pq` did not return at the deadline, but only when the server had resumed.
- "Other callers" started only after an independent connection had an answer from PostgreSQL. That check did not fail again in any run.
- The stall alone is harmless (D). The deadline has to expire during it.
- `57014` means that PostgreSQL itself cancelled the statement. It is not `driver.ErrBadConn`.

## The mechanism

Observed in the logs, the call stacks and the [trace](EXECUTION_TRACE.md):

1. The write waits in `prepareTo` → `readParseResponse` of `lib/pq`, both 1 s and 5.5 s into the stall.
2. The deadline expires, and `lib/pq` sends a cancel request. The call stays blocked.
3. The server resumes and answers the PREPARE **without an error**. The driver returns `driver.ErrBadConn` anyway. This happened in 409 of 409 calls at this stage, in all versions.
4. On main, every such error calls `reconnect(true)`. The first refresh replaces the pool. Processing of the second refresh began 9 to 42 ms later, measured after acquiring the refresh mutex, not at error arrival. That refresh handles an error from the **old** pool, but removes the **new** one, in the trace about 0.2 ms after its installation. The throttle refuses a replacement for the rest of the second.

Inferred from the source: when the deadline expires, `lib/pq` marks the connection as bad. It checks that mark between PREPARE and EXECUTE, and `database/sql` does not retry inside a transaction.

In the random-freeze runs with the proxy, the stage at the freeze decided the result of each of the 200 calls on main:

| Waiting for the answer to | Calls | Result |
|---|---:|---|
| PREPARE of `UPDATE shards` | 32 | `driver.ErrBadConn` |
| EXECUTE of `UPDATE shards` | 37 | `transaction has already been committed or rolled back`, no refresh |
| BEGIN or `SELECT … FOR UPDATE` | 101 | `context deadline exceeded`, no refresh |
| COMMIT | 30 | success, although the deadline had passed |

## History shards

These runs used the real path `SetQueueState` → `updateShardInfo` → `newIOContext` → `ShardManager`. Other shards that wrote while the pool was missing got an
error and had to acquire their shard again, which waits before it retries. Across all seven shards (four targets and unrelated shards 41–43), the slowest shard needed 1.1 to 3.0 s after PostgreSQL had
recovered, more than 2.6 s in 9 of 10 runs. Among unrelated shards 41–43 alone, the slowest needed 1.010 to 2.958 s after recovery, more than 2.6 s in 4 of 10 runs. So the effect on shards can last longer than the missing pool.

## The two pull requests

Time without a pool, and failed calls of other callers in these three tests together:

| Version | Four calls | Four calls, History | Random freeze, with proxy | Failed calls |
|---|---|---|---|---|
| main | 20 runs: 0.97–1.01 s | 10 runs: 0.98–1.00 s | 10 runs: 0.97–1.01 s | 6,881 of 42,444 |
| main + #11730 | 10 runs: 17–27 ms | 5 runs: 21–27 ms | 5 runs: 28–36 ms | 0 of 27,190 |
| main + #13763 | 10 runs: none | 5 runs: none | 5 runs: none | 0 of 27,279 |
| main + both | 10 runs: none | 5 runs: none | 5 runs: none | 0 of 27,212 |

With #11730, a needless replacement of the pool remains. With #13763, `driver.ErrBadConn` still arrives, but it no longer causes a refresh.

## Unexpected results

- In one of 25 random-freeze runs with the proxy (with #13763), a SELECT ended with `57014`. Its PREPARE had been answered normally, and the late cancel request stopped its EXECUTE. The pool was not touched.
- All 10 random-freeze runs with the proxy on main had at least two calls in PREPARE. That a single call is not enough therefore rests on test A and on one trial run.
- One trial did not start, because its program had not been built. Its log is in `trials/first`.
