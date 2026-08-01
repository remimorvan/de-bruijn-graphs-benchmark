#! /bin/bash
set -euo pipefail

# ---
# Takes an existing DBG already stored in ~/.vizitig/data and restricts it to
# the nodes reachable from <SOURCE> within <MAXDIST> edges (and the edges
# between them), writing the result as a new graph
# '<base_graph>_reach<SOURCE>d<MAXDIST>'. Useful for producing a smaller graph
# for benchmarking queries that don't scale to the full genome (e.g. path
# enumeration, bubble detection).
# ---

if [ $# -ne 3 ]; then
  echo "Usage: $0 <base_graph> <SOURCE> <MAXDIST>" >&2
  exit 1
fi

HERE=`dirname $0`
BASENAME="$1"
SOURCE="$2"
MAXDIST="$3"
OUTNAME="${BASENAME}_reach${SOURCE}d${MAXDIST}"

DATADIR=~/.vizitig/data
SRC_DB="$DATADIR/${BASENAME}.db"
OUT_DB="$DATADIR/${OUTNAME}.db"

if [ ! -f "$SRC_DB" ]; then
  echo "No such graph: $SRC_DB" >&2
  exit 1
fi
if [ -f "$OUT_DB" ]; then
  echo "Graph already exists: $OUT_DB" >&2
  exit 1
fi

cleanup_on_error() {
  echo "Failed -- removing incomplete graph '$OUT_DB'" >&2
  rm -f "$OUT_DB"
}
trap cleanup_on_error ERR

cp "$SRC_DB" "$OUT_DB"

TEMPLATE="$HERE/templates/restrict_reachable.sql"
TMP_SQL="$(mktemp)"
sed -e "s/<SOURCE>/${SOURCE}/g" -e "s/<MAXDIST>/${MAXDIST}/g" -e "s/<OUTNAME>/${OUTNAME}/g" "$TEMPLATE" > "$TMP_SQL"

sqlite3 "$OUT_DB" < "$TMP_SQL"

rm -f "$TMP_SQL"
trap - ERR
echo -e "\033[0;32mSuccessfully created DBG '${OUTNAME}' (nodes reachable from ${SOURCE} within ${MAXDIST}).\033[0m"
