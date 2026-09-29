"""
Builds <db_name>_signed.graphdb: the signed graph of <db_name>.sqlite's
`edges` table (leftsign/rightsign), encoding directed-path (strand-consistent)
reachability as plain graph reachability -- see signed_graph.py and
queries/queries.md's "On directed paths".

Persisted as a networkdisk-backed graph (like the vizitig graph itself), so
.py queries can query it live (disk-backed) or load it fully into RAM via
copy_to_networkx() -- see graph_backend.get_signed_graph(). It lives in
~/.vizitig/data next to <db_name>.db, not in the exported dbs/: it's
consulted the same way the live vizitig/networkdisk graph is, not one of the
portable per-backend exports (sqlite/duckdb/csv/parquet). Its extension is
deliberately not .db -- see signed_graph.SIGNED_GRAPH_SUFFIX.
"""
import contextlib
import itertools
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from utils.signed_graph import SIGNED_GRAPH_NAME, node_states, signed_edge, signed_graph_filename

from networkdisk.sqlite import DiGraph
from vizitig.env_var import VIZITIG_DIR  # type: ignore[import-untyped]

if len(sys.argv) != 2:
    raise SyntaxError(f"Usage: python3 {sys.argv[0]} <database_name>")

db_name = sys.argv[1]
sqlite_path = VIZITIG_DIR / "data" / f"{db_name}.sqlite"
signed_graph_path = VIZITIG_DIR / "data" / signed_graph_filename(db_name)

# Stored as 1 ('+') / -1 ('-') in the SQLite `edges` table -- see export_sqlite.py.
SIGN_OF_VALUE = {1: "+", -1: "-"}

NODE_BATCH_SIZE = 100_000

if not sqlite_path.exists():
    raise SystemExit(f"{sqlite_path} does not exist -- run export_sqlite.py first")

signed_graph_path.unlink(missing_ok=True)

# Read-only, so a missing or unreadable file fails instead of being created
# empty here and failing on the first query.
with contextlib.closing(
    sqlite3.connect(f"{sqlite_path.resolve().as_uri()}?mode=ro", uri=True)
) as conn:
    cur = conn.cursor()
    node_ids = [row[0] for row in cur.execute("SELECT node FROM nodes")]
    edge_rows = cur.execute(
        "SELECT source, target, leftsign, rightsign FROM edges"
    ).fetchall()

H = DiGraph(db=str(signed_graph_path), schema=dict(node="INT"), name=SIGNED_GRAPH_NAME)
for batch in itertools.batched(
    (state for node in node_ids for state in node_states(node)), NODE_BATCH_SIZE
):
    H.add_nodes_from(list(batch))
H.add_edges_from(
    signed_edge(source, target, SIGN_OF_VALUE[leftsign], SIGN_OF_VALUE[rightsign])
    for source, target, leftsign, rightsign in edge_rows
)
