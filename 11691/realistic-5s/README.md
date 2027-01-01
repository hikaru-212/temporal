# Follow-up for Temporal issue #11691: the pool failure with the default 5-second deadline

The [first study](../maintainer-evidence/) reproduced the failure of [issue #11691](https://github.com/temporalio/temporal/issues/11691)
with artificially short deadlines of 0.3 to 3 ms, and did not test normal ones. This follow-up uses the real one: 5 seconds, the default of
`history.shardIOTimeout`. It adds to the first study and replaces nothing in it.

## 1. What was reproduced?

On an unchanged Temporal main, a PostgreSQL stall that outlasts the 5-second deadline can leave the shared SQL connection
pool missing for about one second **after PostgreSQL has recovered**. During that second, callers that had nothing to do with the
stalled calls fail with `no usable database connection found`.

## 2. Under what exact conditions?

- **Stall:** PostgreSQL was frozen for 6 seconds with `docker pause`.
- **Calls:** at that moment, two or more `UpdateShard` transactions were waiting for the server's answer to the PREPARE of `UPDATE shards`. One such call
  replaces the pool, but no other call failed.
- **Versions:** main [`3d5633b06`](https://github.com/temporalio/temporal/commit/3d5633b060526deb3c357ed5158a7518b1004c45), plugin `postgres12` (`lib/pq` 1.12.3), PostgreSQL 16.15, pool of 20.

In most tests a proxy aligned the calls with the freeze. Without any proxy or change to production code, with 20 busy callers and a freeze
at a random moment, the failure occurred in **7 of 10 runs**.

## 3. What failed after PostgreSQL recovered?

A separate connection, independent of Temporal, first confirmed that PostgreSQL answered again. Only calls that started after that are counted.
Four aligned `UpdateShard` calls per run:

| Version | Runs | Time without a pool | Failed calls of other callers |
|---|---:|---|---|
| main | 20 | 0.97–1.01 s | 84–86 per run |
| main + #11730 | 10 | 17–27 ms | 0 |
| main + #13763 | 10 | none | 0 |
| main + both | 10 | none | 0 |

The failed calls were updates of other shards, a shard read and the cluster membership heartbeat. The [trace](EXECUTION_TRACE.md) shows why: the first
`driver.ErrBadConn` replaces the pool. The second, still from the old pool, removes the **new** pool, and the 1-second throttle blocks another refresh.

Through the real History shard context, unrelated shards also lost their acquired state. Across all seven shards (four targets and unrelated shards 41–43), the slowest needed 1.1 to 3.0 s to get it back. Among unrelated shards alone, the slowest needed 1.010 to 2.958 s after PostgreSQL recovered.

## 4. Which fixes prevented it?

[#11730](https://github.com/temporalio/temporal/pull/11730) and [#13763](https://github.com/temporalio/temporal/pull/13763) each prevented it alone, in every run.
With #11730 the pool was still replaced once. With #13763 it stayed untouched.

These cases on main did not trigger a refresh: waiting for a row lock, waiting for a free connection, the same stall with a 30-second
deadline, and no stall. See [FINDINGS.md](FINDINGS.md).

## 5. How can it be verified or reproduced?

**Offline, a few seconds.** This recomputes every row of `RESULTS.csv`, the trace and the main figures from the raw logs of all 161 runs. It needs only Python 3 (tested with 3.12.3):

```bash
python3 -I -B verify.py
```

Expected: 24 `PASS`.

**With Docker and Go, about 15 seconds per run after the build.** See [REPRODUCE.md](REPRODUCE.md).

## 6. What remains unproven?

- **Frequency in production.** The freeze is artificial, and nothing here measures a rate.
- **A lasting or permanent outage.** In reproducing baseline runs, each freeze caused one unrelated-caller outage of about a second.
- **A saturated PostgreSQL that still answers.** The report of 15 December 2026 on the issue describes one. This study does not explain it.
- **A complete Temporal Server.** None was started.
- **Other drivers and failures**, such as `pgx`, MySQL, lost connections, restarts and failovers.

The full list is in [LIMITATIONS.md](LIMITATIONS.md).

## Files

| File | Content |
|---|---|
| [FINDINGS.md](FINDINGS.md) | All results, the mechanism, unexpected results |
| [EXECUTION_TRACE.md](EXECUTION_TRACE.md) | Event sequences with timestamps, generated from the raw logs |
| [LIMITATIONS.md](LIMITATIONS.md) | What was not tested or not shown |
| [REPRODUCE.md](REPRODUCE.md) | Commands and requirements |
| [RESULTS.csv](RESULTS.csv) | One row per run, 161 rows |
| [raw/](raw/) | Logs of all counted runs: events (`.jsonl.gz`), test output (`.out`), PostgreSQL (`.pg.log`) |
| [trials/](trials/) | Logs of the trial runs before the study. Not counted |
| [harness/](harness/), [patches/](patches/) | The test code as it was run, both pull request diffs, the observation points, checksums of the tested sources |
| [EXPECTATIONS.txt](EXPECTATIONS.txt) | What was expected, written while the first batch was running |
| [PROVENANCE.md](PROVENANCE.md) | Versions, environment, and what was changed for publication |
| [verify.py](verify.py), [SHA256SUMS](SHA256SUMS) | The offline check, checksums of all files |

File names and some tables use short codes for the tests, such as `E` or `E2`. [FINDINGS.md](FINDINGS.md#the-tests) explains them.

## Authorship and AI assistance

By Yen-Hua Chen ([@hikaru-212](https://github.com/hikaru-212)), an independent contributor and not the author of the issue or of either pull request.
This is not an official Temporal assessment. AI tools assisted the code analysis, the design, execution and verification of the experiment, and the
writing. No other person has reviewed or repeated it. The conclusions are the author's responsibility.

Text and logs: [CC BY 4.0](../maintainer-evidence/LICENSE-CC-BY-4.0). Code: [MIT](../maintainer-evidence/LICENSE-MIT). Lines of Temporal in patches and logs keep Temporal's MIT license.
