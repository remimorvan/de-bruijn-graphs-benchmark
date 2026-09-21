import sys

from utils.graph_backend import get_signed_graph
from utils.signed_graph import node_states, collapse_min_paths
import networkx as nx

if len(sys.argv) != 3:
    print(f"Usage: python {sys.argv[0]} vizitig_graph_name source_node")
    sys.exit(1)

H = get_signed_graph(sys.argv[1])
source = int(sys.argv[2])

# Cross-check against the BFS variant: heap-based Dijkstra with a constant
# weight function (edges are unweighted, made explicit here). Which path
# wins among equal-length ties may differ -- see <digest-exclude> in
# reachability_oneend_path.params. Runs on the signed graph (see
# signed_graph.py) so paths are directed paths (strand-consistent), not plain
# graph paths; one search per start state of source, and collapse_min_paths
# folds each node's (node, sign) states back down to the shortest of the
# paths reaching it, as a plain node-id list.
paths = collapse_min_paths(*(
    nx.single_source_dijkstra_path(H, s, weight=lambda u, v, d: 1)
    for s in node_states(source)
))
rows = ((node, ">".join(str(n) for n in path), len(path) - 1)
        for node, path in paths.items())
print("\n".join(str(row) for row in rows))
