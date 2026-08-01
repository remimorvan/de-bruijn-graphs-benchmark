#! /bin/bash
set -euo pipefail

# ---
# Builds the de Bruijn graph (DBG) of the 21-th human chromosone
# from the fasta files in the data folder, then annotates it with the
# Ensembl GFF in data/.
# This is done using vizitig/networkdisk, and the resulting graph is stored in ~/.vizitig/data
# as a SQLite database.
# ---

HERE="$(cd "$(dirname "$0")" && pwd)"
DATA="$HERE/../data"
GRAPH="chr21_k31_f1"
# The GFF's coordinates are on the maternal haplotype (its source column says
# hg002v1.1.mat), so that is the reference the annotations are read against.
REFNAME="chr21_MATERNAL"
GFF="$DATA/chr21.genes.gff"

# Fail before the (slow) build rather than after it.
if [ ! -f "$GFF" ]; then
  echo "Missing annotation file: $GFF" >&2
  exit 1
fi

TMPDIR="$(mktemp -d)"
trap 'rm -rf "$TMPDIR"' EXIT

tar -xzf "$DATA/chr21.tgz" --directory "$TMPDIR/"
cd "$TMPDIR/chr21"

for f in *.fa; do
  dir="${f%.fa}"
  mkdir -p -- "$dir"
  mv -- "$f" "$dir/"
done

REF_FA="$TMPDIR/chr21/$REFNAME/$REFNAME.fa"

# vizitig matches each annotation to a sequence by comparing the GFF's first
# column against the FASTA header (up to the first space or colon). A mismatch
# is NOT an error there: every annotation is silently skipped and the graph
# ends up with nothing on it, so check it up front.
FA_KEY="$(head -1 "$REF_FA" | sed 's/^>//' | cut -d' ' -f1 | cut -d: -f1)"
if ! awk -F'\t' '!/^#/ && NF>=9 {print $1}' "$GFF" | sort -u | grep -qx "$FA_KEY"; then
  echo "Chromosome name mismatch: $REF_FA is called '$FA_KEY', but $GFF uses:" >&2
  awk -F'\t' '!/^#/ && NF>=9 {print "  " $1}' "$GFF" | sort -u >&2
  echo "Annotation would silently match nothing. Aborting." >&2
  exit 1
fi

vizitig create . -k 31 -f 1 -n "$GRAPH" --edge-annotation

vizitig annotate "$GRAPH" --genome "$REF_FA" --metadata "$GFF"

echo -e "\033[0;32mSuccessfully created and annotated DBG '$GRAPH'.\033[0m"
