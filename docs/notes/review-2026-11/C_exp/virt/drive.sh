#!/bin/bash
port=$1; shift; ISQL=/Users/rmorvan/research/de-bruijn-graphs-benchmark/code/tools/virtuoso/bin/isql
for f in "$@"; do
  s=$(python3 -c 'import time;print(time.time())')
  out=$($ISQL 127.0.0.1:$port dba dba BANNER=OFF VERBOSE=OFF PROMPT=OFF ECHO=OFF ERRORS=STDOUT < $f)
  e=$(python3 -c 'import time;print(time.time())')
  echo "$(basename $f) $(python3 -c "print(round($e-$s,2))")s rows=$(echo "$out" | grep -c dbgbench) sha=$(echo "$out" | grep dbgbench | tr -s ' ' | sort | shasum | cut -c1-10) $(echo "$out" | grep -m1 -i error)"
done
