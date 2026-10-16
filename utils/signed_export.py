"""The signed data graph of a vizitig graph: the signed graph (signed_graph.py),
each state carrying its node's data with vzgraph.py's keys, plus k and the
metadata names and types; compacted (compact.py). Read by vzgraph.VzSignedDiGraph.
"""

import itertools
import json
import os
import sqlite3
import sys
from pathlib import Path

from networkdisk.sqlite import DiGraph

from utils.compact import compact_sqlite
from utils.signed_graph import node_states, signed_edge
from utils.vzgraph import SIGNED_DATA_GRAPH_NAME, VzDiGraph, decode_key

NODE_BATCH_SIZE = 100_000


def export_signed(db_path: Path, out_path: Path) -> None:
    """Writes the signed data graph of the vizitig graph at `db_path` to
    `out_path`; the graph must be directed and built with --edge-annotation."""
    if not db_path.exists():
        raise FileNotFoundError(db_path)
    if out_path.resolve() == db_path.resolve():
        raise ValueError(f"{out_path} is the vizitig graph itself")
    G = VzDiGraph(db_path)
    partial_path = out_path.with_name(f"{out_path.name}.partial")
    partial_path.unlink(missing_ok=True)
    H = None
    try:
        unsigned = G.conn.execute(
            f"SELECT COUNT(*) FROM {G.t_edges} LEFT JOIN {G.t_edge_data}"
            f" ON {G.t_edge_data}.id = {G.t_edges}.id AND {G.t_edge_data}.key = '\"sign\"'"
            f" WHERE {G.t_edge_data}.id IS NULL"
        ).fetchone()[0]
        if unsigned:
            raise ValueError(f"{db_path}: {unsigned} edges have no sign (build with --edge-annotation)")
        H = DiGraph(db=str(partial_path), schema={"node": "INT"}, name=SIGNED_DATA_GRAPH_NAME)
        rows = G.conn.execute(
            f"SELECT {G.t_nodes}.name, {G.t_node_data}.key, {G.t_node_data}.value"
            f" FROM {G.t_nodes} LEFT JOIN {G.t_node_data} ON {G.t_node_data}.name = {G.t_nodes}.name"
            f" ORDER BY {G.t_nodes}.name"
        )
        states = (
            (state, data)
            for node, node_rows in itertools.groupby(rows, key=lambda row: row[0])
            for data in [{decode_key(raw): value for _, raw, value in node_rows if raw is not None}]
            for state in node_states(node)
        )
        while batch := list(itertools.islice(states, NODE_BATCH_SIZE)):
            H.add_nodes_from(batch)
        # vizitig's edge sign, e.g. "+-": the signs of the source and the target.
        H.add_edges_from(
            signed_edge(source, target, *json.loads(sign))
            for source, target, sign in G.conn.execute(
                f"SELECT source, target, {G.t_edge_data}.value FROM {G.t_edges}"
                f" JOIN {G.t_edge_data} ON {G.t_edge_data}.id = {G.t_edges}.id"
                f" AND {G.t_edge_data}.key = '\"sign\"'"
            )
        )
        H.graph.update({"k": G.k, "metadata_names": G.metadata_names,
                        "metadata_types": G.metadata_types})
    except BaseException:
        if H is not None:
            H.helper.close()
        partial_path.unlink(missing_ok=True)
        raise
    finally:
        G.close()
    H.helper.close()
    try:
        compact_sqlite(partial_path)
    except (sqlite3.Error, OSError, ValueError) as e:
        print(f"Warning: {out_path} is kept uncompacted: {e}", file=sys.stderr)
    os.replace(partial_path, out_path)
