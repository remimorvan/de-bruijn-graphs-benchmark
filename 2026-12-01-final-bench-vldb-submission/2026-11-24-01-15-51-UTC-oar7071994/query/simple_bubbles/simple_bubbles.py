import sys
from collections import defaultdict
from itertools import combinations

from utils.graph_backend import get_signed_data_graph
from utils.signed_graph import decode_state, node_states

if len(sys.argv) != 2:
    print(f"Usage: python {sys.argv[0]} vizitig_graph_name")
    sys.exit(1)

(H, meta) = get_signed_data_graph(sys.argv[1], drop={"occurrences", "colours", "annotations"})
k = meta.k

# pairs of paths x -> y -> z, x -> y' -> z through unitigs of length 2k-1
middles = defaultdict(list)
for y_state, sequence in H.nodes(data="sequence"):
    y, sign = decode_state(y_state)
    if sign != "+" or len(sequence) != 2 * k - 1:
        continue
    for state in node_states(y):
        for x in H.predecessors(state):
            if x == state:
                continue
            for z in H.successors(state):
                if z != state and z != x:
                    middles[(x, z)].append(y)

res = [
    (decode_state(x)[0], decode_state(z)[0], y1, y2)
    for (x, z), ys in middles.items()
    if decode_state(x)[0] <= decode_state(z)[0]
    for y1, y2 in combinations(sorted(ys), 2)
    if y1 < y2
]
print("\n".join(str(r) for r in res))
