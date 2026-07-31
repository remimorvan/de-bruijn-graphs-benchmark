"""Shared graph-loading helper for vizitig-engine (.py) queries.

benchmark.py runs every .py query once per PY_ENGINES entry (see
benchmark.py): once against the graph object vizitig hands back directly
(backed by SQLite on disk, via networkdisk), and once against
G.copy_to_networkx() (a plain networkx graph materialized in RAM) -- to
compare the two without duplicating each query's actual logic into a second
script. Which one a given run gets is controlled by the GRAPH_BACKEND
environment variable, set by benchmark.py in the subprocess it launches:
"disk" (or unset, e.g. when running a query file directly by hand) keeps the
vizitig object as-is; "ram" swaps in the in-memory copy.

Query scripts should import get_graph from here instead of vizitig.info.
"""

import os

from vizitig.info import get_graph as _get_graph


def get_graph(name: str):
    """Returns a pair of a nx.DiGrpah and a vizitig.DiGraph.
    The second one should only be used to retrieve metadata."""
    G = _get_graph(name)
    Gmeta = G
    if os.environ.get("GRAPH_BACKEND", "disk") == "ram":
        return (G.copy_to_networkx(), Gmeta)
    return (G, Gmeta)
