#!/bin/bash
# usage: virt_batch.sh port maxdepth timeout files... ; instances in $INST
ISQL=/Users/rmorvan/research/de-bruijn-graphs-benchmark/code/tools/virtuoso/bin/isql
port=$1; md=$2; to=$3; shift 3
while read -r L R B; do for f in "$@"; do
 q=$(sed -e "s/:LEFT/Gene(gene-GU280_$L)/g; s/:RIGHT/Gene(gene-GU280_$R)/g; s/:BLOCK/$B/g; s/:MAXDEPTH/$md/g" "$f")
 s=$(python3 -c 'import time;print(time.time())')
 out=$(printf '%s\n' "$q" | timeout $to $ISQL $port dba dba BANNER=OFF VERBOSE=OFF PROMPT=OFF ECHO=OFF ERRORS=STDOUT 2>&1 | tr '\n' ' ' | cut -c1-200)
 e=$(python3 -c 'import time;print(time.time())')
 echo "$(basename $f) $L>$R [$B]: [$out] $(python3 -c "print(round($e-$s,2))") s"
done; done < "$INST"
