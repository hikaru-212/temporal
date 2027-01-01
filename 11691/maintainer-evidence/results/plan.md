# Probe on exact upstream revisions (written before the first run)

Question: does an expired caller deadline on a healthy PostgreSQL make calls of unrelated callers fail, and what do PR 11730 and PR 13763 each change?

Source: `git archive` of upstream main `3d5633b060526deb3c357ed5158a7518b1004c45`, in a scratch folder. No worktree is used.

| Version | Content |
|---|---|
| main | exactly `3d5633b06` |
| 11730 | main + the diff of PR 11730 (head `775c58b7`) |
| 13763 | main + the diff of PR 13763 (head `fa358db3`) |
| both | main + 11730 + the non-test files of 13763 (its test file conflicts) |

`postgres:16`, new temporary container. 15 s per run, 3 runs per version on lib/pq (`postgres12`), 1 on pgx, one at a time, rotating order.

Predictions, lib/pq: main: most calls without a deadline fail, "no usable database connection found". 11730: none fail, the pool is still replaced a little less than once per second. 13763: none or few fail, the pool is rarely or never replaced. both: none, rarely or never. pgx: none fail anywhere.

Invalid if: a version does not build from the exact files, no short deadline expired, or the database itself failed.
