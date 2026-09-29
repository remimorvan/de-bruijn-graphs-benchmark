"""Shared graph-loading helpers for .py queries.

benchmark.py runs each .py query once per engine in {"networkdisk_signed",
"networkdisk_signed_ram"}, controlled by the GRAPH_BACKEND env var: "disk"
(default) queries the relevant graph in place; "ram" swaps in
G.copy_to_networkx() first. Two graphs are available, both loaded through
this module rather than vizitig.info/networkdisk directly:

- get_graph(name): the original DBG, as vizitig/networkdisk built it. Used
  by queries with no path/reachability semantics (tips, bicolouration).
- get_signed_graph(name): the signed graph of the same graph (see
  signed_graph.py), built ahead of time by export_dbs/export_signed_graph.py.
  Used by every reachability/bubbles query -- plain graph algorithms run
  on it directly implement directed-path (strand-consistent) semantics; see
  signed_graph.py for why, and collapse_min/collapse_nodes for turning its
  (node, sign) state keys back into node ids.
"""

import os
from typing import Any

import networkx as nx
from networkdisk.sqlite import DiGraph
from vizitig.env_var import VIZITIG_DIR  # type: ignore[import-untyped]
from vizitig.info import get_graph as _get_graph  # type: ignore[import-untyped]

from utils.signed_graph import SIGNED_GRAPH_NAME, signed_graph_filename


def get_graph(name: str) -> tuple[nx.DiGraph, Any]:
    """Returns a pair of a nx.DiGraph and a vizitig.DiGraph.
    The second one should only be used to retrieve metadata."""
    G = _get_graph(name)
    Gmeta = G
    if os.environ.get("GRAPH_BACKEND", "disk") == "ram":
        return (G.copy_to_networkx(), Gmeta)
    return (G, Gmeta)


def get_signed_graph(name: str) -> nx.DiGraph:
    """Returns the signed graph for `name` (nodes are signed_graph-encoded
    states, decodable with signed_graph.decode_state). Directed paths from
    source start at either of signed_graph.node_states(source)."""
    path = VIZITIG_DIR / "data" / signed_graph_filename(name)
    H = DiGraph(db=str(path), name=SIGNED_GRAPH_NAME)
    if os.environ.get("GRAPH_BACKEND", "disk") == "ram":
        return H.copy_to_networkx()
    return H
