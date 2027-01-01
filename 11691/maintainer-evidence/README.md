# Maintainer evidence for Temporal issue #11691: expired deadlines and the shared SQL pool

A small package to check one question of [issue #11691](https://github.com/temporalio/temporal/issues/11691) without trusting its text.

**The question.** A [comment of 15 December 2026](https://github.com/temporalio/temporal/issues/11691#issuecomment-7739982137) infers
from logs and driver code that, with `lib/pq`, a statement that hits its deadline can end in `driver.ErrBadConn` and a
replacement of the whole connection pool. It says that this was not reproduced.

**The answer.** It can. On a healthy PostgreSQL 16.15, two callers with very short deadlines made most calls of six *other*
callers fail, although those had no deadline. [#11730](https://github.com/temporalio/temporal/pull/11730) and
[#13763](https://github.com/temporalio/temporal/pull/13763) each stopped the failures, in different ways.

**Versions.** Main [`3d5633b06`](https://github.com/temporalio/temporal/commit/3d5633b060526deb3c357ed5158a7518b1004c45) ·
#11730 at [`775c58b76`](https://github.com/temporalio/temporal/commit/775c58b76371f2340f878f9770c81cda49953d6e) ·
#13763 at [`fa358db39`](https://github.com/temporalio/temporal/commit/fa358db393bb26a47ee3791565f48c2a463bd53b), each applied to that main.

## Result

`postgres12` plugin (`lib/pq` 1.12.3), pool of 10, 15 s per run, one machine:

| Version | Runs | Failed calls of callers without a deadline | Per run | New pools per run |
|---|---|---|---|---|
| main | 3 | 20,136 of 23,496 | 83–88% | 15 |
| main + #11730 | 3 | 0 of 20,199 | 0 | 13–14 |
| main + #13763 | 3 | 0 of 20,176 | 0 | 0 |
| main + both | 3 | 0 of 20,160 | 0 | 0 |

- Every counted failure was `no usable database connection found`.
- "New pools" are those created after the first one. [FINDINGS.md](FINDINGS.md#the-experiment) has the exact definition and its limits.
- Repeats, also from new sources the next day: 78 to 90% on main, none in the other versions.
- With `postgres12_pgx` (`pgx` 5.13.0), no call failed in 14 runs. The pool was replaced once in two of them. The cause was not observed.
- **In this scenario the two changes complement each other.** #11730 keeps the pool while a refresh is throttled, whatever
  asked for the refresh, but expired deadlines still replaced the pool almost once per second. #13763 removes this one cause of a refresh.
  [FINDINGS.md](FINDINGS.md) explains the mechanism and what is observed or inferred.

## Not shown

- **The permanent outage of the original report.** No run ended with a pool that stayed closed.
- **Production failure rates.** The deadlines (0.3 to 3 ms) are artificially short, to make the event frequent.
- **Normal deadlines on a saturated server.** That case is plausible, but was not tested.
- **Recovery from every kind of connection failure.** Ended sessions, network faults, restarts and failovers were not tested.
- **Stale errors from a pool that was already replaced.** They were not isolated here. #11730 names them as separate work.

## Check it

**Offline, seconds.** Recomputes the numbers from the raw logs of all runs, and checks the logs against the probe and the PostgreSQL log.
These files are fixed, so everything must match exactly:

```bash
python3 -I -B verify.py
```

Needs only Python 3 (tested with 3.12.3). Expected: 16 `PASS`.

**Without a database, seconds after the build.** The unit tests of the two pull requests, with and without their change.

**With Docker, about 70 s for one run per version, 5 minutes for all.** [REPRODUCE.md](REPRODUCE.md) has the commands. Then
`verify.py --compare run.log` compares your runs with the study. It checks the behavior only, because the numbers depend on the machine.

## Files

| File | Content |
|---|---|
| [FINDINGS.md](FINDINGS.md) | Results, mechanism, the two changes, limits |
| [REPRODUCE.md](REPRODUCE.md) | Commands for the four versions |
| [probe/](probe/) | The Go probe as it was run, optional logging patches, checksums of the tested sources |
| [results/](results/) | Unedited logs of the runs and of PostgreSQL, the plan, build records |
| [results.json](results.json) | Every result with its kind, and the source of each log |
| [verify.py](verify.py) | The offline check |
| [SHA256SUMS](SHA256SUMS) | Checksums of all files |

## Authorship and AI assistance

By Yen-Hua Chen ([@hikaru-212](https://github.com/hikaru-212)), an independent contributor and not the author of the issue or of
either pull request. This is not an official Temporal assessment.

AI tools assisted the code analysis, the design, execution and verification of the experiment, and the writing of this package.
No other person has reviewed or repeated it. The conclusions are the author's responsibility.

Text and logs: [CC BY 4.0](LICENSE-CC-BY-4.0). Code: [MIT](LICENSE-MIT). Lines of Temporal in patches and logs keep Temporal's MIT license.
