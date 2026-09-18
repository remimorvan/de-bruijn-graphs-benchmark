#! /bin/bash
set -euo pipefail

# ---
# Creates all databases of a Vizitig graph (first argument),
# and stores them in a new directory (second argument).
# ---

if [ $# -ne 2 ]; then
	echo "Usage: $0 <db_name> <output_dir>" >&2
	exit 1
fi

HERE=`dirname $0`
DBNAME="$1"
DIRNAME=`echo "$2" | sed 's![^/]$!&/!'` # Postpend a '/' to second arg if it doesn't end with one

mkdir -p "$HERE/../$2"

# Per-invocation temp file carrying the color-column DDL fragment from
# export_sqlite.py to export_pg.sh. A unique path (rather than a fixed name
# under ~/.vizitig/data) so two exports running at once can't race on it.
COLOR_SEQUENCE_PATH=`mktemp`
SUCCESS=0
cleanup() {
	rm -f "$COLOR_SEQUENCE_PATH"
	# A failure before the final mv below leaves this graph's intermediate
	# files stranded in ~/.vizitig/data (never moved into $DIRNAME), which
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
# Built from the leftsign/rightsign columns just written above; stays in
# ~/.vizitig/data (like $DBNAME.db) rather than being moved into $DIRNAME --
# see export_signed_graph.py. Extension is deliberately not .db -- see
# signed_graph.SIGNED_GRAPH_SUFFIX (a .db file there would be picked up as a
# bogus graph by vizitig.info.graphs_list()'s "*.db" glob).
python3 "$HERE/export_signed_graph.py" "$DBNAME"
echo -e "\033[0;32mCreated ${DBNAME}_signed.graphdb\033[0m"
"$HERE/export_csv.sh" "$DBNAME"
echo -e "\033[0;32mCreated ${DBNAME}_csv/\033[0m"
"$HERE/export_parquet.sh" "$DBNAME"
echo -e "\033[0;32mCreated ${DBNAME}.duckdb and ${DBNAME}_parquet/\033[0m"
# Property-graph stage disabled: not yet ported to the current schema.
# "$HERE/export_pg.sh" "$DBNAME" "$COLOR_SEQUENCE_PATH"
# echo -e "\033[0;32mCreated ${DBNAME}.lbug\033[0m"

# Move them to new dir. Listed explicitly (not "$DBNAME"*) so a graph name
# that is a prefix of another (e.g. cic_k31_f1 vs cic_k31_f10) can't sweep up
# the other graph's files.
mv "$HOME/.vizitig/data/$DBNAME.db" \
   "$HOME/.vizitig/data/${DBNAME}.sqlite" \
   "$HOME/.vizitig/data/${DBNAME}.duckdb" \
   "$HOME/.vizitig/data/${DBNAME}_csv" \
   "$HOME/.vizitig/data/${DBNAME}_parquet" \
   "$HERE/../$DIRNAME"
mv "$HERE/../$DIRNAME/$DBNAME.db" ~/.vizitig/data/
SUCCESS=1

# Cleaning ($COLOR_SEQUENCE_PATH itself is removed by the EXIT trap above)
# echo "DROP TABLE pg_unitigs; DROP TABLE pg_to; DROP TABLE pg_annotations;" | sqlite3 "$HERE/../$DIRNAME/${DBNAME}.sqlite"
# rm "$HERE/../$DIRNAME/${DBNAME}_csv/pg_"*