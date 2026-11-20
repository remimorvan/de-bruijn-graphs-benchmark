#! /bin/bash
set -euo pipefail

# ---
# Builds dbs/<db_name>.duckpgq from dbs/<db_name>.duckdb: the tables the
# DuckPGQ queries read, the unitigs with their sequences and colours, and the
# signed graph as the property graph `dbg`.
# Takes as input the name of the DBG. Needs install/duckpgq.sh to have run.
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

DBDIR="${DBG_DBS_DIR:-$(cd "$HERE/.." && pwd)/dbs}"
VERSION="$(awk '$1 == "version" { print $2 }' "$HERE/../install/duckpgq.sha256")"
EXTENSIONS="$(cd "$HERE/.." && pwd)/tools/duckpgq-$VERSION"
SOURCE="$DBDIR/$DBNAME.duckdb"
TARGET="$DBDIR/$DBNAME.duckpgq"

if [ ! -d "$EXTENSIONS" ]; then
	echo "$0: DuckPGQ is not installed in $EXTENSIONS; run install/duckpgq.sh" >&2
	exit 1
fi
if [ ! -f "$SOURCE" ]; then
	echo "$0: $SOURCE not found" >&2
	exit 1
fi
if [ -e "$TARGET" ]; then
	echo "$0: $TARGET already exists" >&2
	exit 1
fi

WORK="$(mktemp -d "$DBDIR/.${DBNAME}.duckpgq.XXXXXX")"
trap 'rm -rf "${WORK:?}"' EXIT
sed -e "s|:SOURCE|${SOURCE}|g" "$HERE/templates/duckdb_to_duckpgq.sql" > "${WORK:?}/duckdb_to_duckpgq.sql"
duckdb-2.0 -no-agent -bail \
	-cmd "SET extension_directories=['$EXTENSIONS']; LOAD duckpgq; SET active_grammar_extensions = ['duckpgq'];" \
	${DBG_DUCKDB_SETTINGS:+-cmd "$DBG_DUCKDB_SETTINGS"} \
	"$WORK/$DBNAME.duckpgq" < "$WORK/duckdb_to_duckpgq.sql"
mv "${WORK:?}/${DBNAME:?}.duckpgq" "${TARGET:?}"
