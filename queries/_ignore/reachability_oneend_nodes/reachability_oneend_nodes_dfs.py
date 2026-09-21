import sys

from utils.graph_backend import get_signed_graph
from utils.signed_graph import node_states, collapse_nodes
import networkx as nx

if len(sys.argv) != 3:
    print(f"Usage: python {sys.argv[0]} vizitig_graph_name source_node")
    sys.exit(1)

H = get_signed_graph(sys.argv[1])
source = int(sys.argv[2])

# Independent cross-check against reachability_oneend_nodes_descendants.py:
# depth-first traversal instead of nx.descendants' breadth-first traversal --
# a different traversal order over the same reachable set. dfs_tree always
# includes its root (a start state of source) as a node, even with no
# outgoing edges, so no explicit union with it is needed here. Runs on the
# signed graph (see signed_graph.py) so this is directed-path (strand-
# consistent) reachability, not plain graph reachability: the union of the
# searches from both start states of source; collapse_nodes folds each
# reached (node, sign) state back down to its node id.
res = collapse_nodes(
    state for s in node_states(source) for state in nx.dfs_tree(H, s).nodes()
)
print("\n".join(str(n) for n in res))
