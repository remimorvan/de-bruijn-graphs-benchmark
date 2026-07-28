import sys 

from vizitig.info import get_graph
import networkx as nx

if len(sys.argv) != 3:
    print(f"Usage: python {sys.argv[0]} vizitig_graph_name source_node")
    sys.exit(1)

G_original = get_graph(sys.argv[1])
G = G_original.copy_to_networkx()
source = int(sys.argv[2])

edges = list(G.edges())
bubble_targets = []
for target in G:
	always_reach = True
	for e in edges:
		G.remove_edge(*e)
		if not nx.has_path(G, source, target):
			G.add_edge(*e)
			always_reach = False
			break
		G.add_edge(*e)
	if always_reach:
		bubble_targets.append(target)

print("\n".join(str(n) for n in bubble_targets))