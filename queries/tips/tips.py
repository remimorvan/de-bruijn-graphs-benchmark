import sys 

from utils.graph_backend import get_graph

if len(sys.argv) != 2:
    print(f"Usage: python {sys.argv[0]} vizitig_graph_name")
    sys.exit(1)

(G, _) = get_graph(sys.argv[1])

# The graph is symmetric: neighbours are counted twice
# once as a predecessor, and once as a succesor
res = [n for n, d in G.degree() if d == 2]
print("\n".join(str(n) for n in res))