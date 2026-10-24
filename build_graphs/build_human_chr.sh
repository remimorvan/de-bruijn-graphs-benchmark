#! /bin/bash
set -euo pipefail

# ---
# Builds the de Bruijn graph (DBG) of one human chromosome from data/human/: its
# copy in GRCh38 (no alt analysis set) and in each haplotype of HG002, one colour
# each, then annotates the GRCh38 copy with its GFF gene and exon lines.
# HG002 has chrX in its maternal haplotype only, and chrY in its paternal one only.
# Takes as input the chromosome: 1 to 22, X or Y.
# With --name, only prints the graph's name.
# Downloads into data/human/ the files it lacks, and checks their MD5.
# The graph, human_chr<id>_k31_f1 with <id> padded to two digits, is stored in ~/.vizitig/data as a SQLite database.
# The times of its steps, and the error if it fails, go to ~/.vizitig/data/.<graph>.log.
# ---

source "$(cd "$(dirname "$0")" && pwd)/common.sh"

NAME_ONLY=false
if [ "${1:-}" = --name ]; then
	NAME_ONLY=true
	shift
fi

if [ $# -ne 1 ]; then
	echo "Usage: $0 [--name] <id>   (1 to 22, X or Y)" >&2
	exit 1
fi

HERE="$(cd "$(dirname "$0")" && pwd)"
DATA="$HERE/../data/human"
REF="$DATA/GCA_000001405.15_GRCh38_no_alt_analysis_set.fna.gz"
GFF="$DATA/GCA_000001405.15_GRCh38_full_analysis_set.refseq_annotation.gff.gz"
PAT="$DATA/hg002v1.1.pat.PanSN.fa.gz"
MAT="$DATA/hg002v1.1.mat_MT.PanSN.fa.gz"
NCBI_URL="https://ftp.ncbi.nlm.nih.gov/genomes/all/GCA/000/001/405/GCA_000001405.15_GRCh38/seqs_for_alignment_pipelines.ucsc_ids"
HPRC_URL="https://human-pangenomics.s3.amazonaws.com/working/HPRC_PLUS/HG002/assemblies/Q100/pansn"
ID="$1"

case "$ID" in
	[1-9]|1[0-9]|2[0-2]|X|Y) ;;
	*)
		echo "$0: invalid chromosome '$ID' (1 to 22, X or Y)" >&2
		exit 1 ;;
esac
CHR="chr${ID}"
case "$ID" in
	[1-9]) GRAPH="human_chr0${ID}_k31_f1" ;;
	*) GRAPH="human_${CHR}_k31_f1" ;;
esac
if $NAME_ONLY; then
	echo "$GRAPH"
	exit 0
fi

DEST="${VIZITIG_DIR:-$HOME/.vizitig}"
LOG="$DEST/data/.$GRAPH.log"
if [ -e "$DEST/data/$GRAPH.db" ] || [ -e "$DEST/index/$GRAPH" ]; then
	echo "$0: $GRAPH already exists in $DEST" >&2
	exit 1
fi

WORKDIR="$(mktemp -d)"
STARTED="$(date '+%Y-%m-%d %H:%M:%S %Z')"
STEP="download"
TIMES=""
exec 2> >(tee "${WORKDIR:?}/stderr" >&2)

# Writes $LOG: the run, the time of each step done, and the error if it failed.
finish() {
	local status=$?
	exec 2>&-
	mkdir -p "$DEST/data"
	{
		echo "Command:    $(basename "$0") $ID"
		echo "Started:    $STARTED"
		echo "Cores:      $(sysctl -n hw.ncpu 2> /dev/null || nproc)"
		printf '%s' "$TIMES"
		if [ $status -eq 0 ]; then
			echo "Finished:   $(date '+%Y-%m-%d %H:%M:%S %Z')"
		else
			sleep 1
			echo "Failed during $STEP (exit code $status):"
			tail -n 20 "$WORKDIR/stderr"
		fi
	} > "${LOG:?}"
	rm -rf "${WORKDIR:?}"
}
trap finish EXIT

# Downloads $2/$(basename $1) to $1, unless $1 exists.
fetch() {
	if [ ! -e "$1" ]; then
		echo "Downloading $(basename "$1")..."
		aria2c -x 8 -s 8 -k 20M --file-allocation=none --allow-overwrite=true --auto-file-renaming=false \
			--max-tries=20 --retry-wait=10 \
			--console-log-level=warn --summary-interval=0 \
			-d "$(dirname "$1")" -o "$(basename "$1").part" "$2/$(basename "$1")"
		mv "${1:?}.part" "${1:?}"
	fi
}

# Prints $1 seconds as minutes and seconds.
duration() {
	printf '%dm %02ds' $(($1 / 60)) $(($1 % 60))
}

# Appends to $TIMES the time since $START, labelled $1.
record() {
	TIMES+="$(printf '%-12s%s' "$1:" "$(duration $((SECONDS - START)))")"$'\n'
}

