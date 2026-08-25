import sys

from graph_backend import get_port_graph
from port_graph import start_state, node_states
import networkx as nx

if len(sys.argv) != 4:
    print(f"Usage: python {sys.argv[0]} vizitig_graph_name source_node target_node")
    sys.exit(1)

H = get_port_graph(sys.argv[1])
source = int(sys.argv[2])
target = int(sys.argv[3])
src_state = start_state(source)

# Runs on the port-state graph (see port_graph.py) so this is directed-path
# (strand-consistent) reachability, not plain graph reachability; target is
# reachable iff any of its (node, port) states is reachable from src_state.
reachable = source == target or any(
    t in H and nx.has_path(H, src_state, t) for t in node_states(target)
)
res = [(source, target)] if reachable else []
print("\n".join(str(n) for n in res))
