import sys

from graph_backend import get_port_graph
from port_graph import start_state, collapse_min
import networkx as nx

if len(sys.argv) != 3:
    print(f"Usage: python {sys.argv[0]} vizitig_graph_name source_node")
    sys.exit(1)

H = get_port_graph(sys.argv[1])
source = int(sys.argv[2])

# Include the source itself, to match the SQL variant (its recursive CTE seeds
# with the source, so the source is part of its output). BFS-based: dict of
# {state: dist}, already computed as a side effect of finding reachability.
# Runs on the port-state graph (see port_graph.py) so distances reflect
# directed-path (strand-consistent) semantics, not plain graph reachability;
# collapse_min folds each node's (node, port) states back down to one row
# per node.
dists = nx.single_source_shortest_path_length(H, start_state(source))
print("\n".join(str((node, dist)) for node, dist in collapse_min(dists).items()))
