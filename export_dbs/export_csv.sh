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

HERE="$(cd "$(dirname "$0")" && pwd)"
DBNAME="$1"
case "$DBNAME" in
	""|*[!A-Za-z0-9._-]*)
		echo "$0: invalid graph name '$DBNAME' (letters, digits, '.', '_', '-' only)" >&2
		exit 1 ;;
esac

TEMPLATE="$HERE/templates/sqlite_to_csv.sql"
TMP_SQL="$(mktemp)"

# Replace all occurrences of NAME with the given argument
sed "s/:DBNAME/${DBNAME}/g" "$TEMPLATE" > "$TMP_SQL"

cd "${VIZITIG_DIR:-$HOME/.vizitig}/data"
mkdir -p "${DBNAME}_csv"
duckdb-1.5 ${DBG_DUCKDB_SETTINGS:+-cmd "$DBG_DUCKDB_SETTINGS"} < "$TMP_SQL"
rm -f "${TMP_SQL:?}"