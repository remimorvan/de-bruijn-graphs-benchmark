#!/bin/bash
S=/private/tmp/claude-501/-Users-rmorvan-research-de-bruijn-graphs-benchmark-code/992fbf47-82bb-475f-adce-7ef4c9c5931a/scratchpad/review/e_scratch
L=/Users/rmorvan/research/de-bruijn-graphs-benchmark/code/tools/bin/lbug
cd "$S"; N=$1; D=$2
rm -f "./$N.lbug" "./$N.lbug.wal"
printf 'CREATE NODE TABLE Unitigs (node INT PRIMARY KEY, sequence STRING, colours INT32[]);\nCOPY Unitigs FROM "%s/unitigs_list.csv" (header = true);\nMATCH (u:Unitigs) RETURN sum(size(u.colours));\n' "$S" > "$N.cypher"
/usr/bin/time -l timeout 300 "$L" ${D:+-d $D} -m csv -s "$N.lbug" < "$N.cypher" > "$N.out" 2> "$N.time"
CLEAN=$(sed 's/\x1b\[[0-9;]*[A-Za-z]//g' "$N.out")
echo "$N: $(grep -a -o 'Error[^!]*' <<<"$CLEAN" | head -1) sum=$(tail -1 <<<"$CLEAN" | tr -cd '0-9') rss=$(grep -a 'maximum resident' "$N.time" | awk '{print int($1/1048576)}')MB size=$(du -sk "$N.lbug" | cut -f1)KB"
