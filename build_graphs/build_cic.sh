#! /bin/bash
set -euo pipefail

# ---
# Builds the de Bruijn graph (DBG) of the CIC gene from the fasta files in the data folder.
# This is done using vizitig/networkdisk, and the resulting graph is stored in ~/.vizitig/data
# as a SQLite database.
# ---

HERE=`dirname $0`
cd $HERE/../data
TMPDIR="$(mktemp -d)"
cp -a cic/. $TMPDIR
cd $TMPDIR

for f in *.fa; do
  dir="${f%.fa}"
  mkdir -p -- "$dir"
  mv -- "$f" "$dir/"
done

vizitig create . -k 31 -f 1 -n cic_k31_f1 --edge-annotation

rm -r $TMPDIR
echo -e "\033[0;32mSuccessfully created DBG 'cic_k31_f1'.\033[0m"