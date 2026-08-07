import sys

from graph_backend import get_graph
import networkx as nx

if len(sys.argv) != 3:
    print(f"Usage: python {sys.argv[0]} vizitig_graph_name source_node")
    sys.exit(1)

(G, _) = get_graph(sys.argv[1])
source = int(sys.argv[2])

# Cross-check via relaxation-based Bellman-Ford (O(V*E), deliberately
# included as a slower benchmark contrast to the BFS/Dijkstra variants).
# Constant weight function makes unweighted edges explicit; includes the
# source itself (dist 0), matching the SQL variant.
dists = nx.single_source_bellman_ford_path_length(G, source, weight=lambda u, v, d: 1)
print("\n".join(str((node, dist)) for node, dist in dists.items()))
