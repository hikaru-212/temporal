# Reproduce

Needs Linux or macOS with `bash`, Git, curl, Docker, Python 3 and Go. The study used Go 1.27.4, the version in Temporal's `go.mod`. An older `go`
command, from 1.21 on, downloads that version by itself (`GOTOOLCHAIN=auto`, the default of Go). A newer one uses itself, which was not tested.
`export GOTOOLCHAIN=go1.27.4` selects the tested version in both cases. Run the blocks in order, in one `bash` shell, in an empty directory outside this repository.

| Step | Time, after the first build | What to expect |
|---|---|---|
| 2. Unit tests, no database | seconds | **Exact**: each test fails or passes as listed |
| 4. One run per version | about 70 s | **Same behavior**, other numbers |
| 5. All runs | about 5 min | **Same behavior**, other numbers |

"Same behavior" means, with `lib/pq`: calls without a deadline fail on main and not in the other versions; the pool is
replaced on main and with #11730, and not with #13763. With `pgx` no call failed here, and two of 14 runs had one new pool. The percentage of failed calls depends on the machine. Nobody has
tried this on a second machine yet.

`verify.py --compare` marks each of your runs: `AS EXPECTED`; `RARE` for one new pool with `pgx` on main or with #11730; `DIFFERENT` for behavior that
this study did not see, which is not necessarily wrong; or `INVALID` if the log is damaged, has a run twice, or has a run without calls.

## 1. Get the tested sources

```bash
export EVIDENCE=/path/to/11691/maintainer-evidence
```

```bash
git init -q main
git -C main fetch -q --depth 1 https://github.com/temporalio/temporal.git 3d5633b060526deb3c357ed5158a7518b1004c45
git -C main checkout -q --detach 3d5633b060526deb3c357ed5158a7518b1004c45
for v in 11730 13763 both; do git -C main worktree add -q --detach ../$v; done

curl -fsSL -o 11730.diff https://github.com/temporalio/temporal/compare/6805caea59e35d0611ed96be69641b8d86bff11c...775c58b76371f2340f878f9770c81cda49953d6e.diff
curl -fsSL -o 13763.diff https://github.com/temporalio/temporal/compare/98ab73e3206f6cdf9a5229f51693c7dcd9214b86...fa358db393bb26a47ee3791565f48c2a463bd53b.diff
sha256sum -c "$EVIDENCE/probe/pr-diffs.sha256"

git -C 11730 apply ../11730.diff
git -C 13763 apply ../13763.diff
git -C both apply ../11730.diff
git -C both apply --exclude='*db_handle_test.go' ../13763.diff
sha256sum -c "$EVIDENCE/probe/tested-sources.sha256"

for v in main 11730 13763 both; do cp "$EVIDENCE/probe/deadline_pool_test.go" $v/common/persistence/tests/; done
```

Both checksum commands must report only `OK` (on macOS use `shasum -a 256 -c`). The links name commits, so they give the
tested diffs even if a pull request changes later. In `both`, the test file of #13763 is left out because the two pull
requests conflict there. Their production files do not conflict. ([The build script of the study](results/runner/build.sh) also left out `common_test.go`
of #13763. That is a test file, so the production code is the same.)

GitHub creates the two diffs on request, and could change their format. If only the first checksum command fails, the second one decides: it checks
the patched sources themselves.

## 2. Smoke test: the unit tests of the pull requests

These use a fake clock and mocks. They check the two code changes, not the effect of a real deadline.

```bash
git -C main worktree add -q --detach ../unpatched
cp 11730/common/persistence/sql/sqlplugin/db_handle_test.go unpatched/common/persistence/sql/sqlplugin/
cp 13763/common/persistence/sql/common_test.go unpatched/common/persistence/sql/
T='TestDatabaseHandleThrottledForcedReconnectKeepsPool|TestDatabaseHandleConvertErrorContext|TestTxExecuteCommitAfterContextDone'
for v in unpatched 11730 13763; do
  echo "## $v"
  (cd $v && go test -trimpath -count=1 -tags test_dep -v -run "$T" ./common/persistence/sql ./common/persistence/sql/sqlplugin)
done 2>&1 | tee smoke.log
```

| Version | Expected |
|---|---|
| `unpatched`: main with the tests, without the changes | `...ThrottledForcedReconnectKeepsPool` and `TestTxExecuteCommitAfterContextDone` **fail** |
| `11730` | `...ThrottledForcedReconnectKeepsPool` passes |
| `13763` | `TestDatabaseHandleConvertErrorContext` and `TestTxExecuteCommitAfterContextDone` pass |

`TestDatabaseHandleConvertErrorContext` cannot be built on main, because it calls a function that #13763 adds.

## 3. Start PostgreSQL

```bash
export POSTGRES_SEEDS=127.0.0.1 POSTGRES_PORT=5432   # choose another port if this one is in use
IMAGE=postgres@sha256:a3b7f434b2dc57ce85a67e171163eb8ab1a1ebcb39d27484661f26b1dfbe30d6   # PostgreSQL 16.15
docker run -d --rm --name temporal-11691-postgres --tmpfs /var/lib/postgresql/data -p 127.0.0.1:$POSTGRES_PORT:5432 \
  -e POSTGRES_USER=temporal -e POSTGRES_PASSWORD=temporal $IMAGE -c max_connections=300
until docker exec temporal-11691-postgres pg_isready -h 127.0.0.1 -U temporal; do sleep 1; done
```

The data is in memory, as in the study. The user and password are the defaults of Temporal's persistence tests.

## 4. One run per version

```bash
run() {  # run VERSION PLUGIN
  echo "$(date -u +%FT%TZ) version=$1 plugin=$2"
  (cd $1 && PROBE_PLUGIN=$2 go test -count=1 -tags test_dep ./common/persistence/tests -run '^TestProbeExpiredDeadlines$' -v)
  echo "exit $?"
}
for v in main 11730 13763 both; do run $v postgres12; done 2>&1 | tee quick.log
python3 -I -B "$EVIDENCE/verify.py" --compare quick.log
```

The first run of each version also builds it, which can take minutes. The probe itself always measures for 15 s, and it
never fails because of its counts: `PASS` only means that it finished. Read the line that starts with `PROBE`.

## 5. All runs of the study

```bash
{
  for v in main 11730 13763 both; do run $v postgres12; done
  for v in 13763 both main 11730; do run $v postgres12; done
  for v in both 11730 main 13763; do run $v postgres12; done
  for v in main 11730 13763 both; do run $v postgres12_pgx; done
} 2>&1 | tee run.log
python3 -I -B "$EVIDENCE/verify.py" --compare run.log
```

Run nothing else that is heavy at the same time.

## 6. Optional: see which errors trigger the refresh

```bash
for v in main 13763; do
  git -C $v apply "$EVIDENCE/probe/logging-$v.diff"
  echo "## $v"
  (cd $v && PROBE_PLUGIN=postgres12 go test -count=1 -tags test_dep ./common/persistence/tests -run '^TestProbeExpiredDeadlines$' -v) > logged-$v.txt 2>&1
  grep PROBE logged-$v.txt
  grep -E '^CEC? ' logged-$v.txt | sort | uniq -c | sort -rn
  git -C $v apply -R "$EVIDENCE/probe/logging-$v.diff"
done
```

`CE` lines are errors that reach `ConvertError`. `CEC` lines are errors that reach `ConvertErrorContext` of #13763, with the
state of the caller's context. Expected with #13763: every line with `conn-error true` also has `ctx-ended true`.

## 7. Stop the database

```bash
docker stop temporal-11691-postgres
```
