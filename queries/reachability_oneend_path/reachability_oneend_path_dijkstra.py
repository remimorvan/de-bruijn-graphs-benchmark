import sys

from graph_backend import get_graph
import networkx as nx

if len(sys.argv) != 3:
    print(f"Usage: python {sys.argv[0]} vizitig_graph_name source_node")
    sys.exit(1)

(G, _) = get_graph(sys.argv[1])
source = int(sys.argv[2])

# Cross-check against the BFS variant: heap-based Dijkstra with a constant
# weight function (edges are unweighted, made explicit here). Which path
# wins among equal-length ties may differ -- see <digest-exclude> in
# reachability_oneend_path.params.
paths = nx.single_source_dijkstra_path(G, source, weight=lambda u, v, d: 1)
rows = ((node, ">".join(str(n) for n in path), len(path) - 1) for node, path in paths.items())
print("\n".join(str(row) for row in rows))
