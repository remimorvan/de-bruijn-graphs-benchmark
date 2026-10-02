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

if [ ! -x "$NEO4J/neo4j" ] || [ ! -x "$JAVA_HOME/bin/java" ] || [ ! -x "$CODE/tools/neo4j-venv/bin/python" ]; then
	echo "$0: Neo4j is not installed in $CODE/tools; run install/neo4j.sh" >&2
	exit 1
fi
if [ ! -d "$DB" ]; then
	echo "$0: missing $DB; run export_dbs/export_neo4j.sh $DBNAME" >&2
	exit 1
fi

exec "$CODE/tools/neo4j-venv/bin/python" "$HERE/neo4j_server.py" "$DB" \
	--bolt-port "$BOLT_PORT" --http-port "$HTTP_PORT" --heap "$HEAP" --pagecache "$PAGECACHE" --work-parent /tmp \
	-- "$NEO4J/cypher-shell" -a "{uri}" "$@"
