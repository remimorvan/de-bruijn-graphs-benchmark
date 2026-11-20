#!/bin/bash
# usage: ref_duckdb.sh db ; instances "L R B" on stdin
export PATH=/Users/rmorvan/research/de-bruijn-graphs-benchmark/code/tools/bin:$PATH
Q=/Users/rmorvan/research/de-bruijn-graphs-benchmark/code/queries/reachability_between_annotations/reachability_between_annotations_20.duckdb.sql
while read -r L R B; do
 out=$(sed -e "s/:LEFT/'Gene(gene-GU280_$L)'/g; s/:RIGHT/'Gene(gene-GU280_$R)'/g; s/:BLOCK/'$B'/g" $Q | duckdb-2.0 -no-agent -readonly -csv -noheader "$1" 2>&1 | tr '\n' ' ')
 echo "duckdb20 $L>$R [$B]: $out"
done
