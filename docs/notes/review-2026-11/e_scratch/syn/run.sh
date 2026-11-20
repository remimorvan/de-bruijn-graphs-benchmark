#!/bin/bash
# usage: run.sh name bufferMB stage   (stage: states | to | to_fwd)
cd "$(dirname "$0")"
L=/Users/rmorvan/research/de-bruijn-graphs-benchmark/code/tools/bin/lbug
N=$1; D=$2; ST=$3
rm -f "./$N.lbug" "./$N.lbug.wal"
{ echo 'CREATE NODE TABLE States (id INT64 PRIMARY KEY, node INT, sign INT8);'
  case $ST in
    to) echo 'CREATE REL TABLE To (FROM States TO States, weight INT);' ;;
    to_fwd) echo "CREATE REL TABLE To (FROM States TO States, weight INT) WITH (storage_direction='fwd');" ;;
  esac
  echo 'COPY States FROM "states.csv" (header = true);'
  [ "$ST" = states ] || echo 'COPY To FROM "to.csv" (header = true);'
  echo 'MATCH (s:States) RETURN count(*);'; } > "$N.cypher"
/usr/bin/time -l timeout 600 "$L" ${D:+-d $D} -m csv -s "$N.lbug" < "$N.cypher" > "$N.out" 2> "$N.time"
CLEAN=$(sed 's/\x1b\[[0-9;]*[A-Za-z]//g' "$N.out")
echo "$N: $(grep -a -o 'Error[^!]*' <<<"$CLEAN" | head -1) rss=$(grep -a 'maximum resident' "$N.time" | awk '{print int($1/1048576)}')MB size=$(du -sk "$N.lbug" | cut -f1)KB"
rm -f "./$N.lbug" "./$N.lbug.wal"
