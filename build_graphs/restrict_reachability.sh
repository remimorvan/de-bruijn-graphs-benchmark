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

HERE="$(cd "$(dirname "$0")" && pwd)"
BASENAME="$1"
SOURCE="$2"
MAXDIST="$3"

# All three are substituted into the SQL template: the name into a string
# literal, SOURCE and MAXDIST into bare expressions.
case "$BASENAME" in
	""|*[!A-Za-z0-9._-]*)
		echo "$0: invalid graph name '$BASENAME' (letters, digits, '.', '_', '-' only)" >&2
		exit 1 ;;
esac
case "$SOURCE" in
	""|*[!0-9]*)
		echo "$0: SOURCE must be a non-negative integer, got '$SOURCE'" >&2
		exit 1 ;;
esac
case "$MAXDIST" in
	""|*[!0-9]*)
		echo "$0: MAXDIST must be a non-negative integer, got '$MAXDIST'" >&2
		exit 1 ;;
esac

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
sed -e "s/:SOURCE/${SOURCE}/g" -e "s/:MAXDIST/${MAXDIST}/g" -e "s/:OUTNAME/${OUTNAME}/g" "$TEMPLATE" > "$TMP_SQL"

sqlite3 "$OUT_DB" < "$TMP_SQL"

rm -f "$TMP_SQL"
trap - ERR
echo -e "\033[0;32mSuccessfully created DBG '${OUTNAME}' (nodes reachable from ${SOURCE} within ${MAXDIST}).\033[0m"
