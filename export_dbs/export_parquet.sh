#! /bin/bash
set -euo pipefail

# ---
# Converts a DBG stored as a SQLite database into :
# (1) a set of parquet files (one file per table)
# (2) a duckdb database (duckdb databases = parquet + some optimisations)
# Takes as input the name of the DBG.
# ---

if [ $# -ne 1 ]; then
  echo "Usage: $0 <db_name>" >&2
  exit 1
fi

HERE=`dirname $0`
DBNAME="$1"
TEMPLATE="$HERE/templates/sqlite_to_parquet.sql"
TMP_SQL="$(mktemp)"

# Replace all occurrences of DBNAME with the given argument
sed "s/<DBNAME>/${DBNAME}/g" "$TEMPLATE" > "$TMP_SQL"

cd ~/.vizitig/data
duckdb < "$TMP_SQL"
rm -f "$TMP_SQL"