import sys 

from graph_backend import get_graph
import networkx as nx

if len(sys.argv) != 3:
    print(f"Usage: python {sys.argv[0]} vizitig_graph_name source_node")
    sys.exit(1)

(G, _) = get_graph(sys.argv[1])
source = int(sys.argv[2])

# Independent cross-check against reachability_oneend_dist_shortestpath.py:
# heap-based Dijkstra instead of a BFS queue. All edges are unweighted here,
# so "distance" should mean the same thing (number of edges) as the BFS
# variant -- an explicit constant weight function makes that unweighted-ness
# a visible fact of this file, rather than relying on networkx's default
# behaviour for edges with no "weight" attribute. Includes the source itself
# (dist 0), matching the SQL variant's recursive CTE, which seeds with it.
dists = nx.single_source_dijkstra_path_length(G, source, weight=lambda u, v, d: 1)
print("\n".join(str((node, dist)) for node, dist in dists.items()))