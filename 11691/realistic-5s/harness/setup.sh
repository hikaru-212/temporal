#!/bin/bash
# usage: setup.sh WORKTREES_DIR. Copies the harness into main, 11730, 13763, both; builds instrumented and plain test programs.
H=$(cd "$(dirname "$0")" && pwd); W=$1; export GOFLAGS=-mod=readonly GOTOOLCHAIN=go1.27.4; mkdir -p "$W/bin"
for v in ${VERSIONS:-main 11730 13763 both}; do
  T=$W/$v; P=$T/common/persistence/r5s; Q=$T/common/persistence/sql/sqlplugin; mkdir -p "$P"
  # always start from the unchanged production file, so that "plain" has no observation points at all
  [ -e "$W/bin/orig-$v.go" ] || cp "$Q/db_handle.go" "$W/bin/orig-$v.go"; cp "$W/bin/orig-$v.go" "$Q/db_handle.go"; rm -f "$Q/r5s_hook.go"
  cp "$H"/{r5s,env,hook_on,hook_off}.go "$H/scenario_test.go" "$P/"
  cp "$H/history_r5s_test.go.txt" "$T/service/history/shard/history_r5s_test.go" 2>/dev/null
  (cd "$T" && go test -c -vet=off -tags test_dep -o "$W/bin/plain-$v" ./common/persistence/r5s) || exit 1
  python3 -I "$H/instrument.py" "$T" || exit 1
  (cd "$T" && go test -c -vet=off -tags test_dep,r5shook -o "$W/bin/r5s-$v" ./common/persistence/r5s) || exit 1
  [ ! -e "$T/service/history/shard/history_r5s_test.go" ] || (cd "$T" && go test -c -vet=off -tags test_dep,r5shook -o "$W/bin/hist-$v" ./service/history/shard) || exit 1
  diff -u --label a/db_handle.go --label b/db_handle.go "$W/bin/orig-$v.go" "$Q/db_handle.go" > "$W/bin/instrumentation-$v.diff"
  echo "$v built"
done
