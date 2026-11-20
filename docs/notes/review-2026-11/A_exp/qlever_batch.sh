#!/bin/bash
# usage: qlever_batch.sh port token queryfile maxdepth timeout_s ; instances on inst file $INST
while read -r L R B; do
 q=$(sed -e "s/:LEFT/'Gene(gene-GU280_$L)'/g; s/:RIGHT/'Gene(gene-GU280_$R)'/g; s/:BLOCK/'$B'/g; s/:MAXDEPTH/$4/g" "$3")
 s=$(python3 -c 'import time;print(time.time())')
 out=$(printf '%s' "$q" | curl -sS --max-time $(( $5 + 10 )) -H "Accept: text/csv" -H "Authorization: Bearer $2" --data-urlencode query@- --data-urlencode "timeout=${5}s" "http://localhost:$1/" 2>&1 | tr '\n' ' ' | cut -c1-200)
 e=$(python3 -c 'import time;print(time.time())')
 echo "$L>$R [$B]: [$out] $(python3 -c "print(round($e-$s,2))") s"
done < "$INST"
