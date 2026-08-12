"""Shared graph-loading helpers for .py queries.

benchmark.py runs each .py query once per engine in {"networkdisk_3port",
"networkdisk_3port_ram"}, controlled by the GRAPH_BACKEND env var: "disk"
(default) queries the relevant graph in place; "ram" swaps in
G.copy_to_networkx() first. Two graphs are available, both loaded through
this module rather than vizitig.info/networkdisk directly:

- get_graph(name): the original DBG, as vizitig/networkdisk built it. Used
  by queries with no path/reachability semantics (tips, bicolouration).
- get_port_graph(name): the "3-port" state-expansion of the same graph (see
  port_graph.py), built ahead of time by export_dbs/export_3port_graph.py.
  Used by every reachability/bubbles query -- plain graph algorithms run
  on it directly implement directed-path (strand-consistent) semantics; see
  port_graph.py for why, and collapse_min/collapse_nodes for turning its
  (node, port) state keys back into node ids.
"""

import os

from networkdisk.sqlite import DiGraph
from vizitig.env_var import VIZITIG_DIR
from vizitig.info import get_graph as _get_graph

from port_graph import PORT_GRAPH_NAME, port_graph_filename


def get_graph(name: str):
    """Returns a pair of a nx.DiGraph and a vizitig.DiGraph.
    The second one should only be used to retrieve metadata."""
    G = _get_graph(name)
    Gmeta = G
    if os.environ.get("GRAPH_BACKEND", "disk") == "ram":
        return (G.copy_to_networkx(), Gmeta)
    return (G, Gmeta)


def get_port_graph(name: str):
    """Returns the 3-port state-expansion graph for `name` (nodes are
    port_graph-encoded states, decodable with port_graph.decode_state).
    Start a directed-path search from port_graph.start_state(source)."""
    path = VIZITIG_DIR / "data" / port_graph_filename(name)
    H = DiGraph(db=str(path), name=PORT_GRAPH_NAME)
    if os.environ.get("GRAPH_BACKEND", "disk") == "ram":
        return H.copy_to_networkx()
    return H
