#! /bin/bash
set -euo pipefail

# ---
# Builds the de Bruijn graph (DBG) of n SARS-CoV-2 genomes, one colour each: the
# Wuhan-Hu-1 reference, then the first n - 1 genomes of data/covid/genomes.tsv.gz,
# and annotates the reference with its GFF features (all but `region`).
# Takes as input n: 1 to 999999. Criteria for the genomes: data/covid/INFO.md.
# With --name, only prints the graph's name.
# Downloads into data/covid/ the files it lacks, and checks their MD5.
# The graph, covid_<n>g_k31_f1 with <n> padded to six digits, is stored in ~/.vizitig/data as a SQLite database.
# The times of its steps, and the error if it fails, go to ~/.vizitig/data/.<graph>.log.
# ---

source "$(cd "$(dirname "$0")" && pwd)/common.sh"

NAME_ONLY=false
if [ "${1:-}" = --name ]; then
	NAME_ONLY=true
	shift
fi

if [ $# -ne 1 ]; then
	echo "Usage: $0 [--name] <n>   (1 to 999999)" >&2
	exit 1
fi

HERE="$(cd "$(dirname "$0")" && pwd)"
CODE="$(cd "$HERE/.." && pwd)"
DATA="$CODE/data/covid"
REF="$DATA/GCF_009858895.2_ASM985889v3_genomic.fna.gz"
GFF="$DATA/GCF_009858895.2_ASM985889v3_genomic.gff.gz"
NCBI_URL="https://ftp.ncbi.nlm.nih.gov/genomes/all/GCF/009/858/895/GCF_009858895.2_ASM985889v3"
DEST="${VIZITIG_DIR:-$HOME/.vizitig}"
N="$1"

if ! [[ "$N" =~ ^[1-9][0-9]{0,5}$ ]]; then
	echo "$0: invalid number of genomes '$N' (1 to 999999)" >&2
	exit 1
fi
GRAPH="covid_$(printf '%06d' "$N")g_k31_f1"
if $NAME_ONLY; then
	echo "$GRAPH"
	exit 0
fi
if [ -e "$DEST/data/$GRAPH.db" ] || [ -e "$DEST/index/$GRAPH" ]; then
	echo "$0: $GRAPH already exists in $DEST" >&2
	exit 1
fi

LOG="$DEST/data/.$GRAPH.log"

WORKDIR="$(mktemp -d)"
STARTED="$(date '+%Y-%m-%d %H:%M:%S %Z')"
STEP="download and checks"
TIMES=""
exec 2> >(tee "${WORKDIR:?}/stderr" >&2)

# Writes $LOG: the run, the time of each step done, and the error if it failed.
finish() {
	local status=$?
	exec 2>&-
	mkdir -p "$DEST/data"
	{
		echo "Command:             $(basename "$0") $N"
		echo "Started:             $STARTED"
		echo "Cores:               $(sysctl -n hw.ncpu 2> /dev/null || nproc)"
		printf '%s' "$TIMES"
		if [ $status -eq 0 ]; then
			echo "Finished:            $(date '+%Y-%m-%d %H:%M:%S %Z')"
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

# Appends to $TIMES the time since $START, labelled $1, followed by $2 if given.
record() {
	TIMES+="$(printf '%-21s%s%s' "$1:" "$(duration $((SECONDS - START)))" "${2:+ $2}")"$'\n'
}

# MD5 of $1 published by NCBI on 2026-09-30.
pinned_md5() {
	case "$(basename "$1")" in
		GCF_009858895.2_ASM985889v3_genomic.fna.gz) echo 14ff5c407f3212526c08ff5a93d68e9c ;;
		GCF_009858895.2_ASM985889v3_genomic.gff.gz) echo 833349c5ec7d3c02a8de004bbfe9efab ;;
	esac
}

# MD5 of $1 currently published by NCBI.
published_md5() {
	curl -fsS "$NCBI_URL/md5checksums.txt" | awk -v f="./$(basename "$1")" '$2 == f { print $1 }'
}

# MD5 of the local file $1.
local_md5() {
	if command -v md5sum > /dev/null; then
		md5sum "$1" | cut -d' ' -f1
	else
		md5 -q "$1"
	fi
}

# Appends to $CHECKS the MD5s of $1 (local, pinned, published); exits if they differ.
verify() {
	local got pinned published
	echo "Checking $(basename "$1")..."
	got="$(local_md5 "$1")"
	pinned="$(pinned_md5 "$1")"
	published="$(published_md5 "$1")" || published=""
	CHECKS+="  $(basename "$1")"$'\n'"    local $got, pinned $pinned, published ${published:-unavailable}"$'\n'
	if [ "$got" != "$pinned" ] || { [ -n "$published" ] && [ "$got" != "$published" ]; }; then
		printf '%s' "$CHECKS" >&2
		echo "$0: MD5 mismatch for $(basename "$1")" >&2
		exit 1
	fi
}

mkdir -p "$DATA"
START=$SECONDS
fetch "$REF" "$NCBI_URL"
fetch "$GFF" "$NCBI_URL"
CHECKS=""
verify "$REF"
verify "$GFF"
(cd "$CODE" && "$VENV_PYTHON" build_graphs/fetch_covid_genomes.py $((N - 1)) "$WORKDIR/genomes.tsv")
record "Download and checks"

STEP="preparation"

# The reference, its annotation, and every genome in co_assemble/ for GGCAT.
mkdir -p "$WORKDIR/in/co_assemble"
gzip -cd "$REF" > "${WORKDIR:?}/NC_045512.2.fa"
gzip -cd "$GFF" | awk -F'\t' '$3 != "region"' > "${WORKDIR:?}/NC_045512.2.gff"
printf '%s\t%s\n' "$WORKDIR/NC_045512.2.fa" NC_045512.2 > "${WORKDIR:?}/manifest.tsv"
cat "$WORKDIR/genomes.tsv" >> "${WORKDIR:?}/manifest.tsv"
while IFS=$'\t' read -r file name; do
	ln -s "$file" "$WORKDIR/in/co_assemble/$name.fa"
done < "$WORKDIR/manifest.tsv"

# Built, coloured and annotated in $WORKDIR/vizitig, then moved to $DEST.
export VIZITIG_DIR="$WORKDIR/vizitig"
mkdir -p "$VIZITIG_DIR"
STEP="build"
START=$SECONDS
"$VIZITIG" create "$WORKDIR/in" -k 31 -f 1 -n uncoloured --edge-annotation
record Build

STEP="colouring"
START=$SECONDS
SHARDS=$(sysctl -n hw.ncpu 2> /dev/null || nproc)
SHARDS=$((SHARDS < N ? SHARDS : N))
(cd "$CODE" && "$VENV_PYTHON" -m utils.shard_color uncoloured --manifest "$WORKDIR/manifest.tsv" \
	--shards "$SHARDS" --workdir "$WORKDIR/shards" --out "$GRAPH")
SPLIT="$("$VENV_PYTHON" -c '
import json, sys
t = json.load(open(sys.argv[1]))
print(", ".join(f"{name} {int(t[k]) // 60}m {int(t[k]) % 60:02d}s" for name, k in
                [("colour", "colour_s"), ("register", "register_s"), ("copy", "copy_rows_s"), ("index", "index_s")]))
' "$WORKDIR/shards/timings.json")" || SPLIT="phase times unavailable"
rm -rf "${WORKDIR:?}/shards"
record Colouring "($SHARDS shards: $SPLIT)"

STEP="annotation"
START=$SECONDS
"$VIZITIG" annotate "$GRAPH" --genome "$WORKDIR/NC_045512.2.fa" --metadata "$WORKDIR/NC_045512.2.gff"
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

echo -e "\033[0;32mSuccessfully created, coloured and annotated DBG '$GRAPH'.\033[0m"
printf '%s' "$TIMES"
