import sys

from graph_backend import get_port_graph
from port_graph import start_state, collapse_nodes
import networkx as nx

if len(sys.argv) != 3:
    print(f"Usage: python {sys.argv[0]} vizitig_graph_name source_node")
    sys.exit(1)

H = get_port_graph(sys.argv[1])
source = int(sys.argv[2])

# Independent cross-check against reachability_oneend_nodes_descendants.py:
# depth-first traversal instead of nx.descendants' breadth-first traversal --
# a different traversal order over the same reachable set. dfs_tree always
# includes its root (source's start state) as a node, even with no outgoing
# edges, so no explicit union is needed here. Runs on the port-state graph
# (see port_graph.py) so this is directed-path (strand-consistent)
# reachability, not plain graph reachability; collapse_nodes folds each
# reached (node, port) state back down to its node id.
res = collapse_nodes(nx.dfs_tree(H, start_state(source)).nodes())
print("\n".join(str(n) for n in res))