# MD5 of $1 published by NCBI or HPRC on 2026-09-30.
pinned_md5() {
	case "$(basename "$1")" in
		GCA_000001405.15_GRCh38_no_alt_analysis_set.fna.gz) echo a08035b6a6e31780e96a34008ff21bd6 ;;
		GCA_000001405.15_GRCh38_full_analysis_set.refseq_annotation.gff.gz) echo 8040179e5dd14687fc2a81b1361a58dc ;;
		hg002v1.1.pat.PanSN.fa.gz) echo 6c1e01bd72fa38186b0db46d20595f66 ;;
		hg002v1.1.mat_MT.PanSN.fa.gz) echo 5cc5e57aee2c01fbed49cff254792cf6 ;;
	esac
}

# MD5 of $1 currently published at $2.
published_md5() {
	local name
	name="$(basename "$1")"
	if [ "$2" = "$NCBI_URL" ]; then
		curl -fsS "$2/md5checksums.txt" | awk -v f="./$name" '$2 == f { print $1 }'
	else
		curl -fsS "$2/$name.md5" | awk -v f="$name" '$2 == f { print $1 }'
	fi
}

# MD5 of the local file $1.
local_md5() {
	if command -v md5sum > /dev/null; then
		md5sum "$1" | cut -d' ' -f1
	else
		md5 -q "$1"
	fi
}

# Appends to $CHECKS the MD5s of $1 (local, pinned, published at $2); exits if they differ.
verify() {
	local got pinned published
	echo "Checking $(basename "$1")..."
	got="$(local_md5 "$1")"
	pinned="$(pinned_md5 "$1")"
	published="$(published_md5 "$1" "$2")" || published=""
	CHECKS+="  $(basename "$1")"$'\n'"    local $got, pinned $pinned, published ${published:-unavailable}"$'\n'
	if [ "$got" != "$pinned" ] || { [ -n "$published" ] && [ "$got" != "$published" ]; }; then
		printf '%s' "$CHECKS" >&2
		echo "$0: MD5 mismatch for $(basename "$1")" >&2
		exit 1
	fi
}

# The files this chromosome needs, each followed by its source.
NEEDED=("$REF" "$NCBI_URL" "$GFF" "$NCBI_URL")
if [ "$ID" != X ]; then
	NEEDED+=("$PAT" "$HPRC_URL")
fi
if [ "$ID" != Y ]; then
	NEEDED+=("$MAT" "$HPRC_URL")
fi

START=$SECONDS
for ((i = 0; i < ${#NEEDED[@]}; i += 2)); do
	fetch "${NEEDED[i]}" "${NEEDED[i + 1]}"
done
record Download

STEP="MD5 check"
CHECKS=""
for ((i = 0; i < ${#NEEDED[@]}; i += 2)); do
	verify "${NEEDED[i]}" "${NEEDED[i + 1]}"
done

# Writes the record named $2 of the gzipped FASTA $1 to $WORKDIR/fasta/$3/$3.fa.
extract() {
	local out="$WORKDIR/fasta/$3/$3.fa"
	mkdir -p "$WORKDIR/fasta/$3"
	gzip -cd "$1" | awk -v name="$2" '/^>/ { keep = (substr($1, 2) == name) } keep' > "${out:?}"
	if [ ! -s "$out" ]; then
		echo "$0: no record '$2' in $1" >&2
		exit 1
	fi
}

STEP="extraction"
START=$SECONDS
extract "$REF" "$CHR" GRCh38
if [ "$ID" != X ]; then
	extract "$PAT" "HG002#1#$CHR" HG002_pat
fi
if [ "$ID" != Y ]; then
	extract "$MAT" "HG002#2#$CHR" HG002_mat
fi

CHR_GFF="$WORKDIR/GRCh38_$CHR.gff"
gzip -cd "$GFF" | awk -F'\t' -v chr="$CHR" '$1 == chr' > "${CHR_GFF:?}"
if [ ! -s "$CHR_GFF" ]; then
	echo "$0: no line of $GFF is on $CHR" >&2
	exit 1
fi
record Extraction

export VIZITIG_DIR="$WORKDIR/vizitig"
mkdir -p "$VIZITIG_DIR"
cd "$WORKDIR/fasta"
STEP="build"
START=$SECONDS
"$VIZITIG" create . -k 31 -f 1 -n "$GRAPH" --edge-annotation
record Build

STEP="annotation"
START=$SECONDS
"$VIZITIG" annotate "$GRAPH" --genome "$WORKDIR/fasta/GRCh38/GRCh38.fa" --metadata "$CHR_GFF" \
	--select_only gene --select_only exon
record Annotation

STEP="compaction"
START=$SECONDS
if compact_graph "$GRAPH"; then
	record Compaction
else
	record "Compaction FAILED (kept uncompacted)"
fi

STEP="move into $DEST"
mkdir -p "$DEST/data" "$DEST/index"
mv "${VIZITIG_DIR:?}/index/${GRAPH:?}" "${DEST:?}/index/"
mv "${VIZITIG_DIR:?}/data/${GRAPH:?}.db" "${DEST:?}/data/"

echo -e "\033[0;32mSuccessfully created and annotated DBG '$GRAPH'.\033[0m"
printf '%s' "$TIMES"
