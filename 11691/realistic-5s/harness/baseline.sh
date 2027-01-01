#!/bin/bash
# usage: baseline.sh WORKTREES_DIR OUT_DIR. Every run is serial; the kinds are interleaved so that drift over time cannot favour one.
H=$(cd "$(dirname "$0")" && pwd); r() { "$H/run.sh" "$W" "$O" "$@"; }; W=$1; O=$2
for i in $(seq 1 10); do
  r r5s main A 1 $i; r r5s main E 4 $i; r hist main E 4 $i; r r5s main E2 20 $i; r plain main E2 20 $i R5S_PROXY=0
  if [ $i -le 5 ]; then r r5s main E 2 $i; fi
  if [ $i -le 3 ]; then
    r r5s main B 4 $i; r r5s main C 4 $i; r r5s main D 1 $i; r r5s main D 4 $i; r r5s main N1 4 $i; r r5s main N2 20 $i
    r hist main B 4 $i; r hist main C 4 $i; r hist main N1 4 $i
  fi
done
