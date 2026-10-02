#! /bin/bash
set -euo pipefail

# ---
# Converts a DBG stored as CSVs (dbs/<db_name>_csv/) into the Neo4j data
# directory dbs/<db_name>.neo4j/, with a uniqueness constraint on each key of
# the property-graph schema.
# Takes as input the name of the DBG. Needs install/neo4j.sh to have run.
# ---

# Off-heap memory of the import, and heap and page cache of the server that adds the constraints.
IMPORT_MEMORY="${NEO4J_IMPORT_MEMORY:-4G}"
SERVER_HEAP="2g"
SERVER_PAGECACHE="2g"
# seconds the server gets to start
SERVER_WAIT=300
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

DBDIR="$(cd "$HERE/.." && pwd)/dbs"
TOOLS="$(cd "$HERE/.." && pwd)/tools"
TEMPLATE="$HERE/templates/csv_to_neo4j.sql"
export JAVA_HOME="$TOOLS/java"
NEO4J="$TOOLS/neo4j/bin"

if [ ! -x "$NEO4J/neo4j-admin" ] || [ ! -x "$JAVA_HOME/bin/java" ]; then
	echo "$0: Neo4j is not installed in $TOOLS; run install/neo4j.sh" >&2
	exit 1
fi
if [ ! -d "$DBDIR/${DBNAME}_csv" ]; then
	echo "$0: missing $DBDIR/${DBNAME}_csv" >&2
	exit 1
fi

# Work directory in dbs/, removed on exit.
WORK="$(mktemp -d "$DBDIR/.${DBNAME}.neo4j.XXXXXX")"
SERVER_PID=""
cleanup() {
	if [ -n "$SERVER_PID" ] && kill -0 "$SERVER_PID" 2> /dev/null; then
		kill "$SERVER_PID"
		wait "$SERVER_PID" 2> /dev/null || true
	fi
	rm -rf "$WORK"
}
trap cleanup EXIT

mkdir "$WORK/csv" "$WORK/conf"
sed -e "s|:DBNAME|${DBNAME}|g" -e "s|:OUT|$WORK/csv|g" "$TEMPLATE" > "$WORK/csv_to_neo4j.sql"
(cd "$DBDIR" && duckdb < "$WORK/csv_to_neo4j.sql")

PORT="$(python3 -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])')"
cat > "$WORK/conf/neo4j.conf" <<EOF
server.directories.data=$WORK/data
server.directories.logs=$WORK/logs
server.directories.run=$WORK/run
server.default_listen_address=127.0.0.1
server.bolt.listen_address=:$PORT
server.http.enabled=false
server.https.enabled=false
dbms.security.auth_enabled=false
server.memory.heap.initial_size=$SERVER_HEAP
server.memory.heap.max_size=$SERVER_HEAP
server.memory.pagecache.size=$SERVER_PAGECACHE
EOF
export NEO4J_CONF="$WORK/conf"

C="$WORK/csv"
if ! "$NEO4J/neo4j-admin" database import full neo4j \
	--max-off-heap-memory="$IMPORT_MEMORY" --report-file="$WORK/import.report" \
	--multiline-fields-format=v2 --multiline-fields="$C/annotations.csv,$C/has_annotation.csv" \
	--nodes=Unitigs="$C/unitigs.csv" --nodes=Annotations="$C/annotations.csv" \
	--nodes=Colours="$C/colours.csv" --nodes=GraphInfo="$C/graph_info.csv" \
	--relationships=To="$C/to.csv" --relationships=HasAnnotation="$C/has_annotation.csv" \
	--relationships=HasColour="$C/has_colour.csv" > "$WORK/import.log" 2>&1; then
	tail -30 "$WORK/import.log" >&2
	cat "$WORK/import.report" >&2 2> /dev/null || true
	echo "$0: neo4j-admin failed to import ${DBNAME}" >&2
	exit 1
fi
rm -rf "$C"

cypher() {
	"$NEO4J/cypher-shell" -a "bolt://127.0.0.1:$PORT" --format plain "$@"
}

"$NEO4J/neo4j" console > "$WORK/console.log" 2>&1 &
SERVER_PID=$!
STARTED=$SECONDS
until cypher "RETURN 1" > /dev/null 2>&1; do
	if ! kill -0 "$SERVER_PID" 2> /dev/null || [ $((SECONDS - STARTED)) -ge "$SERVER_WAIT" ]; then
		tail -20 "$WORK/console.log" >&2
		echo "$0: the Neo4j server did not start" >&2
		exit 1
	fi
	sleep 1
done
cypher <<EOF
CREATE CONSTRAINT unitigs_node FOR (u:Unitigs) REQUIRE u.node IS UNIQUE;
CREATE CONSTRAINT annotations_annotation FOR (a:Annotations) REQUIRE a.annotation IS UNIQUE;
CREATE CONSTRAINT colours_id FOR (c:Colours) REQUIRE c.id IS UNIQUE;
CREATE CONSTRAINT graphinfo_name FOR (g:GraphInfo) REQUIRE g.name IS UNIQUE;
CALL db.awaitIndexes($INDEX_WAIT);
EOF
kill "$SERVER_PID"
wait "$SERVER_PID" 2> /dev/null || true
SERVER_PID=""

rm -rf "$DBDIR/$DBNAME.neo4j"
mv "$WORK/data" "$DBDIR/$DBNAME.neo4j"
