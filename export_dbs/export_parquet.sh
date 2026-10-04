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

HERE="$(cd "$(dirname "$0")" && pwd)"
DBNAME="$1"
case "$DBNAME" in
	""|*[!A-Za-z0-9._-]*)
		echo "$0: invalid graph name '$DBNAME' (letters, digits, '.', '_', '-' only)" >&2
		exit 1 ;;
esac

TEMPLATE="$HERE/templates/sqlite_to_parquet.sql"
TMP_SQL="$(mktemp)"

# Replace all occurrences of DBNAME with the given argument, and VIEWS with
# the shared degree-view definitions
VIEWS="$(cd "$HERE/templates" && pwd)/degrees_views.sql"
sed -e "s/:DBNAME/${DBNAME}/g" -e "s|:VIEWS|${VIEWS}|g" "$TEMPLATE" > "$TMP_SQL"

cd "${VIZITIG_DIR:-$HOME/.vizitig}/data"
duckdb < "$TMP_SQL"
rm -f "${TMP_SQL:?}"