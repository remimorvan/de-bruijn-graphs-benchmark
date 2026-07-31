import sys

from graph_backend import get_graph
import networkx as nx

if len(sys.argv) != 3:
    print(f"Usage: python {sys.argv[0]} vizitig_graph_name source_node")
    sys.exit(1)

(G, _) = get_graph(sys.argv[1])
source = int(sys.argv[2])

# Independent cross-check against reachability_oneend_path_shortestpath.py:
# heap-based Dijkstra instead of a BFS queue. Same constant-weight rationale
# as reachability_oneend_dist_dijkstra.py: all edges are unweighted here, so
# this makes that explicit rather than relying on networkx's default
# behaviour for edges with no "weight" attribute. Which path gets returned
# when several of the same length exist may differ from the BFS variant --
# see reachability_oneend_path.params's <digest-exclude>.
paths = nx.single_source_dijkstra_path(G, source, weight=lambda u, v, d: 1)
rows = ((node, ">".join(str(n) for n in path), len(path) - 1) for node, path in paths.items())
print("\n".join(str(row) for row in rows))
