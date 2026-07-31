import sys 

from graph_backend import get_graph
import networkx as nx

if len(sys.argv) != 4:
    print(f"Usage: python {sys.argv[0]} vizitig_graph_name source_node target_node")
    sys.exit(1)

(G, _) = get_graph(sys.argv[1])
source = int(sys.argv[2])
target = int(sys.argv[3])

res = [(source, target)] if nx.has_path(G, source, target) else []
print("\n".join(str(n) for n in res))