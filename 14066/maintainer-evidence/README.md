# Maintainer evidence for Temporal issue #14066 and PR #14067

A small package to check the key evidence without reading the [full report](../REPORT.md) (Edition 2) or trusting its text.

**The problem.** A database write that carries a task fails in an uncertain way: it may have committed. Its retry then
fails definitely, for example with a rate limit. The retry client returned only the last error, so the shard dropped the
pending task. If the first attempt did commit, the workflow exists, but its first task is not dispatched.

**The invariant.** A task write that may have committed stays tracked until its shard has a new RangeID.

**Versions.** Baseline [`498fe258b`](https://github.com/temporalio/temporal/commit/498fe258b86612f1001b8aebc0567997ab634265) ·
fix [`08149f44e`](https://github.com/temporalio/temporal/commit/08149f44e7f652ec3b47761f057b6e7f4cf0258e)
([PR #14067](https://github.com/temporalio/temporal/pull/14067)) · candidate A, a rejected alternative that also trusts
failed conditions of the retry.

## Essential results

| | Baseline | Fix | Check |
|---|---|---|---|
| **Correctness:** failed regression scenarios, of 148 | 77 (candidate A: 32) | 0 | `COR-1` |
| Mutations of the fix that a test catches | | 14 of 14 | `COR-3` |
| Counterexamples on PostgreSQL / Cassandra: cases with an existing run whose first task was not dispatched | 2 / 2 (candidate A: 0 / 1) | 0 / 0 | `COR-4`, `COR-5` |
| Lock-hold faults: first task **not dispatched in the observed window** (10 to 212 s) | 179 of 180 | 0 of 180 | `COR-6` |
| **Healthy path:** successful write in the retry client | 70 ns | about 2 ns more, no allocation | `HEA-1` |
| PostgreSQL p50 / p99 | 17.2 / 20.0 ms | 17.0 / 19.7 ms | `HEA-2` |
| **During an 8 s lock hold:** other requests to the shard done within 500 ms, 8 concurrent writes | 1,273 of 1,280 | 63 of 1,280 | `AVA-1` |
| Failed requests of the hold, 50/s: raw gRPC | 0 of 600 | 404 of 600 | `AVA-2` |
| Failed requests of the hold, 50/s: Go SDK | 0 of 603 | 14 of 603 | `AVA-2` |

**The trade-off.** The fix passed every tested case and costs almost nothing without faults. It is not neutral for
availability: while the old transaction holds its row lock, the shard cannot get a new RangeID and refuses writes. That
time is lock waiting: the first `UpdateShard` times out after 5.0 s, the next one succeeds 3.6 ms after the lock release
(`REC-1`, `REC-2`), and without a held lock the same recovery takes 3 to 4 ms (`REC-3`). The baseline returns fewer errors
because it reports success for workflows that are not dispatched.

## Level 1: check the recorded evidence (offline, seconds)

```bash
python3 -I -B verify.py
```

Needs only Python 3 (tested with 3.12.3). It recomputes every number above from the records in `evidence.tar.gz` and checks
all checksums. It shows that the numbers follow from the records. It does not prove that Temporal or the fix is correct.

Expected: 18 `PASS`, for 15 results and 3 checks of the files. The other 6 of the 21 results keep the status that the study
gave them: `LIM-1` to `LIM-4` are recomputed too, but stay INCONCLUSIVE (1) or FAIL (3); `ARC-1` and `ARC-2` are
UNAVAILABLE.

## Level 2: rerun the regression tests (no database, minutes)

In an empty directory outside this repository, with `EVIDENCE` set to the path of this directory:

```bash
tar xzf "$EVIDENCE/reproducer.tar.gz"
git init temporal && cd temporal
git fetch --depth 1 https://github.com/temporalio/temporal.git 08149f44e7f652ec3b47761f057b6e7f4cf0258e 498fe258b86612f1001b8aebc0567997ab634265
git checkout 08149f44e7f652ec3b47761f057b6e7f4cf0258e
export H8_REPO=$PWD && cd ../reproducer
./run.sh matrix baseline
./run.sh matrix fix
```

The first `matrix` must report 77 failures of 148 scenarios, the second 0. The tests are those of the PR. For the baseline,
`run.sh` replaces the production files with those of the baseline commit at compile time (`go -overlay`); the checkout does
not change. `./run.sh mutants` runs the 14 mutations.

## Level 3: rerun the faults on a real database (Docker, minutes per run)

```bash
./run.sh postgres start
./run.sh counterexample baseline
./run.sh counterexample fix
./run.sh fault scope fix
./run.sh postgres stop
```

`SETUP.md` in [reproducer.tar.gz](reproducer.tar.gz) describes requirements, all experiments, and for each one whether to expect
an exact result, the same behavior, or numbers that depend on the machine.

On 2026-12-30 every command of `run.sh` was run at least once, from a new clone and with new databases, on the host of the
study. All results had the expected direction; `SETUP.md` lists them, and which runs used a draft of the scripts. One number differed clearly: 16 of 201 SDK
requests failed in the single `client` event, against 3 to 6 per event in the study. **Portability to other machines is not
confirmed.** Historical results that no command here repeats: the statistics over many events, and everything in `ARC-1`.

## Files

| File | Content |
|---|---|
| [results.json](results.json) | 21 results: commit, configuration, value, unit, denominator, window, validity, sources with SHA-256 |
| [verify.py](verify.py) | The offline check |
| [evidence.tar.gz](evidence.tar.gz) | Selected original logs and records. `PROVENANCE.json` names every source and transformation; `select_evidence.py` made the selection |
| [reproducer.tar.gz](reproducer.tar.gz) | Harness, fault proxy, instrumentation, gates, `SETUP.md`, `run.sh` |

## Limits

- One ARM64 host, PostgreSQL 13.5, single-node Cassandra 5.0.9, injected faults. **No production performance or fault
  frequency.** MySQL and multi-node Cassandra were not tested.
- "Not dispatched" covers a finite window. It is not a measurement of permanent loss.
- The client result (`AVA-2`) has one valid process per version. A third process was invalid and is excluded (`LIM-2`).
- Recorded as not passed, and listed so by `verify.py`: all six predictions of the recovery model are INCONCLUSIVE
  (`LIM-1`), one gate violation in a baseline process of `AVA-1` (`LIM-3`), and the overhead check of the instrumentation is
  a FAIL (`LIM-4`).
- The complete logs stay in a private archive. For `COR-6`, the package has complete logs for 180 of the 360 workflows and
  the recorded outcome of each of the others. `ARC-1` lists results that cannot be checked here.

Author: Yen-Hua Chen ([@hikaru-212](https://github.com/hikaru-212)), who also wrote the issue and the PR. AI tools assisted;
see the [disclosure](../README.md#disclosure). Text and data: [CC BY 4.0](../LICENSE-CC-BY-4.0). Code:
[MIT](../LICENSE-MIT). Lines of Temporal in patches and logs keep Temporal's MIT license.
