import sys

from graph_backend import get_graph
import networkx as nx

if len(sys.argv) != 3:
    print(f"Usage: python {sys.argv[0]} vizitig_graph_name source_node")
    sys.exit(1)

(G, _) = get_graph(sys.argv[1])
source = int(sys.argv[2])

# BFS-based: dict of {node: [node ids forming A shortest path from source]}.
# Which path gets returned when several of the same length exist is an
# implementation detail of networkx's traversal order -- see
# reachability_oneend_path.params's <digest-exclude>, which is exactly why
# only node/length (not path) are compared across engines/variants.
paths = nx.single_source_shortest_path(G, source)
rows = ((node, ">".join(str(n) for n in path), len(path) - 1) for node, path in paths.items())
print("\n".join(str(row) for row in rows))
