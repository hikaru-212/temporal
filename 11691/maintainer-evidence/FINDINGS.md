# Findings

Each statement is marked **observed** (in the logs of this package), **source** (read in code) or **inferred** (fits both, not
measured directly).

## The experiment

[The probe](probe/deadline_pool_test.go) uses Temporal's own SQL shard store on a real PostgreSQL. Eight callers call `UpdateShard`, each on
its own shard row, through one store with a pool of 10 connections:

- Callers 1 and 2 use a deadline of 0.3 to 3 ms and pause 50 ms between calls.
- Callers 3 to 8 have **no deadline** and pause 10 ms. Only their failures are counted.

After 15 s the probe prints the calls, the failures, their error texts, and the number of new pools.

**New pools** = refresh attempts − refresh failures − 1, from Temporal's own metrics `persistence_session_refresh_attempts` and
`persistence_session_refresh_failures`. The 1 is the first connect. An attempt that the one-second limit stops, or that cannot connect, is also
recorded as a failure ([source](https://github.com/temporalio/temporal/blob/3d5633b060526deb3c357ed5158a7518b1004c45/common/persistence/sql/sqlplugin/db_handle.go#L94-L116)).
So this is the number of pools that were **created** after the first one. It does not show how often a pool was removed, how long there was
no pool, or which error asked for the refresh.

| | |
|---|---|
| PostgreSQL | 16.15 in Docker, data in memory, `max_connections=300`, otherwise default |
| Drivers | `lib/pq` 1.12.3 (`postgres12`), `pgx` 5.13.0 (`postgres12_pgx`), `sqlx` 1.4.0, Go 1.27.4 |
| Machine | One Linux ARM64 host |
| Order | 16 runs, one at a time. Each round has every version once. Expectations were [written down](results/plan.md) before the first run |

## Results

This package has 51 probe runs: 16 of the study, 5 repeats of the same day, 20 of the next day and 10 with logging (`ALL-1`).
The tables show only the 16 runs of the study.

**`lib/pq` (observed, `LIBPQ-1`)**

| Version | Runs | Failed calls of callers without a deadline | Per run | New pools per run |
|---|---|---|---|---|
| main | 3 | 20,136 of 23,496 | 83–88% | 15 |
| main + #11730 | 3 | 0 of 20,199 | 0 | 13–14 |
| main + #13763 | 3 | 0 of 20,176 | 0 | 0 |
| main + both | 3 | 0 of 20,160 | 0 | 0 |

The three runs of main: 6,999 of 8,160, 6,749 of 8,094 and 6,388 of 7,242 calls failed.

**`pgx` (observed, `PGX-1`)**

| Version | Runs | Failed calls of callers without a deadline | Per run | New pools per run |
|---|---|---|---|---|
| main | 1 | 0 of 6,899 | 0 | 0 |
| main + #11730 | 1 | 0 of 6,925 | 0 | 0 |
| main + #13763 | 1 | 0 of 6,895 | 0 | 0 |
| main + both | 1 | 0 of 6,902 | 0 | 0 |

In all 14 `pgx` runs of this package, no call failed (observed, `PGX-2`). In two of them, one of main and one of main +
#11730, the pool was replaced once.

**Repeats (observed, `REP-1`, `REP-2`).** They are not part of the tables.

- Same day: two more runs of main (83% and 85% failed) and one of each other version (none failed).
- Next day, all commands of [REPRODUCE.md](REPRODUCE.md), with sources fetched from GitHub: 78% to 90% failed in four runs of main, and
  none in twelve runs of the other versions. Another workload was running on the machine at that time.

**The server was healthy (observed, `DB-1`).** The PostgreSQL log of the 16 runs shows one start, no `FATAL` or `PANIC`, no
restart, and as only errors 25 statements that were cancelled at the client's request. Its last entry is from 19:13:54 UTC, during run 12.
It has no entry from the last four runs, all with `pgx`. That it covers them follows from [the script](results/runner/run.sh), which copied
the log after run 16 and before it stopped the server, and not from the log itself.

**How to read the percentage.** It counts calls, not time. A call without a pool fails at once, so a caller makes more calls
while there is no pool. This raises the percentage a little. It is not a rate for production.

## Why one caller's deadline can affect the others

On main, with `lib/pq`:

1. The deadline of a caller ends while its connection works on a statement or transaction. `lib/pq` marks that connection as
   bad, and its next use returns `driver.ErrBadConn` (source: `watchCancel` and `syncErr.get` in
   [`conn_go18.go`](https://github.com/lib/pq/blob/v1.12.3/conn_go18.go#L95-L133) and
   [`conn.go`](https://github.com/lib/pq/blob/v1.12.3/conn.go#L192-L200)).
2. Temporal takes `driver.ErrBadConn` as the loss of the database. `ConvertError` calls `reconnect(true)` for the pool that
   **all callers share** ([source](https://github.com/temporalio/temporal/blob/3d5633b060526deb3c357ed5158a7518b1004c45/common/persistence/sql/sqlplugin/db_handle.go#L157-L169)).
3. `reconnect` first removes and closes the pool. Only then does it check whether the last refresh was less than one second
   ago. If so, it returns without a new pool
   ([source](https://github.com/temporalio/temporal/blob/3d5633b060526deb3c357ed5158a7518b1004c45/common/persistence/sql/sqlplugin/db_handle.go#L81-L104)).
4. Until that second is over, every caller gets `no usable database connection found`, also those without a deadline.
   All 73,384 failed calls of the 51 runs in this package had this text (observed, `ERR-1`).

The issue already describes steps 2 and 3. New here is step 1 on a real, healthy database, and its effect on callers without a deadline.

Extra runs with logging show which errors arrive at the handle (observed, `LOG-1`):

- **With #13763:** 73 connection errors. All 73 were `driver: bad connection`, and all 73 came after the caller's context had ended.
- **On main:** 17 connection errors, all `driver: bad connection`, were enough for 15 new pools and 6,034 failed calls of the others.
  The state of the caller's context was not logged on main.
- **Repeated the next day (`LOG-2`):** 90 of 90 with #13763, and 15 connection errors on main.

That step 1 is the origin of these errors is **inferred** from the driver code and fits these observations.

**`pgx` may not be immune.** It closes a connection when a deadline interrupts a statement (source: [`pgconn.go`](https://github.com/jackc/pgx/blob/v5.13.0/pgconn/pgconn.go#L1993-L2003)), and it also returns `driver.ErrBadConn` if a closed
connection is used again (source: `stdlib/sql.go`, [`BeginTx`](https://github.com/jackc/pgx/blob/v5.13.0/stdlib/sql.go#L469-L472),
[`ExecContext`](https://github.com/jackc/pgx/blob/v5.13.0/stdlib/sql.go#L501-L504) and [`QueryContext`](https://github.com/jackc/pgx/blob/v5.13.0/stdlib/sql.go#L519-L522)).
For `BeginTx`, `database/sql` then tries another connection; inside a transaction it returns the error. Whether this happened here is not known: the
two replacements above were in runs without logging. Six more runs with logging had no connection error and no new pool, so the cause of the two
replacements was **not observed**. One replacement alone also does not leave the other callers without a pool. On main, that needs another connection
error within one second (source, step 3).

## What the two pull requests change

| | [#11730](https://github.com/temporalio/temporal/pull/11730) | [#13763](https://github.com/temporalio/temporal/pull/13763) |
|---|---|---|
| Change (source) | Checks the one-second limit **before** it removes the pool | New `ConvertErrorContext`: if the caller's context has ended, a connection error does not start a refresh |
| In this scenario (observed) | No failed calls. The pool is still replaced 13 to 14 times in 15 s | No failed calls. The pool is never replaced |
| Acts on (source) | The period without a pool after any cause of a refresh, as long as the refresh is throttled | One cause: errors after the caller's own context has ended |
| Does not change (source) | That an expired deadline can replace the pool | The order in step 3, for every other cause |
| Opened for | The closed pool in this issue | Spurious errors in matching, [#13715](https://github.com/temporalio/temporal/issues/13715). Its text already says that such an error replaces the whole pool |

**Complementary in this scenario.** Each change alone stopped the failures here. They act at different places: #13763 removes
the trigger that this probe produces, and #11730 limits the damage when a refresh is asked for. For other triggers,
the effect of #11730 follows from its code and its unit test, not from these runs. With both, the runs looked the same as with #13763 alone,
so they show no additional benefit of the combination, only that the two work together.

Each pull request has a unit test that fails on main and passes with the change (observed, `UNIT-1`). Their production changes
apply together without a conflict; `db_handle_test.go` conflicts.

## Limits

Not shown:

- **The permanent outage of the original report**, where the membership heartbeat kept failing with
  `sql: database is closed` for 29 hours, until a restart. It was not reproduced, and its cause is not explained here. Neither pull request adds this error as a reason for a refresh (source).
- **Production failure rates.** The deadlines are artificially short and frequent.
- **Normal deadlines on a saturated server.** Steps 2 to 4 do not depend on the length of a deadline (source), but how often step 1
  happens under real load was not measured.
- **Recovery from every kind of connection failure.** Sessions ended by the server, network faults, restarts and failovers were
  not tested.
- **Stale errors from a pool that was already replaced.** They may have occurred, but were not separated from other errors. #11730
  says that they need a separate change.

Also:

- One machine, one operator. `pgx` has few runs, and its two pool replacements are not explained by a log. MySQL and a complete Temporal server were not tested.
- The pull requests were applied to main `3d5633b06`. Their own branches start from older commits and were not run.
- The times and the plan are local records. Nothing outside this package proves when they were made.
- The PostgreSQL logs of `repeat-main.log`, of `pgx-logged.log` and of the runs of the next day were not kept.
- The four binaries of the study are not in this package, only their checksums and build information.
- The raw logs and scripts are unedited and contain some local names. [results.json](results.json) explains them.
- This package recommends neither of the pull requests over other open work on the pool, such as
  [#9891](https://github.com/temporalio/temporal/pull/9891) and [#13271](https://github.com/temporalio/temporal/pull/13271). Neither of these was run.
