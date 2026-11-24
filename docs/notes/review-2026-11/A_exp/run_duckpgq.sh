#!/bin/bash
# usage: run_duckpgq.sh file db left right block
export PATH=/Users/rmorvan/research/de-bruijn-graphs-benchmark/code/tools/bin:$PATH
DIR=/Users/rmorvan/research/de-bruijn-graphs-benchmark/code/tools/duckpgq-9c11bc192a
LOAD="SET extension_directories=['$DIR']; LOAD duckpgq; SET active_grammar_extensions = ['duckpgq'];"
T=$(mktemp ./q.XXXX)
sed -e "s/:LEFT/'$3'/g; s/:RIGHT/'$4'/g; s/:BLOCK/'$5'/g" "$1" > "$T"
s=$(python3 -c 'import time;print(time.time())')
out=$(timeout ${TO:-300} duckdb-2.0 -no-agent -cmd "$LOAD" -readonly -csv -noheader "$2" < "$T" 2>&1 | tr '\n' ' ')
e=$(python3 -c 'import time;print(time.time())')
echo "$(basename $1) $3>$4 [$5]: out=[$out] $(python3 -c "print(round($e-$s,2))") s"
rm -f "${T:?}"
