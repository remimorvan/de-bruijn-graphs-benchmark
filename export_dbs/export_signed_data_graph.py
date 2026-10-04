"""
Builds <db_name>_signed_data.graphdb: the signed graph of the vizitig graph
<db_name>.db (see signed_graph.py), each state carrying its node's data with
graph_backend's keys ("sequence", "occurence", metadata ids). Read with
graph_backend.get_signed_data_graph(). Written next to <db_name>.db, or to
<output_path> if given.
"""
import itertools
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from utils.graph_backend import _connect, decode_key
from utils.signed_graph import (
    SIGNED_DATA_GRAPH_NAME,
    node_states,
    signed_data_graph_filename,
    signed_edge,
)

from networkdisk.sqlite import DiGraph
from vizitig.env_var import VIZITIG_DIR  # type: ignore[import-untyped]

if len(sys.argv) not in (2, 3):
    raise SyntaxError(f"Usage: python3 {sys.argv[0]} <database_name> [<output_path>]")

db_name = sys.argv[1]
vizitig_path = VIZITIG_DIR / "data" / f"{db_name}.db"
output_path = (
    Path(sys.argv[2]) if len(sys.argv) == 3
    else VIZITIG_DIR / "data" / signed_data_graph_filename(db_name)
)
partial_path = output_path.with_name(f"{output_path.name}.partial")

NODE_BATCH_SIZE = 100_000

if not vizitig_path.exists():
    raise SystemExit(f"{vizitig_path} does not exist")
if output_path.resolve() == vizitig_path.resolve():
    raise SystemExit(f"{output_path} is the vizitig graph itself")

partial_path.unlink(missing_ok=True)

with _connect(vizitig_path) as conn:
    unsigned = conn.execute(
        "SELECT COUNT(*) FROM edges1 LEFT JOIN edge_data1"
        " ON edge_data1.id = edges1.id AND edge_data1.key = '\"sign\"'"
        " WHERE edge_data1.id IS NULL"
    ).fetchone()[0]
    if unsigned:
        raise SystemExit(f"{vizitig_path}: {unsigned} edges have no sign")

    H = DiGraph(db=str(partial_path), schema=dict(node="INT"), name=SIGNED_DATA_GRAPH_NAME)
    rows = conn.execute(
        "SELECT nodes1.name, node_data1.key, node_data1.value"
        " FROM nodes1 LEFT JOIN node_data1 ON node_data1.name = nodes1.name"
        " ORDER BY nodes1.name"
    )
    states = (
        (state, data)
        for node, node_rows in itertools.groupby(rows, key=lambda row: row[0])
        for data in [{decode_key(raw): value for _, raw, value in node_rows if raw is not None}]
        for state in node_states(node)
    )
    for batch in itertools.batched(states, NODE_BATCH_SIZE):
        H.add_nodes_from(list(batch))
    # vizitig's edge sign, e.g. "+-": the signs of the source and the target.
    H.add_edges_from(
        signed_edge(source, target, *json.loads(sign))
        for source, target, sign in conn.execute(
            "SELECT source, target, edge_data1.value FROM edges1 JOIN edge_data1"
            " ON edge_data1.id = edges1.id AND edge_data1.key = '\"sign\"'"
        )
    )
    H.helper.close()

os.replace(partial_path, output_path)
