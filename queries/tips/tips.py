import sys
from collections import Counter

from utils.graph_backend import get_signed_data_graph
from utils.signed_graph import decode_state

if len(sys.argv) != 2:
    print(f"Usage: python {sys.argv[0]} vizitig_graph_name")
    sys.exit(1)

(H, _) = get_signed_data_graph(
    sys.argv[1], drop={"sequences", "occurrences", "colours", "annotations"}
)

# A node's degree: the degrees of its two states, summed
degree: Counter[int] = Counter()
for state, d in H.degree():
    degree[decode_state(state)[0]] += d

# The graph is symmetric: neighbours are counted twice
# once as a predecessor, and once as a succesor
res = [n for n, d in degree.items() if d == 2]
print("\n".join(str(n) for n in res))
