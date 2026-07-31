#! /bin/bash
set -euo pipefail

# ---
# Converts a DBG stored as a SQLite database into a set of CSVs (one per table).
# Takes as input the name of the DBG.
# ---

if [ $# -ne 1 ]; then
  echo "Usage: $0 <db_name>" >&2
  exit 1
fi

HERE=`dirname $0`
DBNAME="$1"
TEMPLATE="$HERE/templates/sqlite_to_csv.sql"
TMP_SQL="$(mktemp)"

# Replace all occurrences of NAME with the given argument
sed "s/<DBNAME>/${DBNAME}/g" "$TEMPLATE" > "$TMP_SQL"

cd ~/.vizitig/data
mkdir -p "${DBNAME}_csv"
duckdb < "$TMP_SQL"
rm -f "$TMP_SQL"