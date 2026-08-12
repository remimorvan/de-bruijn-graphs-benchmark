"""
Builds <db_name>_3port.graphdb: the "3-port" state-expansion of
<db_name>.sqlite's `edges` table (leftsign/rightsign), encoding directed-path
(strand-consistent) reachability as plain graph reachability -- see
port_graph.py and queries/queries.md's "On directed paths".

Persisted as a networkdisk-backed graph (like the vizitig graph itself), so
.py queries can query it live (disk-backed) or load it fully into RAM via
copy_to_networkx() -- see graph_backend.get_port_graph(). It lives in
~/.vizitig/data next to <db_name>.db, not in the exported output_dir: it's
consulted the same way the live vizitig/networkdisk graph is, not one of the
portable per-backend exports (sqlite/duckdb/csv/parquet/lbug). Its extension
is deliberately not .db -- see port_graph.PORT_GRAPH_SUFFIX.
"""
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from port_graph import PORT_GRAPH_NAME, node_states, port_edges, port_graph_filename

from networkdisk.sqlite import DiGraph
from vizitig.env_var import VIZITIG_DIR

if len(sys.argv) != 2:
    raise SyntaxError(f"Usage: python3 {sys.argv[0]} <database_name>")

db_name = sys.argv[1]
sqlite_path = VIZITIG_DIR / "data" / f"{db_name}.sqlite"
port_graph_path = VIZITIG_DIR / "data" / port_graph_filename(db_name)

# Stored as 1 ('+') / -1 ('-') / NULL (unannotated) in the SQLite `edges`
# table -- see export_sqlite.py.
SIGN_OF_VALUE = {1: "+", -1: "-", None: None}

port_graph_path.unlink(missing_ok=True)

with sqlite3.connect(sqlite_path) as conn:
    cur = conn.cursor()
    node_ids = [row[0] for row in cur.execute("SELECT name FROM nodes")]
    edge_rows = cur.execute(
        "SELECT source, target, leftsign, rightsign FROM edges"
    ).fetchall()

H = DiGraph(db=str(port_graph_path), schema=dict(node="INT"), name=PORT_GRAPH_NAME)
H.add_nodes_from(
    state for node in node_ids for state in node_states(node)
)


def edges_it():
    for source, target, leftsign, rightsign in edge_rows:
        yield from port_edges(
            source, target, SIGN_OF_VALUE[leftsign], SIGN_OF_VALUE[rightsign]
        )


H.add_edges_from(edges_it())
