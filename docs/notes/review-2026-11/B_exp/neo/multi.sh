#!/bin/bash
S=/private/tmp/claude-501/-Users-rmorvan-research-de-bruijn-graphs-benchmark-code/992fbf47-82bb-475f-adce-7ef4c9c5931a/scratchpad/review/B_exp/neo
C=/Users/rmorvan/research/de-bruijn-graphs-benchmark/code
cd "$C"
for db in covid_000256g_k31_f1 covid_002048g_k31_f1; do
  echo "##### $db"
  files=()
  for g in gp02 gp07 gp03; do for o in fwd swp; do for q in all v3 v4 gds gds_v4; do files+=("$S/multi/${q}_${g}_${o}.cypher"); done; done; done
  timeout 3000 tools/neo4j-venv/bin/python utils/neo4j_server.py "$S/../$db.neo4j" --heap 4g --pagecache 4g --work-parent "$S" -- "$S/run.sh" {uri} "${files[@]}" 2>&1 | grep -E "^===|elapsed|rc=" | paste - - - | sed 's#.*/multi/##'
  mkdir -p "$S/multi/$db"; mv "$S"/multi/*.out "$S/multi/$db/"
done
