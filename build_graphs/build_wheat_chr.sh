#! /bin/bash
set -euo pipefail

# ---
# Builds the de Bruijn graph (DBG) of one bread wheat chromosome in every cultivar
# of $ASSEMBLIES, one colour each, Chinese Spring (IWGSC CS RefSeq v2.1) first,
# and annotates the Chinese Spring copy with its GFF exons.
# Takes as input a chromosome [1-7][ABD].
# With --name, only prints the graph's name.
# Downloads into data/wheat/ the files it lacks, and checks the MD5 of the FASTA files and the GFF.
# The graph, wheat_chr<id>_k31_f1, is stored in ~/.vizitig/data as a SQLite database.
# The times of its steps, and the error if it fails, go to ~/.vizitig/data/.<graph>.log.
# ---

source "$(cd "$(dirname "$0")" && pwd)/common.sh"

# Colour, NCBI assembly, and MD5 of its genomic FASTA published by NCBI on 2026-10-01.
ASSEMBLIES=(
	"ChineseSpring GCF_018294505.1_IWGSC_CS_RefSeq_v2.1 13acbd8dfa42164e3143543918e8e6a3"
	"Paragon GCA_949126075.2_EI_Triticum_aestivum_paragon_v3 378bf5172c9d5b875579ded3f2084872"
	"Fielder GCA_907166925.1_wheat_cv_fielder_v1_assembly 17da80296f4257831777909261ea37d4"
)

NAME_ONLY=false
if [ "${1:-}" = --name ]; then
	NAME_ONLY=true
	shift
fi

if [ $# -ne 1 ]; then
	echo "Usage: $0 [--name] <id>   (1A to 7D)" >&2
	exit 1
fi

HERE="$(cd "$(dirname "$0")" && pwd)"
DATA="$HERE/../data/wheat"
GFF="$DATA/GCF_018294505.1_IWGSC_CS_RefSeq_v2.1_genomic.gff.gz"
GFF_MD5="7da4695a4c418a89ba76086aecce25fb"
N=${#ASSEMBLIES[@]}
ID="$1"

if ! [[ "$ID" =~ ^[1-7][ABD]$ ]]; then
	echo "$0: invalid chromosome '$ID' (1A to 7D)" >&2
	exit 1
fi
GRAPH="wheat_chr${ID}_k31_f1"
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

# NCBI directory of the assembly $1, e.g. GCF_018294505.1_IWGSC_CS_RefSeq_v2.1.
ncbi_url() {
	echo "https://ftp.ncbi.nlm.nih.gov/genomes/all/${1:0:3}/${1:4:3}/${1:7:3}/${1:10:3}/$1"
}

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

# MD5 of $1 currently published at $2.
published_md5() {
	curl -fsS "$2/md5checksums.txt" | awk -v f="./$(basename "$1")" '$2 == f { print $1 }'
}

# MD5 of the local file $1.
local_md5() {
	if command -v md5sum > /dev/null; then
		md5sum "$1" | cut -d' ' -f1
	else
		md5 -q "$1"
	fi
}

# Appends to $CHECKS the MD5s of $1 (local, pinned $3, published at $2); exits if they differ.
verify() {
	local got published
	echo "Checking $(basename "$1")..."
	got="$(local_md5 "$1")"
	published="$(published_md5 "$1" "$2")" || published=""
	CHECKS+="  $(basename "$1")"$'\n'"    local $got, pinned $3, published ${published:-unavailable}"$'\n'
	if [ "$got" != "$3" ] || { [ -n "$published" ] && [ "$got" != "$published" ]; }; then
		printf '%s' "$CHECKS" >&2
		echo "$0: MD5 mismatch for $(basename "$1")" >&2
		exit 1
	fi
}

# Accession of chromosome $ID in the assembly report $1: RefSeq for GCF_, GenBank for GCA_.
accession() {
	local column=5
	[[ "$(basename "$1")" == GCF_* ]] && column=7
	awk -F'\t' -v id="$ID" -v c=$column '$2 == "assembled-molecule" && $3 == id { print $c }' "$1"
}

mkdir -p "$DATA"
START=$SECONDS
read -r _ cs_asm _ <<< "${ASSEMBLIES[0]}"
CS_URL="$(ncbi_url "$cs_asm")"
fetch "$GFF" "$CS_URL"
for ((i = 0; i < N; i++)); do
	read -r colour asm md5 <<< "${ASSEMBLIES[i]}"
	fetch "$DATA/${asm}_genomic.fna.gz" "$(ncbi_url "$asm")"
	fetch "$DATA/${asm}_assembly_report.txt" "$(ncbi_url "$asm")"
done
record Download

STEP="MD5 check"
START=$SECONDS
CHECKS=""
verify "$GFF" "$CS_URL" "$GFF_MD5"
for ((i = 0; i < N; i++)); do
	read -r colour asm md5 <<< "${ASSEMBLIES[i]}"
	verify "$DATA/${asm}_genomic.fna.gz" "$(ncbi_url "$asm")" "$md5"
done
record "MD5 check"

STEP="extraction"
START=$SECONDS
for ((i = 0; i < N; i++)); do
	read -r colour asm md5 <<< "${ASSEMBLIES[i]}"
	acc="$(accession "$DATA/${asm}_assembly_report.txt")"
	if [ -z "$acc" ]; then
		echo "$0: no chromosome $ID in ${asm}_assembly_report.txt" >&2
		exit 1
	fi
	if [ $i -eq 0 ]; then
		CS_ACC="$acc"
		CS_COLOUR="$colour"
	fi
	out="$WORKDIR/fasta/$colour/$colour.fa"
	mkdir -p "$WORKDIR/fasta/$colour"
	(gzip -cd "$DATA/${asm}_genomic.fna.gz" || true) |
		awk -v name="$acc" '/^>/ { if (keep) exit; keep = (substr($1, 2) == name) } keep' > "${out:?}"
	if [ ! -s "$out" ]; then
		echo "$0: no record '$acc' in ${asm}_genomic.fna.gz" >&2
		exit 1
	fi
done

CHR_GFF="$WORKDIR/$CS_COLOUR.gff"
gzip -cd "$GFF" | awk -F'\t' -v acc="$CS_ACC" '$1 == acc' > "${CHR_GFF:?}"
if [ ! -s "$CHR_GFF" ]; then
	echo "$0: no line of $(basename "$GFF") is on $CS_ACC" >&2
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
"$VIZITIG" annotate "$GRAPH" --genome "$WORKDIR/fasta/$CS_COLOUR/$CS_COLOUR.fa" --metadata "$CHR_GFF" \
	--select_only exon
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
