import sys
from collections import defaultdict
from itertools import combinations

from utils.graph_backend import get_graph, get_signed_graph
from utils.signed_graph import decode_state, node_states

if len(sys.argv) != 2:
    print(f"Usage: python {sys.argv[0]} vizitig_graph_name")
    sys.exit(1)

H = get_signed_graph(sys.argv[1])
(G, Gmeta) = get_graph(sys.argv[1])
k = Gmeta.metadata.k

# pairs of paths x -> y -> z, x -> y' -> z through unitigs of length 2k-1
middles = defaultdict(list)
for y, sequence in G.nodes(data="sequence"):
    if len(sequence) != 2 * k - 1:
        continue
    for state in node_states(y):
        for x in H.predecessors(state):
            for z in H.successors(state):
                middles[(x, z)].append(y)

res = [
    (decode_state(x)[0], decode_state(z)[0], y1, y2)
    for (x, z), ys in middles.items()
    for y1, y2 in combinations(sorted(ys), 2)
]
print("\n".join(str(r) for r in res))
