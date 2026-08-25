from random import randint
import networkx as nx
from vizitig.info import get_graph
from vizitig.types import SubseqData


G = get_graph("chr21_k31_f1")

# Sort exons by starting position 
Exons = G.metadata.get_all_by_type("Exon")
Exons.sort(key=lambda x: x.start)

# Get the graph with no exons
# G_no_exons = G.copy_to_networkx()
# for exon in Exons:
# 	for node in G.find_all_nodes(exon):
# 		if node in G_no_exons:
# 			G_no_exons.remove_node(node)

# Get the graph with no exons
G_no_exons = G.copy_to_networkx()
nodes_exons = set()
for exon in Exons:
    nodes_exons = nodes_exons | set(G.find_all_nodes(exon))
for node in nodes_exons:
	G_no_exons.remove_node(node)

for nb_iter in range(10):
	i = randint(len(Exons) - 1)
	print(f"From {Exons[i]} to {Exons[i+1]}.")
	for startpos in G.find_all_nodes(Exons[i]):
		G_no_exons.add_node(startpos)
		for edge in G.edges:
			if (startpos == G.edges[0] and G.edges[1] in G_no_exons)\
				or (startpos == G.edges[1] and G.edges[0] in G_no_exons):
				G_no_exons.add_edge(edge)
		for endpos in G.find_all_nodes(Exons[i+1]):
			G_no_exons.add_node(endpos)
			for edge in G.edges:
					if (startpos == G.edges[0] and G.edges[1] in G_no_exons)\
						or (startpos == G.edges[1] and G.edges[0] in G_no_exons):
						G_no_exons.add_edge(edge)
			if nx.has_path(G_no_exons, startpos, endpos):
				print(f"\t {startpos}, {endpos}")
			G_no_exons.remove_node(endpos)
		G_no_exons.remove_node(startpos)