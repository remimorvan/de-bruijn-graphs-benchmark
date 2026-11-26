#! /bin/bash
set -euo pipefail

# ---
# Converts a DBG stored as CSVs (dbs/<db_name>_csv/) and in SQLite
# (dbs/<db_name>.sqlite) into the Neo4j data
# directory dbs/<db_name>.neo4j/, with a uniqueness constraint on each key of
# the property-graph schema.
# Takes as input the name of the DBG. Needs install/neo4j.sh to have run.
# ---

# Off-heap memory of the import (by default neo4j-admin's, 90% of the available RAM); the server
# that adds the constraints is sized by neo4j_server.py for the available RAM.
IMPORT_MEMORY="${NEO4J_IMPORT_MEMORY:-90%}"
# seconds the constraints' indexes get to fill
INDEX_WAIT=7200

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
TOOLS="$(cd "$HERE/.." && pwd)/tools"
TEMPLATE="$HERE/templates/csv_to_neo4j.sql"
UNITIGS_TEMPLATE="$HERE/templates/sqlite_to_neo4j_unitigs.sql"
SQLITE="$TOOLS/bin/sqlite3"
export JAVA_HOME="$TOOLS/java"
NEO4J="$TOOLS/neo4j/bin"
PYTHON="$TOOLS/neo4j-venv/bin/python"

if [ ! -x "$NEO4J/neo4j-admin" ] || [ ! -x "$JAVA_HOME/bin/java" ] || [ ! -x "$PYTHON" ]; then
	echo "$0: Neo4j is not installed in $TOOLS; run install/neo4j.sh" >&2
	exit 1
fi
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

# Work directory in dbs/, removed on exit.
WORK="$(mktemp -d "$DBDIR/.${DBNAME}.neo4j.XXXXXX")"
trap 'rm -rf "${WORK:?}"' EXIT

mkdir "$WORK/csv" "$WORK/conf"
sed -e "s|:OUT|$WORK/csv/unitigs.csv|g" "$UNITIGS_TEMPLATE" \
	| "$SQLITE" -readonly -bail "$DBDIR/${DBNAME}.sqlite"
sed -e "s|:DBNAME|${DBNAME}|g" -e "s|:OUT|$WORK/csv|g" "$TEMPLATE" > "${WORK:?}/csv_to_neo4j.sql"
(cd "$DBDIR" && duckdb-1.5 ${DBG_DUCKDB_SETTINGS:+-cmd "$DBG_DUCKDB_SETTINGS"} < "$WORK/csv_to_neo4j.sql")

cat > "${WORK:?}/conf/neo4j.conf" <<EOF
server.directories.data=$WORK/data
server.directories.logs=$WORK/logs
EOF
export NEO4J_CONF="$WORK/conf"

C="$WORK/csv"
if ! "$NEO4J/neo4j-admin" database import full neo4j \
	--max-off-heap-memory="$IMPORT_MEMORY" --report-file="$WORK/import.report" \
	--multiline-fields=true \
	--nodes=Unitigs="$C/unitigs.csv" --nodes=States="$C/states.csv" --nodes=Annotations="$C/annotations.csv" \
	--nodes=Colours="$C/colours.csv" --nodes=GraphInfo="$C/graph_info.csv" \
	--relationships=Of="$C/of.csv" --relationships=To="$C/to.csv" \
	--relationships=HasAnnotation="$C/has_annotation.csv" > "${WORK:?}/import.log" 2>&1; then
	tail -30 "$WORK/import.log" >&2
	cat "$WORK/import.report" >&2 2> /dev/null || true
	echo "$0: neo4j-admin failed to import ${DBNAME}" >&2
	exit 1
fi
rm -rf "${C:?}"

cat > "${WORK:?}/constraints.cypher" <<EOF
CREATE CONSTRAINT unitigs_node FOR (u:Unitigs) REQUIRE u.node IS UNIQUE;
CREATE CONSTRAINT states_id FOR (s:States) REQUIRE s.id IS UNIQUE;
CREATE CONSTRAINT annotations_id FOR (a:Annotations) REQUIRE a.id IS UNIQUE;
CREATE CONSTRAINT annotations_fullname FOR (a:Annotations) REQUIRE a.fullname IS UNIQUE;
CREATE INDEX annotations_type FOR (a:Annotations) ON (a.type);
CREATE CONSTRAINT colours_id FOR (c:Colours) REQUIRE c.id IS UNIQUE;
CREATE CONSTRAINT graphinfo_name FOR (g:GraphInfo) REQUIRE g.name IS UNIQUE;
CALL db.awaitIndexes($INDEX_WAIT);
EOF
"$PYTHON" "$HERE/../utils/neo4j_server.py" "$WORK/data" --writable \
	--work-parent "$WORK" \
	-- "$NEO4J/cypher-shell" -a "{uri}" --format plain -f "$WORK/constraints.cypher" > /dev/null

rm -rf "${DBDIR:?}/${DBNAME:?}.neo4j"
mv "${WORK:?}/data" "${DBDIR:?}/${DBNAME:?}.neo4j"
