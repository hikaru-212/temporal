# Reproduce

Needs Linux, `bash`, Git, Docker, Python 3 and Go. Your user must be able to open `/var/run/docker.sock`, because the test freezes its container through the Docker API.
Port 25470 on 127.0.0.1 must be free, and no container may have the name `r5s-pg16`. The scripts select Go 1.27.4; an older `go` command, from 1.21 on, downloads it.
Run the blocks in order, in one `bash` shell, in a new empty directory outside this repository.

| Step | Time |
|---|---|
| 2. Build | minutes the first time |
| 3. One run | 11 to 15 s |
| 4. All 161 runs | about 35 minutes |

## 1. Get the tested sources

```bash
export EVIDENCE=/path/to/11691/realistic-5s   # absolute path
export W=$PWD
```

```bash
git init -q main
git -C main fetch -q --depth 1 https://github.com/temporalio/temporal.git 3d5633b060526deb3c357ed5158a7518b1004c45
git -C main checkout -q --detach FETCH_HEAD
for v in 11730 13763 both; do git -C main worktree add -q --detach ../$v; done
git -C 11730 apply "$EVIDENCE/patches/11730.diff"
git -C 13763 apply "$EVIDENCE/patches/13763.diff"
git -C both apply "$EVIDENCE/patches/11730.diff"
git -C both apply --exclude='*db_handle_test.go' "$EVIDENCE/patches/13763.diff"
sha256sum -c "$EVIDENCE/patches/tested-sources.sha256"
```

The last command must report only `OK`. In `both`, one test file of #13763 is left out, because the two pull requests conflict there. Their production files do not conflict.

## 2. Build

```bash
"$EVIDENCE/harness/setup.sh" "$W"
```

This copies the test code into the four checkouts and builds three programs for each version:

| Program | Content |
|---|---|
| `plain` | production code without any change |
| `r5s` | with observation points in `db_handle.go` (`patches/instrumentation-*.diff`). They report values and change no decision or order |
| `hist` | like `r5s`, but it calls the real History shard context |

## 3. One run

The arguments are: program, version, test, number of calls, repetition.

```bash
run() { "$EVIDENCE/harness/run.sh" "$W" "$W/out" "$@"; }
run r5s main E 4 1                    # four aligned calls: the failure
run r5s 11730 E 4 1                   # the same with #11730
run r5s 13763 E 4 1                   # the same with #13763
run r5s both E 4 1                    # the same with both
run hist main E 4 1                   # through the History shard context
run plain main E2 20 1 R5S_PROXY=0    # random freeze, no proxy, unchanged production code
python3 -I -B "$EVIDENCE/harness/analyze.py" "$W/out"
```

What to look for in the output:

| Run | Expected |
|---|---|
| `r5s-main-E`, `hist-main-E` | `badconn_in_converterror=4`, `pools_removed=2`, `no_pool_longest_ms` near 1000, `unrelated_failed_no_pool` above 0 |
| `r5s-11730-E` | `pools_removed=1`, no `unrelated_failed` |
| `r5s-13763-E`, `r5s-both-E` | `badconn_in_converterror=4`, no `pools_removed`, no `unrelated_failed` |
| `plain-main-E2` | `unrelated_failed_no_pool` above 0 in most runs, not in all (7 of 10 in the study) |

Values that are zero are not printed. The number of failed calls depends on the machine. Run one test at a time and nothing else that is heavy.

Other tests on main, by code: `A 1`, `B 4`, `C 4`, `D 1`, `D 4`, `N1 4`, `N2 20`. [FINDINGS.md](FINDINGS.md#the-tests) explains the codes.

## 4. All runs of the study

```bash
"$EVIDENCE/harness/baseline.sh" "$W" "$W/all/baseline"
"$EVIDENCE/harness/patches.sh" "$W" "$W/all/patches"
python3 -I -B "$EVIDENCE/harness/analyze.py" "$W/all" "$W/RESULTS.csv"
```

## What a run does

It starts a new container with its data in memory, creates a database and a pool of 20 connections, opens all of them, and waits 1.2 s so that the
first connect is outside the throttle. After the freeze, other callers start only when an independent connection, without Temporal and without the proxy, has an answer again.
They then call for 3 s. The container is removed at the end.

| File in `harness/` | Content |
|---|---|
| `r5s.go` | event recorder, PostgreSQL wire proxy, container control, independent check |
| `env.go` | Temporal's persistence factory with the default limits, metrics and retries of the History service; the tests |
| `scenario_test.go`, `history_r5s_test.go.txt` | entry points |
| `hook_on.go`, `hook_off.go`, `instrument.py` | the observation points |
| `analyze.py`, `trace.py` | raw events to one row per run, and to the trace |
