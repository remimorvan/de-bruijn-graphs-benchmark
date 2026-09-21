import sys

from utils.graph_backend import get_signed_graph
from utils.signed_graph import node_states
import networkx as nx

if len(sys.argv) != 4:
    print(f"Usage: python {sys.argv[0]} vizitig_graph_name source_node target_node")
    sys.exit(1)

H = get_signed_graph(sys.argv[1])
source = int(sys.argv[2])
target = int(sys.argv[3])

# Runs on the signed graph (see signed_graph.py) so this is directed-path
# (strand-consistent) reachability, not plain graph reachability; target is
# reachable iff any of its (node, sign) states is reachable from any start
# state of source.
reachable = source == target or any(
    nx.has_path(H, s, t) for s in node_states(source) for t in node_states(target)
)
res = [(source, target)] if reachable else []
print("\n".join(str(n) for n in res))
