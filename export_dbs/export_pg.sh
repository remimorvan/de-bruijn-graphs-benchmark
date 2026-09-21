#! /bin/bash
set -euo pipefail

# ---
# Converts a DBG stored as CSVs into a property graph.
# Takes as input the name of the DBG.
# ---

if [ $# -ne 2 ]; then
	echo "Usage: $0 <db_name> <color_sequence_path>" >&2
	exit 1
fi

HERE="$(cd "$(dirname "$0")" && pwd)"
DBNAME="$1"
case "$DBNAME" in
	""|*[!A-Za-z0-9._-]*)
		echo "$0: invalid graph name '$DBNAME' (letters, digits, '.', '_', '-' only)" >&2
		exit 1 ;;
esac

COLOR_SEQUENCE_PATH="$2"
TEMPLATE="$HERE/templates/csv_to_pg.cypher"
TMP_CYPHER=`mktemp`
TMP_CYPHER2=`mktemp`
COLORSEQUENCE=`cat "$COLOR_SEQUENCE_PATH"`

# Replace all occurrences of NAME with the given argument
sed "s/<DBNAME>/${DBNAME}/g" "$TEMPLATE" > "$TMP_CYPHER"
sed "s/<COLORSEQUENCE>/${COLORSEQUENCE}/g" "$TMP_CYPHER" > "$TMP_CYPHER2"

# Move to dir
cd ~/.vizitig/data
lbug "$1.lbug" < "$TMP_CYPHER2" 1> /dev/null

# Cleaning
rm -f "$TMP_CYPHER" "$TMP_CYPHER2"