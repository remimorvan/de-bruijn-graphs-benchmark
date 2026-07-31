import sys

from graph_backend import get_graph
import networkx as nx

if len(sys.argv) != 3:
    print(f"Usage: python {sys.argv[0]} vizitig_graph_name source_node")
    sys.exit(1)

(G, _) = get_graph(sys.argv[1])
source = int(sys.argv[2])

# Independent cross-check against reachability_oneend_nodes_descendants.py:
# depth-first traversal instead of nx.descendants' breadth-first traversal --
# a different traversal order over the same reachable set. dfs_tree always
# includes its root (source) as a node, even with no outgoing edges, so no
# explicit union with {source} is needed here.
res = nx.dfs_tree(G, source).nodes()
print("\n".join(str(n) for n in res))
