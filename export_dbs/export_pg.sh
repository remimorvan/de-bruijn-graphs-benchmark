#! /bin/bash
set -euo pipefail

# ---
# Converts a DBG stored as CSVs (dbs/<db_name>_csv/) and in SQLite
# (dbs/<db_name>.sqlite) into the property graph
# dbs/<db_name>.lbug (Kùzu, disabled: also dbs/<db_name>.kuzu).
# Takes as input the name of the DBG, then optionally the one engine to build for (lbug).
# ---

if [ $# -lt 1 ] || [ $# -gt 2 ]; then
	echo "Usage: $0 <db_name> [lbug]" >&2
	exit 1
fi
# ENGINES=(kuzu lbug)  # Kùzu, disabled
ENGINES=(lbug)
if [ $# -eq 2 ]; then
	case "$2" in
		lbug) ENGINES=("$2") ;;
		*)
			echo "$0: unknown engine '$2' (lbug)" >&2
			exit 1 ;;
	esac
fi

HERE="$(cd "$(dirname "$0")" && pwd)"
DBNAME="$1"
case "$DBNAME" in
	""|*[!A-Za-z0-9._-]*)
		echo "$0: invalid graph name '$DBNAME' (letters, digits, '.', '_', '-' only)" >&2
		exit 1 ;;
esac

DBDIR="${DBG_DBS_DIR:-$HERE/../dbs}"
TOOLS="$(cd "$HERE/.." && pwd)/tools"
SQLITE="$TOOLS/bin/sqlite3"
TEMPLATE="$HERE/templates/csv_to_pg.cypher"
TMP_CYPHER=`mktemp`
TMP_OUT=`mktemp`
trap 'rm -f "${TMP_CYPHER:?}" "${TMP_OUT:?}"' EXIT

if [ ! -x "$SQLITE" ]; then
	echo "$0: SQLite is not installed in $TOOLS; run install/sqlite.sh" >&2
	exit 1
fi
if [ ! -d "$DBDIR/${DBNAME}_csv" ]; then
	echo "$0: missing $DBDIR/${DBNAME}_csv" >&2
	exit 1
fi
if [ ! -f "$DBDIR/${DBNAME}.sqlite" ]; then
	echo "$0: missing $DBDIR/${DBNAME}.sqlite" >&2
	exit 1
fi
DBDIR="$(cd "$DBDIR" && pwd)"

WORK="$(mktemp -d "$DBDIR/.${DBNAME}.lbug.XXXXXX")"
trap 'rm -f "${TMP_CYPHER:?}" "${TMP_OUT:?}"; rm -rf "${WORK:?}"' EXIT
sed -e "s|:OUT|$WORK/unitigs.csv|g" "$HERE/templates/sqlite_to_pg_unitigs.sql" \
	| "$SQLITE" -readonly -bail "$DBDIR/${DBNAME}.sqlite"

{
	# the resource cap's threads for exports (utils/resource_cap.py), else the queries' ones
	THREADS="${DBG_LBUG_EXPORT_THREADS:-${DBG_LBUG_THREADS:-}}"
	[ -z "$THREADS" ] || echo "CALL threads=$THREADS;"
	# Replace all occurrences of NAME with the given argument
	sed -e "s/:DBNAME/${DBNAME}/g" -e "s|:UNITIGS|$WORK/unitigs.csv|g" "$TEMPLATE"
} > "${TMP_CYPHER:?}"

# the resource cap's buffer pool for exports (utils/resource_cap.py), else the queries' one
BUFFER_MB="${DBG_LBUG_EXPORT_BUFFER_MB:-${DBG_LBUG_BUFFER_MB:-}}"

cd "$DBDIR"
for ENGINE in "${ENGINES[@]}"; do
	DB="${DBNAME}.${ENGINE}"
	rm -f "${DB:?}" "${DB:?}.wal"
	# printed as it comes, so that what a killed engine printed is kept
	STATUS=0
	"$ENGINE" ${BUFFER_MB:+-d "$BUFFER_MB"} -m csv -s -b "$DB" < "$TMP_CYPHER" | tee "${TMP_OUT:?}" \
		|| { CODES=("${PIPESTATUS[@]}"); STATUS=$(( CODES[0] != 0 ? CODES[0] : CODES[1] )); }
	if [ "$STATUS" -ne 0 ] || grep -q '^Error:' "$TMP_OUT"; then
		rm -f "${DB:?}" "${DB:?}.wal"
		echo "$0: $ENGINE failed to build $DB (exit code $STATUS)" >&2
		exit $(( STATUS != 0 ? STATUS : 1 ))
	fi
done
