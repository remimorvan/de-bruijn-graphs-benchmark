#! /bin/bash
set -euo pipefail

# ---
# Creates all databases of a Vizitig graph (its only argument),
# and stores them in dbs/ at the root of the code worktree.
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

# benchmark.py reads its graphs from dbs/ beside it and nowhere else.
DBDIR="$HERE/../dbs"

mkdir -p "$DBDIR"

# Per-invocation temp file carrying the color-column DDL fragment from
# export_sqlite.py to export_pg.sh. A unique path (rather than a fixed name
# under ~/.vizitig/data) so two exports running at once can't race on it.
COLOR_SEQUENCE_PATH=`mktemp`
SUCCESS=0
cleanup() {
	rm -f "$COLOR_SEQUENCE_PATH"
	# A failure before the final mv below leaves this graph's intermediate
	# files stranded in ~/.vizitig/data (never moved into dbs/), which
	# then makes the *next* attempt fail too (e.g. "table nodes already
	# exists" in export_sqlite.py). Clear them out so a retry starts clean.
	# $DBNAME.db (the vizitig graph itself) is deliberately not touched.
	if [ "$SUCCESS" -ne 1 ]; then
		rm -rf "$HOME/.vizitig/data/${DBNAME}.sqlite" \
		       "$HOME/.vizitig/data/${DBNAME}.duckdb" \
		       "$HOME/.vizitig/data/${DBNAME}_csv" \
		       "$HOME/.vizitig/data/${DBNAME}_parquet" \
		       "$HOME/.vizitig/data/${DBNAME}.lbug" \
		       "$HOME/.vizitig/data/${DBNAME}_signed.graphdb"
	fi
}
trap cleanup EXIT

# Create dbs
python3 "$HERE/export_sqlite.py" "$DBNAME" "$COLOR_SEQUENCE_PATH"
echo -e "\033[0;32mCreated ${DBNAME}.sqlite\033[0m"
# Builds the signed graph, which stays in
# ~/.vizitig/data (like $DBNAME.db) rather than being moved into dbs/.
python3 "$HERE/export_signed_graph.py" "$DBNAME"
echo -e "\033[0;32mCreated ${DBNAME}_signed.graphdb\033[0m"
"$HERE/export_csv.sh" "$DBNAME"
echo -e "\033[0;32mCreated ${DBNAME}_csv/\033[0m"
"$HERE/export_parquet.sh" "$DBNAME"
echo -e "\033[0;32mCreated ${DBNAME}.duckdb and ${DBNAME}_parquet/\033[0m"
# Property-graph stage disabled: not yet ported to the current schema.
# "$HERE/export_pg.sh" "$DBNAME" "$COLOR_SEQUENCE_PATH"
# echo -e "\033[0;32mCreated ${DBNAME}.lbug\033[0m"

# Drop every database this graph already has in dbs/, then move the new ones
# in. The globs stop at '.' or '_' so a graph name that is a prefix of another
# (e.g. cic_k31_f1 vs cic_k31_f10) can't sweep up the other graph's files.
rm -rf "$DBDIR/${DBNAME}."* "$DBDIR/${DBNAME}_"*
mv "$HOME/.vizitig/data/${DBNAME}.sqlite" \
   "$HOME/.vizitig/data/${DBNAME}.duckdb" \
   "$HOME/.vizitig/data/${DBNAME}_csv" \
   "$HOME/.vizitig/data/${DBNAME}_parquet" \
   "$DBDIR/"
SUCCESS=1

# Cleaning ($COLOR_SEQUENCE_PATH itself is removed by the EXIT trap above)
# echo "DROP TABLE pg_unitigs; DROP TABLE pg_to; DROP TABLE pg_annotations;" | sqlite3 "$DBDIR/${DBNAME}.sqlite"
# rm "$DBDIR/${DBNAME}_csv/pg_"*