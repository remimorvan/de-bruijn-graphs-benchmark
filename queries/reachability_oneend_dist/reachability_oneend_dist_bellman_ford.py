import sys

from graph_backend import get_graph
import networkx as nx

if len(sys.argv) != 3:
    print(f"Usage: python {sys.argv[0]} vizitig_graph_name source_node")
    sys.exit(1)

(G, _) = get_graph(sys.argv[1])
source = int(sys.argv[2])

# Independent cross-check against reachability_oneend_dist_shortestpath.py and
# reachability_oneend_dist_dijkstra.py: relaxation-based Bellman-Ford instead
# of a BFS queue or a priority queue -- a genuinely different algorithm
# family, deliberately included despite its worse complexity (O(V*E) here vs
# O(V+E) for BFS) as a benchmark contrast, the same way bounded_reachability
# contrasts a recursive CTE against a deliberately inefficient join chain.
# Same constant-weight rationale as the Dijkstra variant: all edges are
# unweighted, so this makes that explicit rather than relying on networkx's
# default behaviour for edges with no "weight" attribute. Includes the source
# itself (dist 0), matching the SQL variant's recursive CTE, which seeds with it.
dists = nx.single_source_bellman_ford_path_length(G, source, weight=lambda u, v, d: 1)
print("\n".join(str((node, dist)) for node, dist in dists.items()))
