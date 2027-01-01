#!/bin/bash
# usage: patches.sh WORKTREES_DIR OUT_DIR. Same programs and scenarios for main, #11730, #13763 and both, interleaved and serial.
H=$(cd "$(dirname "$0")" && pwd); r() { "$H/run.sh" "$W" "$O" "$@"; }; W=$1; O=$2
for i in $(seq 1 10); do
  for v in main 11730 13763 both; do
    r r5s $v E 4 $i
    if [ $i -le 5 ]; then [ $v = main ] || r hist $v E 4 $i; [ $v = main ] || r r5s $v E2 20 $i; fi
    if [ $i -le 3 ]; then [ $v = main ] || r r5s $v A 1 $i; fi
  done
done
