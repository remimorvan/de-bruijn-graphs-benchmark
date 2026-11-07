#! /bin/bash
set -euo pipefail

# ---
# Creates all databases of a Vizitig graph (its only argument),
# and stores them in dbs/ at the root of the code worktree.
# ---

if [ $# -lt 1 ] || [ $# -gt 2 ] || { [ $# -eq 2 ] && [ "$2" != "--tigergraph" ]; }; then
	echo "Usage: $0 <db_name> [--tigergraph]" >&2
	exit 1
fi

HERE="$(cd "$(dirname "$0")" && pwd)"
DBNAME="$1"
case "$DBNAME" in
	""|*[!A-Za-z0-9._-]*)
		echo "$0: invalid graph name '$DBNAME' (letters, digits, '.', '_', '-' only)" >&2
		exit 1 ;;
esac

# The benchmark reads its graphs from $DBG_DBS_DIR, by default dbs/ beside it.
DBDIR="${DBG_DBS_DIR:-$HERE/../dbs}"
DATA="${VIZITIG_DIR:-$HOME/.vizitig}/data"
# The code worktree's venv, as in full mode (utils/full_pipeline.py)
PYTHON="$HERE/../venv/bin/python"

mkdir -p "$DBDIR"

SUCCESS=0
cleanup() {
	# A failure before the final mv below leaves this graph's intermediate
	# files stranded in ~/.vizitig/data (never moved into dbs/), which
	# then makes the *next* attempt fail too (e.g. "table nodes already
	# exists" in export_sqlite.py). Clear them out so a retry starts clean.
	# $DBNAME.db (the vizitig graph itself) is deliberately not touched.
	if [ "$SUCCESS" -ne 1 ]; then
		rm -rf "${DATA:?}/${DBNAME:?}.sqlite" \
		       "${DATA:?}/${DBNAME:?}.duckdb" \
		       "${DATA:?}/${DBNAME:?}_csv" \
		       "${DATA:?}/${DBNAME:?}_parquet" \
		       "${DATA:?}/${DBNAME:?}_signed.sqlite"*
	fi
}
trap cleanup EXIT

# Prints $1 seconds as minutes and seconds.
duration() {
	printf '%dm %02ds' $(($1 / 60)) $(($1 % 60))
}

# Reports that $1 was created, with the time since the previous report.
STEP_START=$SECONDS
created() {
	echo -e "\033[0;32mCreated $1\033[0m in $(duration $((SECONDS - STEP_START)))"
	STEP_START=$SECONDS
}

# Create dbs
"$PYTHON" "$HERE/export_sqlite.py" "$DBNAME"
created "${DBNAME}.sqlite"
"$PYTHON" "$HERE/export_signed_sqlite.py" "$DBNAME"
created "${DBNAME}_signed.sqlite"
# NetworkDisk, disabled
# "$PYTHON" "$HERE/export_signed_data_graph.py" "$DBNAME"
# created "${DBNAME}_signed_data.graphdb"
"$HERE/export_csv.sh" "$DBNAME"
created "${DBNAME}_csv/"
"$HERE/export_parquet.sh" "$DBNAME"
created "${DBNAME}.duckdb and ${DBNAME}_parquet/"

# Drop every database this graph already has in dbs/, then move the new ones
# in. Each export is named in full, as in remove_dbs.sh, so g_old's survive.
shopt -s nullglob
OLD=(
	"${DBDIR:?}/${DBNAME:?}.sqlite"* "${DBDIR:?}/${DBNAME:?}.duckdb"* "${DBDIR:?}/${DBNAME:?}.kuzu"*
	"${DBDIR:?}/${DBNAME:?}.duckpgq"* "${DBDIR:?}/.${DBNAME:?}.duckpgq."*
	"${DBDIR:?}/${DBNAME:?}.lbug"* "${DBDIR:?}/${DBNAME:?}.neo4j" "${DBDIR:?}/.${DBNAME:?}.neo4j."*
	"${DBDIR:?}/${DBNAME:?}.virtuoso" "${DBDIR:?}/.${DBNAME:?}.virtuoso."*
	"${DBDIR:?}/${DBNAME:?}.tigergraph" "${DBDIR:?}/.${DBNAME:?}.tigergraph."*
	"${DBDIR:?}/${DBNAME:?}_csv" "${DBDIR:?}/${DBNAME:?}_parquet"
	"${DBDIR:?}/${DBNAME:?}_signed.sqlite"* "${DBDIR:?}/${DBNAME:?}_signed_data.graphdb"*
	"${DBDIR:?}/${DBNAME:?}.nt" "${DBDIR:?}/${DBNAME:?}.qlever" "${DBDIR:?}/.${DBNAME:?}.qlever."*
)
shopt -u nullglob
rm -rf "${OLD[@]:?}"
mv "${DATA:?}/${DBNAME:?}.sqlite" \
   "${DATA:?}/${DBNAME:?}_signed.sqlite" \
   "${DATA:?}/${DBNAME:?}.duckdb" \
   "${DATA:?}/${DBNAME:?}_csv" \
   "${DATA:?}/${DBNAME:?}_parquet" \
   "${DBDIR:?}/"
# Note: .qlever directory is created directly in dbs/ by export_qlever.sh, not in DATA/
SUCCESS=1

"$HERE/export_duckpgq.sh" "$DBNAME"
created "${DBNAME}.duckpgq"

# Builds the property graphs from the CSVs, in dbs/.
"$HERE/export_pg.sh" "$DBNAME"
created "${DBNAME}.lbug"
"$HERE/export_neo4j.sh" "$DBNAME"
created "${DBNAME}.neo4j/"
"$PYTHON" "$HERE/export_virtuoso.py" "$DBNAME"
created "${DBNAME}.virtuoso/"

# Build RDF from sqlite
"$PYTHON" "$HERE/export_rdf.py" --db-path "$DBDIR/$DBNAME.sqlite" --nt-output-dir "$DBDIR"
created "${DBNAME}.nt"

# Build QLever database from RDF
"$HERE/export_qlever.sh" "$DBNAME"
created "${DBNAME}.qlever/"

if [ "${2:-}" = "--tigergraph" ]; then
	"$PYTHON" "$HERE/export_tigergraph.py" "$DBNAME"
	created "${DBNAME}.tigergraph/"
fi
echo "Exported ${DBNAME} in $(duration $SECONDS)"
