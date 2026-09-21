import sys

from utils.graph_backend import get_signed_graph
from utils.signed_graph import node_states, collapse_min
import networkx as nx

if len(sys.argv) != 3:
    print(f"Usage: python {sys.argv[0]} vizitig_graph_name source_node")
    sys.exit(1)

H = get_signed_graph(sys.argv[1])
source = int(sys.argv[2])

# Include the source itself, to match the SQL variant (its recursive CTE seeds
# with the source, so the source is part of its output). BFS-based: dict of
# {state: dist}, already computed as a side effect of finding reachability.
# Runs on the signed graph (see signed_graph.py) so distances reflect
# directed-path (strand-consistent) semantics, not plain graph reachability;
# one search per start state of source, and collapse_min folds each node's
# (node, sign) states back down to one row per node.
dists = collapse_min(*(
    nx.single_source_shortest_path_length(H, s) for s in node_states(source)
))
print("\n".join(str((node, dist)) for node, dist in dists.items()))
