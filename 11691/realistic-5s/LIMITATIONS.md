# Limitations

[FINDINGS.md](FINDINGS.md#the-tests) describes the tests.

## The trigger

1. **The freeze is artificial.** `docker pause` stops every PostgreSQL process for 6 s, and the TCP connections stay open. This may resemble a stalled virtual machine or storage. Crashes, failovers and lost connections were not tested.
2. **The frequency in production is unknown.** The stall must outlast the deadline while at least two writes wait for a PREPARE. Nothing here measures how often that happens.
3. **Most tests are aligned on purpose.** The proxy held the PREPARE for about 20 ms, until Docker had confirmed the freeze. The random-freeze tests have no alignment, but 20 callers write without a pause. With few shard writes, two calls will be at this stage less often.
4. **A saturated PostgreSQL that still answers was not tested.** If it handles the cancel request first, it answers `57014`, and the pool stays (as with the row lock). Which answer comes first on such a server is open. The report of 15 December 2026 on the issue describes a saturated server, so this study neither reproduces nor explains it.
5. **Only `UpdateShard` was made to wait.** Other statements with arguments inside a transaction use the same driver code and should behave alike. That is an inference from the source.
6. **Cancelled contexts were not tested**, for example when a shard or a task queue is unloaded. The source suggests the same path.

## The effect

7. **In reproducing baseline runs, one freeze caused one unrelated-caller outage of about a second.** A lasting outage was not observed, and the permanent closed-pool outage of the original report was not reproduced.
8. **The counts of failed calls describe this test.** The other callers called every 10 ms. Production traffic gives other counts.
9. **The History tests use mocks** for the engine, cluster metadata and host information. The shard context, its deadlines, retries and reacquisition are real. Each call reported 1,000 completed tasks, the default threshold for writing the shard row. A real shard writes that row far less often.
10. **No complete Temporal Server was started**, and no workflow was observed.

## The environment

11. One machine, one PostgreSQL version, one pool size, one stall length, no TLS, no connection pooler such as PgBouncer.
12. Only the plugin `postgres12` (`lib/pq`). `postgres12_pgx` and MySQL were not tested here.
13. Most runs use the proxy and observation points in `db_handle.go`. Ten runs use neither and show the same failure, but they cannot show at which stage each call was.
14. Later commits of main and of the two pull requests were not tested.
15. No other person has reviewed or repeated the study.
