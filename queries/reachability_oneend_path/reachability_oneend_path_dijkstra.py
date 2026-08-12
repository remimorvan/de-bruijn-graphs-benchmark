import sys

from graph_backend import get_port_graph
from port_graph import start_state, collapse_min_paths
import networkx as nx

if len(sys.argv) != 3:
    print(f"Usage: python {sys.argv[0]} vizitig_graph_name source_node")
    sys.exit(1)

H = get_port_graph(sys.argv[1])
source = int(sys.argv[2])

# Cross-check against the BFS variant: heap-based Dijkstra with a constant
# weight function (edges are unweighted, made explicit here). Which path
# wins among equal-length ties may differ -- see <digest-exclude> in
# reachability_oneend_path.params. Runs on the port-state graph (see
# port_graph.py) so paths are directed paths (strand-consistent), not plain
# graph paths; collapse_min_paths folds each node's (node, port) states back
# down to the shortest of the paths reaching it, as a plain node-id list.
paths = nx.single_source_dijkstra_path(H, start_state(source), weight=lambda u, v, d: 1)
rows = ((node, ">".join(str(n) for n in path), len(path) - 1)
        for node, path in collapse_min_paths(paths).items())
print("\n".join(str(row) for row in rows))
