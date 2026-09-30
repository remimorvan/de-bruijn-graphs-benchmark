#! /bin/bash
set -euo pipefail

# ---
# Builds the de Bruijn graph (DBG) of one human chromosome from data/human/: its
# copy in GRCh38 (no alt analysis set) and in each haplotype of HG002, one colour
# each, then annotates the GRCh38 copy with its GFF gene and exon lines.
# HG002 has chrX in its maternal haplotype only, and chrY in its paternal one only.
# Takes as input the chromosome: 1 to 22, X or Y.
# The graph, human_chr<id>_k31_f1, is stored in ~/.vizitig/data as a SQLite database.
# ---

if [ $# -ne 1 ]; then
	echo "Usage: $0 <id>   (1 to 22, X or Y)" >&2
	exit 1
fi

HERE="$(cd "$(dirname "$0")" && pwd)"
DATA="$HERE/../data/human"
REF="$DATA/GCA_000001405.15_GRCh38_no_alt_analysis_set.fna.gz"
GFF="$DATA/GCA_000001405.15_GRCh38_full_analysis_set.refseq_annotation.gff.gz"
PAT="$DATA/hg002v1.1.pat.PanSN.fa.gz"
MAT="$DATA/hg002v1.1.mat_MT.PanSN.fa.gz"
ID="$1"

case "$ID" in
	[1-9]|1[0-9]|2[0-2]|X|Y) ;;
	*)
		echo "$0: invalid chromosome '$ID' (1 to 22, X or Y)" >&2
		exit 1 ;;
esac
CHR="chr${ID}"
GRAPH="human_${CHR}_k31_f1"

WORKDIR="$(mktemp -d)"
trap 'rm -rf "$WORKDIR"' EXIT

# Writes the record named $2 of the gzipped FASTA $1 to $WORKDIR/fasta/$3/$3.fa.
extract() {
	local out="$WORKDIR/fasta/$3/$3.fa"
	mkdir -p "$WORKDIR/fasta/$3"
	gzip -cd "$1" | awk -v name="$2" '/^>/ { keep = (substr($1, 2) == name) } keep' > "$out"
	if [ ! -s "$out" ]; then
		echo "$0: no record '$2' in $1" >&2
		exit 1
	fi
}

extract "$REF" "$CHR" GRCh38
if [ "$ID" != X ]; then
	extract "$PAT" "HG002#1#$CHR" HG002_pat
fi
if [ "$ID" != Y ]; then
	extract "$MAT" "HG002#2#$CHR" HG002_mat
fi

CHR_GFF="$WORKDIR/GRCh38_$CHR.gff"
gzip -cd "$GFF" | awk -F'\t' -v chr="$CHR" '$1 == chr' > "$CHR_GFF"
if [ ! -s "$CHR_GFF" ]; then
	echo "$0: no line of $GFF is on $CHR" >&2
	exit 1
fi

cd "$WORKDIR/fasta"
vizitig create . -k 31 -f 1 -n "$GRAPH" --edge-annotation

vizitig annotate "$GRAPH" --genome "$WORKDIR/fasta/GRCh38/GRCh38.fa" --metadata "$CHR_GFF" \
	--select_only gene --select_only exon

echo -e "\033[0;32mSuccessfully created and annotated DBG '$GRAPH'.\033[0m"
