import sys

from graph_backend import get_port_graph
from port_graph import start_state, collapse_min
import networkx as nx

if len(sys.argv) != 3:
    print(f"Usage: python {sys.argv[0]} vizitig_graph_name source_node")
    sys.exit(1)

H = get_port_graph(sys.argv[1])
source = int(sys.argv[2])

# Cross-check via relaxation-based Bellman-Ford (O(V*E), deliberately
# included as a slower benchmark contrast to the BFS/Dijkstra variants).
# Constant weight function makes unweighted edges explicit; includes the
# source itself (dist 0), matching the SQL variant. Runs on the port-state
# graph (see port_graph.py) so distances reflect directed-path (strand-
# consistent) semantics, not plain graph reachability; collapse_min folds
# each node's (node, port) states back down to one row per node.
dists = nx.single_source_bellman_ford_path_length(H, start_state(source), weight=lambda u, v, d: 1)
print("\n".join(str((node, dist)) for node, dist in collapse_min(dists).items()))
