import sys

from graph_backend import get_graph, get_port_graph
from port_graph import start_state, node_states, port_edges, sign_of_edge_data
import networkx as nx

if len(sys.argv) != 3:
    print(f"Usage: python {sys.argv[0]} vizitig_graph_name source_node")
    sys.exit(1)

(G, _) = get_graph(sys.argv[1])
H = get_port_graph(sys.argv[1]).to_undirected()  # Undirected port-graph
source = int(sys.argv[2])
src_state = start_state(source)


def is_reachable(target: int) -> bool:
    return any(nx.has_path(H, src_state, s) for s in node_states(target))


# Each original edge (u, v) becomes (<=2) port-state edges in H -- removing
# the original edge means removing exactly those, checking reachability on H
# (directed-path/strand-consistent, see port_graph.py) rather than G.
edges = list(G.edges(data=True))
bubble_targets = []
for target in G:
    always_reach = True
    for u, v, data in edges:
        leftsign, rightsign = sign_of_edge_data(data)
        h_edges = list(port_edges(u, v, leftsign, rightsign))
        H.remove_edges_from(h_edges)
        if not is_reachable(target):
            H.add_edges_from(h_edges)
            always_reach = False
            break
        H.add_edges_from(h_edges)
    if always_reach:
        bubble_targets.append(target)

print("\n".join(str(n) for n in bubble_targets))
