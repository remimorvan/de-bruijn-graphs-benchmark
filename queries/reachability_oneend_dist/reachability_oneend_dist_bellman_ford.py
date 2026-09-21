import sys

from utils.graph_backend import get_signed_graph
from utils.signed_graph import node_states, collapse_min
import networkx as nx

if len(sys.argv) != 3:
    print(f"Usage: python {sys.argv[0]} vizitig_graph_name source_node")
    sys.exit(1)

H = get_signed_graph(sys.argv[1])
source = int(sys.argv[2])

# Cross-check via relaxation-based Bellman-Ford (O(V*E), deliberately
# included as a slower benchmark contrast to the BFS/Dijkstra variants).
# Constant weight function makes unweighted edges explicit; includes the
# source itself (dist 0), matching the SQL variant. Runs on the signed
# graph (see signed_graph.py) so distances reflect directed-path (strand-
# consistent) semantics, not plain graph reachability; one search per start
# state of source, and collapse_min folds each node's (node, sign) states
# back down to one row per node.
dists = collapse_min(*(
    nx.single_source_bellman_ford_path_length(H, s, weight=lambda u, v, d: 1)
    for s in node_states(source)
))
print("\n".join(str((node, dist)) for node, dist in dists.items()))
