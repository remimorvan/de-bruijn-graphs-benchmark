#! /bin/bash
set -euo pipefail

# ---
# Removes every database exported from a Vizitig graph (its only argument): those in dbs/,
# its older signed graph in ~/.vizitig/data, and any export a failed export_all.sh left there.
# Keeps the Vizitig graph itself (~/.vizitig/data/<graph>.db and its index) and its build log.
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
DATA="${VIZITIG_DIR:-$HOME/.vizitig}/data"

# Each export, with the journal or WAL files of the single-file ones.
shopt -s nullglob
TARGETS=(
	"$DBDIR/$DBNAME.sqlite"* "$DBDIR/$DBNAME.duckdb"* "$DBDIR/$DBNAME.kuzu"* "$DBDIR/$DBNAME.lbug"* "${DBDIR:?}/.${DBNAME:?}.lbug."*
	"$DBDIR/$DBNAME.neo4j" "$DBDIR/.$DBNAME.neo4j."*
	"${DBDIR:?}/${DBNAME:?}.duckpgq"* "${DBDIR:?}/.${DBNAME:?}.duckpgq."*
	"${DBDIR:?}/${DBNAME:?}.virtuoso" "${DBDIR:?}/.${DBNAME:?}.virtuoso."*
	"${DBDIR:?}/${DBNAME:?}.souffle" "${DBDIR:?}/.${DBNAME:?}.souffle."*
	"$DBDIR/${DBNAME}_csv" "$DBDIR/${DBNAME}_parquet"
	"${DBDIR:?}/${DBNAME:?}_signed.sqlite"* "${DBDIR:?}/${DBNAME:?}_signed_data.graphdb"*
	"${DATA:?}/${DBNAME:?}_signed.sqlite"* "$DATA/${DBNAME}_signed.graphdb"* "$DATA/${DBNAME}_signed_data.graphdb"*
	"$DATA/$DBNAME.sqlite"* "$DATA/$DBNAME.duckdb"* "$DATA/${DBNAME}_csv" "$DATA/${DBNAME}_parquet"
)

FOUND=0
for target in "${TARGETS[@]}"; do
	if [ -e "$target" ]; then
		echo "Removing $target"
		rm -rf "${target:?}"
		FOUND=1
	fi
done
if [ "$FOUND" -eq 0 ]; then
	echo "No database of '$DBNAME' to remove."
fi
