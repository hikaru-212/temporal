#!/bin/bash
# usage: run.sh OUTDIR ; runs the built versions one at a time against a new temporary postgres:16
D=$(cd "$(dirname "$0")" && pwd); O=$1; L=$D/probe.log; [ ! -e "$L" ] || exit 1
docker run -d --rm --name sqlpool-cp-pg16 --tmpfs /var/lib/postgresql/data -p 127.0.0.1:25460:5432 -e POSTGRES_USER=temporal -e POSTGRES_PASSWORD=temporal postgres:16 -c max_connections=300 >/dev/null || exit 1
until docker exec sqlpool-cp-pg16 pg_isready -h 127.0.0.1 -U temporal >/dev/null 2>&1; do sleep 0.5; done; sleep 2
export POSTGRES_SEEDS=127.0.0.1 POSTGRES_PORT=25460; cd "$D/.." || exit 1
one(){ echo "$(date -u +%FT%TZ) version=$1 plugin=$2 load=$(cut -d' ' -f1 /proc/loadavg)" >> "$L"; (cd "$O/../upstream-main/common/persistence/tests" && PROBE_PLUGIN=$2 "$O/probe-$1" -test.run '^TestProbeExpiredDeadlines$' -test.v -test.timeout 2m) >> "$L" 2>&1; echo "exit $?" >> "$L"; }
for o in "main 11730 13763 both" "13763 both main 11730" "both 11730 main 13763"; do for v in $o; do one $v postgres12; done; done
for v in main 11730 13763 both; do one $v postgres12_pgx; done
docker logs sqlpool-cp-pg16 > "$D/postgres.log" 2>&1; docker stop sqlpool-cp-pg16 >/dev/null; echo done >> "$L"
