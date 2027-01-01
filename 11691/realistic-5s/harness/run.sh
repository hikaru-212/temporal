#!/bin/bash
# usage: run.sh WORKTREES_DIR OUT_DIR PROGRAM VERSION SCENARIO K REP [NAME=VALUE ...]
# PROGRAM: r5s (instrumented), plain (no observation points) or hist (History shard context). One run, one new in-memory PostgreSQL 16.
W=$1; O=$2; P=$3; V=$4; S=$5; K=$6; N=$7; shift 7; mkdir -p "$O"; ID=$P-$V-$S-k$K-r$N$(printf -- '-%s' "$@" | tr -d '=' | sed 's/^-$//'); C=r5s-pg16; PORT=25470
IMG=postgres@sha256:a3b7f434b2dc57ce85a67e171163eb8ab1a1ebcb39d27484661f26b1dfbe30d6
[ ! -e "$O/$ID.jsonl" ] || { echo "$ID exists"; exit 1; }
docker run -d --rm --name $C --tmpfs /var/lib/postgresql/data -p 127.0.0.1:$PORT:5432 -e POSTGRES_USER=temporal -e POSTGRES_PASSWORD=temporal $IMG \
  -c max_connections=300 -c log_line_prefix='%m [%p] ' >/dev/null || exit 1
until docker exec $C pg_isready -h 127.0.0.1 -U temporal >/dev/null 2>&1; do sleep 0.2; done; sleep 0.5
T=TestScenario; [ $P = hist ] && T=TestHistoryShard
env "$@" R5S_ROOT=$W/$V R5S_PG=127.0.0.1:$PORT R5S_CONTAINER=$C R5S_OUT=$O/$ID.jsonl R5S_VERSION=$V R5S_SCENARIO=$S R5S_K=$K R5S_REP=$N \
  "$W/bin/$P-$V" -test.run "^$T\$" -test.v -test.timeout 90s > "$O/$ID.out" 2>&1; X=$?
docker logs $C > "$O/$ID.pg.log" 2>&1; docker stop -t 2 $C >/dev/null
echo "$(date -u +%FT%TZ) $ID exit=$X load=$(cut -d' ' -f1 /proc/loadavg)" | tee -a "$O/runs.txt"
while docker inspect $C >/dev/null 2>&1; do sleep 0.1; done
