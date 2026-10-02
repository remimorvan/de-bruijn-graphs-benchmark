#! /bin/bash
set -euo pipefail

# ---
# Starts a Neo4j server on dbs/<db_name>.neo4j/, read-only, and opens cypher-shell on it;
# the server stops when cypher-shell exits. Further arguments go to cypher-shell
# (e.g. -f queries/tips/tips.cypher). While it runs, Neo4j Browser is at http://localhost:7474.
# Needs install/neo4j.sh to have run.
# ---

HEAP="4g"
PAGECACHE="4g"
BOLT_PORT=7687
HTTP_PORT=7474
# seconds the server gets to start
SERVER_WAIT=300

if [ $# -lt 1 ]; then
	echo "Usage: $0 <db_name> [cypher-shell arguments...]" >&2
	exit 1
fi

HERE="$(cd "$(dirname "$0")" && pwd)"
DBNAME="$1"
shift
case "$DBNAME" in
	""|*[!A-Za-z0-9._-]*)
		echo "$0: invalid graph name '$DBNAME' (letters, digits, '.', '_', '-' only)" >&2
		exit 1 ;;
esac

CODE="$(cd "$HERE/.." && pwd)"
DB="$CODE/dbs/$DBNAME.neo4j"
export JAVA_HOME="$CODE/tools/java"
NEO4J="$CODE/tools/neo4j/bin"

if [ ! -x "$NEO4J/neo4j" ] || [ ! -x "$JAVA_HOME/bin/java" ]; then
	echo "$0: Neo4j is not installed in $CODE/tools; run install/neo4j.sh" >&2
	exit 1
fi
if [ ! -d "$DB" ]; then
	echo "$0: missing $DB; run export_dbs/export_neo4j.sh $DBNAME" >&2
	exit 1
fi

for port in "$BOLT_PORT" "$HTTP_PORT"; do
	if (echo > "/dev/tcp/127.0.0.1/$port") 2> /dev/null; then
		echo "$0: port $port is in use, maybe by another Neo4j server" >&2
		exit 1
	fi
done

WORK="$(mktemp -d "/tmp/neo4j.$DBNAME.XXXXXX")"
SERVER_PID=""
cleanup() {
	if [ -n "$SERVER_PID" ] && kill -0 "$SERVER_PID" 2> /dev/null; then
		echo "Stopping the server..." >&2
		kill "$SERVER_PID"
		wait "$SERVER_PID" 2> /dev/null || true
	fi
	rm -rf "$WORK"
}
trap cleanup EXIT

mkdir "$WORK/conf"
cat > "$WORK/conf/neo4j.conf" <<EOF
server.directories.data=$DB
server.directories.logs=$WORK/logs
server.directories.run=$WORK/run
server.default_listen_address=127.0.0.1
server.bolt.listen_address=:$BOLT_PORT
server.http.listen_address=:$HTTP_PORT
server.https.enabled=false
server.databases.default_to_read_only=true
dbms.security.auth_enabled=false
server.memory.heap.initial_size=$HEAP
server.memory.heap.max_size=$HEAP
server.memory.pagecache.size=$PAGECACHE
EOF
export NEO4J_CONF="$WORK/conf"

echo "Starting a server on $DB..." >&2
"$NEO4J/neo4j" console > "$WORK/console.log" 2>&1 &
SERVER_PID=$!
STARTED=$SECONDS
until "$NEO4J/cypher-shell" -a "bolt://127.0.0.1:$BOLT_PORT" "RETURN 1" > /dev/null 2>&1; do
	if ! kill -0 "$SERVER_PID" 2> /dev/null || [ $((SECONDS - STARTED)) -ge "$SERVER_WAIT" ]; then
		tail -20 "$WORK/console.log" >&2
		echo "$0: the Neo4j server did not start" >&2
		exit 1
	fi
	sleep 1
done
echo "Ready. Neo4j Browser: http://localhost:$HTTP_PORT (no authentication)" >&2

STATUS=0
"$NEO4J/cypher-shell" -a "bolt://127.0.0.1:$BOLT_PORT" "$@" || STATUS=$?
exit "$STATUS"
