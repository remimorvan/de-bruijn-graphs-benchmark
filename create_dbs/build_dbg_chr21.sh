#! /bin/bash
set -euo pipefail

# ---
# Builds the de Bruijn graph (DBG) of the 21-th human chromosone
# from the fasta files in the data folder.
# This is done using vizitig/networkdisk, and the resulting graph is stored in ~/.vizitig/data
# as a SQLite database.
# ---

HERE=`dirname $0`
cd $HERE/../data
TMPDIR="$(mktemp -d)"
tar -xzf chr21.tgz --directory $TMPDIR/
cd $TMPDIR/chr21


for f in *.fa; do
  dir="${f%.fa}"
  mkdir -p -- "$dir"
  mv -- "$f" "$dir/"
done

vizitig create . -k 31 -f 1 -n chr21_k31_f1

rm -r $TMPDIR
echo -e "\033[0;32mSuccessfully created DBG 'chr21_k31_f1'.\033[0m"