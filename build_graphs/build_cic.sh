#! /bin/bash
set -euo pipefail

# ---
# Builds the de Bruijn graph (DBG) of the CIC gene from data/cic/cic.fa.tgz.
# This is done using vizitig/networkdisk, and the resulting graph is stored in ~/.vizitig/data
# as a SQLite database.
# With --name, only prints the graph's name.
# ---

source "$(cd "$(dirname "$0")" && pwd)/common.sh"

GRAPH=cic_k31_f1
if [ "$*" = --name ]; then
	echo "$GRAPH"
	exit 0
elif [ $# -ne 0 ]; then
	echo "Usage: $0 [--name]" >&2
	exit 1
fi

HERE="$(cd "$(dirname "$0")" && pwd)"
DEST="${VIZITIG_DIR:-$HOME/.vizitig}"
if [ -e "$DEST/data/$GRAPH.db" ] || [ -e "$DEST/index/$GRAPH" ]; then
	echo "$0: $GRAPH already exists in $DEST" >&2
	exit 1
fi
WORKDIR="$(mktemp -d)"
trap 'rm -rf "${WORKDIR:?}"' EXIT
mkdir -p "$WORKDIR/in"
tar -xzf "$HERE/../data/cic/cic.fa.tgz" --directory "$WORKDIR/in"
export VIZITIG_DIR="$WORKDIR/vizitig"
mkdir -p "$VIZITIG_DIR"
cd "$WORKDIR/in"

"$VIZITIG" create . -k 31 -f 1 -n "$GRAPH" --edge-annotation
compact_graph "$GRAPH" || true

mkdir -p "$DEST/data" "$DEST/index"
mv "${VIZITIG_DIR:?}/index/${GRAPH:?}" "${DEST:?}/index/"
mv "${VIZITIG_DIR:?}/data/${GRAPH:?}.db" "${DEST:?}/data/"

echo -e "\033[0;32mSuccessfully created DBG '$GRAPH'.\033[0m"