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
WORKDIR="$(mktemp -d)"
trap 'rm -rf "$WORKDIR"' EXIT
tar -xzf "$HERE/../data/cic/cic.fa.tgz" --directory "$WORKDIR"
cd "$WORKDIR"

"$VIZITIG" create . -k 31 -f 1 -n "$GRAPH" --edge-annotation
compact_graph "$GRAPH" || true

echo -e "\033[0;32mSuccessfully created DBG '$GRAPH'.\033[0m"