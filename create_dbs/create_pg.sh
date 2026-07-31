#! /bin/bash
set -euo pipefail

# ---
# Converts a DBG stored as CSVs into a property graph.
# Takes as input the name of the DBG.
# ---

if [ $# -ne 1 ]; then
  echo "Usage: $0 <db_name>" >&2
  exit 1
fi

HERE=`dirname $0`
DBNAME="$1"
TEMPLATE="$HERE/templates/csv_to_pg.cypher"
TMP_CYPHER=`mktemp`
TMP_CYPHER2=`mktemp`
COLORSEQUENCE=`cat $HOME/.vizitig/data/.color_sequences.txt`

# Replace all occurrences of NAME with the given argument
sed "s/<DBNAME>/${DBNAME}/g" "$TEMPLATE" > "$TMP_CYPHER"
sed "s/<COLORSEQUENCE>/${COLORSEQUENCE}/g" "$TMP_CYPHER" > "$TMP_CYPHER2"

# Move to dir
cd ~/.vizitig/data
lbug "$1.lbug" < "$TMP_CYPHER2" 1> /dev/null

# Cleaning
rm -f "$TMP_CYPHER" "$TMP_CYPHER2"