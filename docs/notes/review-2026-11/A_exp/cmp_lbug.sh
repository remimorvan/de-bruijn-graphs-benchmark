#!/bin/bash
# usage: cmp_lbug.sh db maxdepth files... ; reads instances "L R B" from stdin
db=$1; md=$2; shift 2
while read -r L R B; do for f in "$@"; do TO=${TO:-60} ./run_lbug.sh $f $db "Gene(gene-GU280_$L)" "Gene(gene-GU280_$R)" $B $md; done; done
