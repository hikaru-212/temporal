#!/bin/bash
# usage: build.sh TREE OUTDIR ; TREE = git archive of 3d5633b06. Builds the four versions one after the other through overlays.
D=$(cd "$(dirname "$0")" && pwd); T=$1; O=$2; P=$D/../public-sources; export GOFLAGS=-mod=readonly GOPROXY=off GOTOOLCHAIN=go1.27.4
mkdir -p "$O"
for v in main 11730 13763 both; do
  X=$O/src-$v; mkdir -p "$X"; for f in $(grep -h '^+++ b/' "$P/d-11730.diff" "$P/d-13763.diff" | sed 's#+++ b/##' | sort -u); do mkdir -p "$X/$(dirname "$f")"; cp "$T/$f" "$X/$f"; done
  ( cd "$X" && case $v in 11730) git apply --verbose "$P/d-11730.diff";; 13763) git apply --verbose "$P/d-13763.diff";; both) git apply --verbose "$P/d-11730.diff" && git apply --verbose --exclude='*_test.go' "$P/d-13763.diff";; esac ) || exit 1
  python3 -I - "$X" "$T" "$D/deadline_pool_test.go.txt" > "$O/overlay-$v.json" <<'P'
import sys,os,json
x,t,p=sys.argv[1:]; r={t+'/common/persistence/tests/zz_probe_test.go':p}
for d,_,fs in os.walk(x):
    for f in fs: r[os.path.join(d,f).replace(x,t,1)]=os.path.join(d,f)
json.dump({'Replace':r},sys.stdout,indent=1)
P
  ( cd "$T/common/persistence/tests" && go test -vet=off -c -overlay="$O/overlay-$v.json" -tags test_dep -o "$O/probe-$v" . ) || exit 1
  echo "$v $(sha256sum < "$O/probe-$v" | cut -c1-16) db_handle.go $(sha256sum < "$X/common/persistence/sql/sqlplugin/db_handle.go" | cut -c1-16)"
done
