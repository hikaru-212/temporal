# Temporal Server review evidence

Focused evidence for selected Temporal Server PR reviews: test-only patches,
compact execution records, revision provenance, and reproduction instructions.
This directory contains no Temporal production source tree, build cache,
toolchain, or test binary.

| Review | Invariants | Evidence |
| --- | --- | --- |
| [PR #12772](12772/) | Pagination byte reservations survive merge and context cleanup until explicit owner release, and remain reserved during persistence before handler cleanup. | Two corrected BASE RED / HEAD GREEN comparisons, plus earlier focused HEAD normal and race-detector runs. |
| [Issue #14066 / PR #14067](14066/) | A task write that may have committed stays tracked until its shard has a new RangeID, even if a retry of the write definitely fails. | Study of the defect, the fix and its cost, by the author of the issue and the PR. With lock-hold faults on PostgreSQL, 179 of 180 committed workflows were not dispatched in the observed window before the fix, and 0 of 180 with it. Closed with limitations: no production performance claims, and the recovery-time predictions are INCONCLUSIVE. Reports (English, 繁體中文), datasets, figures and checking scripts. A [maintainer evidence package](14066/maintainer-evidence/) adds selected original logs, an offline check, and a reproducer for selected representative experiments; the complete experiment archive remains private. |
| [Issue #11691](11691/maintainer-evidence/) | One caller's expired deadline must not take the SQL connection pool away from other callers. | Live PostgreSQL probe on main `3d5633b06`, alone and with PR #11730, PR #13763 and both. With `lib/pq`, 20,136 of 23,496 calls without a deadline failed on main and none in the other versions. Artificial deadlines, one machine; the permanent outage of the issue was not reproduced. Raw logs, an offline check and a reproducer. |
| [Issue #11691, follow-up](11691/realistic-5s/) | The same invariant with the default 5-second shard I/O deadline. | 161 runs on main `3d5633b06`, alone and with PR #11730, PR #13763 and both. After a controlled 6-second PostgreSQL stall, with two or more writes waiting for a PREPARE, main had no connection pool for about 1 s although PostgreSQL answered again. Each PR alone prevented it. Artificial stall, one machine; production frequency is unknown and no permanent outage was reproduced. Raw logs, an offline check and a reproducer. |

The package follows the case-oriented organization of
[Ray review-evidence](https://github.com/hikaru-212/ray/tree/review-evidence),
using the requested flat `12772/` case directory. Results are bounded by the
specific revisions, tests, and environment documented in each case.

Verify the evidence files from this repository root:

```bash
grep -v '  README.md$' 12772/SHA256SUMS | sha256sum -c
(cd 14066 && sha256sum -c SHA256SUMS)
(cd 14066/maintainer-evidence && python3 -I -B verify.py)
(cd 11691/maintainer-evidence && python3 -I -B verify.py)
(cd 11691/realistic-5s && python3 -I -B verify.py)
```

`12772/SHA256SUMS` also records this index as it was in commit `8dca88f`. The index has changed since, so the
command leaves that one entry out.

The licenses in `14066/` (CC BY 4.0 and MIT) apply only to that directory. They do not cover the other cases or
Temporal itself.

This `review-evidence` branch has its own history. It shares no commits with the Temporal production branches.
