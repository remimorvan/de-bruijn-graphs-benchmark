#! /bin/bash
set -euo pipefail

# ---
# Builds the de Bruijn graph (DBG) of the CIC gene from data/cic/cic.fa.tgz.
# This is done using vizitig/networkdisk, and the resulting graph is stored in ~/.vizitig/data
# as a SQLite database.
# ---

source "$(cd "$(dirname "$0")" && pwd)/common.sh"

HERE="$(cd "$(dirname "$0")" && pwd)"
WORKDIR="$(mktemp -d)"
trap 'rm -rf "$WORKDIR"' EXIT
tar -xzf "$HERE/../data/cic/cic.fa.tgz" --directory "$WORKDIR"
cd "$WORKDIR"

"$VIZITIG" create . -k 31 -f 1 -n cic_k31_f1 --edge-annotation
compact_graph cic_k31_f1 || true

echo -e "\033[0;32mSuccessfully created DBG 'cic_k31_f1'.\033[0m"