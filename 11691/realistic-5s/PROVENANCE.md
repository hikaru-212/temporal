# Provenance

| Item | Value |
|---|---|
| Temporal main | `3d5633b060526deb3c357ed5158a7518b1004c45` |
| #11730 | diff of `775c58b76371f2340f878f9770c81cda49953d6e` against its merge base, `patches/11730.diff` |
| #13763 | diff of `fa358db393bb26a47ee3791565f48c2a463bd53b` against its merge base, `patches/13763.diff` |
| PostgreSQL | 16.15, `postgres@sha256:a3b7f434b2dc57ce85a67e171163eb8ab1a1ebcb39d27484661f26b1dfbe30d6` |
| Go, driver | Go 1.27.4, `lib/pq` 1.12.3, `sqlx` 1.4.0, build tag `test_dep` |
| Machine | 6 cores, 7.7 GB memory, arm64, Ubuntu 24.04, Linux 6.8, Docker 29.7.2 with cgroup v2 |
| Runs | 2027-01-01, 10:25 to 10:58 UTC: 82 runs of main, then 79 runs of all four versions in turn. One at a time |

Main and both diffs are the same as in the [first study](../maintainer-evidence/); the checksums are equal.

The programs were built from these sources and the files in `harness/`. They are not included; `raw/programs.sha256` has their checksums. A program that you build will have another
checksum, because the build records the directory.

`raw/*/runs.txt` lists every start with its exit code and the load of the machine. The one-minute load average was between 0.30 and 5.52 on 6 cores. It was highest just after the build, and above 2.5 again in parts of repetitions 6 to 10 of the first batch, for a reason that was not recorded. The results of these runs do not differ from the others.

## Check of the instructions

On 2027-01-01, steps 1 to 3 of [REPRODUCE.md](REPRODUCE.md) were run once from an empty directory, with a fresh fetch of Temporal and a copy of this package. All six runs
behaved as listed there. This was the same machine, with Go's module cache and the PostgreSQL image already present. These runs are not counted and their logs are not included. Step 4 was not repeated.

## Changed for publication

- **Unchanged from the study:** `raw/`, experimental files in `harness/` (excluding the trace generator), `RESULTS.csv`, `EXPECTATIONS.txt`, `harness-at-start.sha256`, and the diffs in `patches/`.
- **Event logs** were compressed with `gzip` after the runs, before publication.
- **Harness after the start of the runs:** `analyze.py` got support for `.gz`, and `trace.py` was added. `harness-at-start.sha256` has the checksums from the start, so `analyze.py` differs from it.
- **`trials/first/hist-main-E-k4-r1.out`:** the private path of the build directory was replaced by `<build directory>`. It is the only edited log.
- **`verify.py`:** checks for missing and additional files, for the trace and for the figures in the documents were added. The expectations are the original ones.
- **Documents** were edited for publication. The figures did not change.

- **Documentation correction after independent audit:** clarified recovery cohorts and timing/outage wording; updated `harness/trace.py` and regenerated `EXECUTION_TRACE.md` to label unpause events and count health checks within the stated failure interval. Raw logs, results, experimental harness sources and patches are unchanged.
