import sys

from graph_backend import get_port_graph
from port_graph import start_state, collapse_nodes
import networkx as nx

if len(sys.argv) != 3:
    print(f"Usage: python {sys.argv[0]} vizitig_graph_name source_node")
    sys.exit(1)

H = get_port_graph(sys.argv[1])
source = int(sys.argv[2])
src_state = start_state(source)

# Include the source itself, to match the SQL variant (its recursive CTE seeds
# with the source, so the source is part of its output). Runs on the
# port-state graph (see port_graph.py) so this is directed-path (strand-
# consistent) reachability, not plain graph reachability; collapse_nodes
# folds each reached (node, port) state back down to its node id.
res = collapse_nodes(nx.descendants(H, src_state) | {src_state})
print("\n".join(str(n) for n in res))
