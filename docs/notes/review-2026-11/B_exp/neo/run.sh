#!/bin/bash
# usage: run.sh URI file...
export JAVA_HOME=/Users/rmorvan/research/de-bruijn-graphs-benchmark/code/tools/java
URI=$1; shift
for f in "$@"; do
  echo "=== $f"; s=$(python3 -c 'import time;print(time.time())')
  timeout 300 /Users/rmorvan/research/de-bruijn-graphs-benchmark/code/tools/bin/cypher-shell -a "$URI" --format verbose -f "$f" > "$f.out" 2>&1; echo "rc=$?"
  python3 -c "import time;print('elapsed', round(time.time()-$s,2))"
  wc -l < "$f.out"
done
