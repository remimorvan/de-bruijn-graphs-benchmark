"""Shared graph-loading helper for .py queries.

benchmark.py runs each .py query once per PY_ENGINES entry, controlled by
the GRAPH_BACKEND env var: "disk" (default) hands back the vizitig graph
as-is; "ram" swaps in G.copy_to_networkx(). Query scripts should import
get_graph from here instead of vizitig.info directly.
"""

import os

from vizitig.info import get_graph as _get_graph


def get_graph(name: str):
    """Returns a pair of a nx.DiGraph and a vizitig.DiGraph.
    The second one should only be used to retrieve metadata."""
    G = _get_graph(name)
    Gmeta = G
    if os.environ.get("GRAPH_BACKEND", "disk") == "ram":
        return (G.copy_to_networkx(), Gmeta)
    return (G, Gmeta)
