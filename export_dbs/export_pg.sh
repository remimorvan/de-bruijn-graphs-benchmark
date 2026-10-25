#! /bin/bash
set -euo pipefail

# ---
# Converts a DBG stored as CSVs (dbs/<db_name>_csv/) into the property graph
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
TEMPLATE="$HERE/templates/csv_to_pg.cypher"
TMP_CYPHER=`mktemp`
trap 'rm -f "${TMP_CYPHER:?}"' EXIT

if [ ! -d "$DBDIR/${DBNAME}_csv" ]; then
	echo "$0: missing $DBDIR/${DBNAME}_csv" >&2
	exit 1
fi

# Replace all occurrences of NAME with the given argument
sed "s/:DBNAME/${DBNAME}/g" "$TEMPLATE" > "${TMP_CYPHER:?}"

cd "$DBDIR"
for ENGINE in "${ENGINES[@]}"; do
	DB="${DBNAME}.${ENGINE}"
	rm -f "${DB:?}" "${DB:?}.wal"
	STATUS=0
	OUT=`"$ENGINE" -m csv -s -b "$DB" < "$TMP_CYPHER"` || STATUS=$?
	if [ "$STATUS" -ne 0 ] || grep -q '^Error:' <<< "$OUT"; then
		grep '^Error:' <<< "$OUT" >&2 || tail -n 20 <<< "$OUT" >&2
		rm -f "${DB:?}" "${DB:?}.wal"
		echo "$0: $ENGINE failed to build $DB (exit code $STATUS)" >&2
		exit 1
	fi
done
