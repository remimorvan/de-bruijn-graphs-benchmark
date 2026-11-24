#!/bin/bash
# usage: lbug_run.sh name relopts bufferMB file...
S=/private/tmp/claude-501/-Users-rmorvan-research-de-bruijn-graphs-benchmark-code/992fbf47-82bb-475f-adce-7ef4c9c5931a/scratchpad/review/e_scratch
C=/Users/rmorvan/research/de-bruijn-graphs-benchmark/code/dbs/covid_002048g_k31_f1_csv
L=/Users/rmorvan/research/de-bruijn-graphs-benchmark/code/tools/bin/lbug
cd "$S"
N=$1; OPTS=$2; D=$3; shift 3
rm -f "${S:?}/$N.lbug" "${S:?}/$N.lbug.wal"
{ printf 'CREATE NODE TABLE Unitigs (node INT PRIMARY KEY, sequence STRING);\nCREATE NODE TABLE Colours (id INT PRIMARY KEY, name STRING);\n'
  printf 'COPY Unitigs FROM "%s/nodes.csv" (header = true);\nCOPY Colours FROM "%s/color_names.csv" (header = true);\n' "$C" "$C"
  printf 'CREATE REL TABLE HasColour (FROM Unitigs TO Colours %s);\n' "$OPTS"
  for f in "$@"; do printf 'COPY HasColour FROM "%s" (header = true);\n' "$f"; done
  printf 'MATCH ()-[h:HasColour]->() RETURN count(*);\n'; } > "$N.cypher"
/usr/bin/time -l timeout 300 "$L" ${D:+-d $D} -m csv -s "$N.lbug" < "$N.cypher" > "$N.out" 2> "$N.time"
CLEAN=$(sed 's/\x1b\[[0-9;]*[A-Za-z]//g' "$N.out")
echo "$N: $(grep -a -o 'Error[^!]*' <<<"$CLEAN" | head -1) count=$(grep -a -A1 COUNT <<<"$CLEAN" | tail -1 | tr -cd '0-9') rss=$(grep -a 'maximum resident' "$N.time" | awk '{print int($1/1048576)}')MB t=$(grep -a ' real ' "$N.time" | awk '{print $1}')s size=$(du -sk "$N.lbug" | cut -f1)KB"
