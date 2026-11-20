#!/bin/bash
# usage: run_lbug.sh file db left right block maxdepth
export PATH=/Users/rmorvan/research/de-bruijn-graphs-benchmark/code/tools/bin:$PATH
T=$(mktemp ./q.XXXX)
{ echo "CALL var_length_extend_max_depth=$6;"; sed -e "s/:LEFT/'$3'/g; s/:RIGHT/'$4'/g; s/:BLOCK/'$5'/g; s/:MAXDEPTH/$6/g" "$1"; } > "$T"
s=$(python3 -c 'import time;print(time.time())')
out=$(timeout ${TO:-120} lbug -r -m csv -s -b "$2" < "$T" 2>&1 | tr '\n' ' ' | cut -c1-300)
e=$(python3 -c 'import time;print(time.time())')
echo "$(basename $1) $3>$4 [$5]: out=[$out] $(python3 -c "print(round($e-$s,2))") s"
rm -f "${T:?}"
