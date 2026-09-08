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

def relink(node):
    """Add edges between `node` and its G-neighbors already present in G_no_exons."""
    for v in G.succ[node]:
        if v in G_no_exons:
            G_no_exons.add_edge(node, v)
    for u in G.pred[node]:
        if u in G_no_exons:
            G_no_exons.add_edge(u, node)


def has_bubble(H, s, t):
    """Return whether H has at least 2 node-disjoint directed paths from s to t."""
    if s == t:
        return True
    try:
        paths = nx.node_disjoint_paths(H, s, t, cutoff=2)
        return sum(1 for _ in paths) >= 2
    except nx.NetworkXNoPath:
        return False


from datetime import datetime

datetime.now().strftime("%H:%M:%S")
for nb_iter in range(50):
    i = randint(0, len(Exons) - 2)
    print(f"From {Exons[i].id} to {Exons[i+1].id}.")
    for startpos in G.find_all_nodes(Exons[i]):
        G_no_exons.add_node(startpos)
        relink(startpos)
        for endpos in G.find_all_nodes(Exons[i+1]):
            if endpos == startpos:
                continue
            G_no_exons.add_node(endpos)
            relink(endpos)
            if has_bubble(G_no_exons, startpos, endpos):
                print(f"\t {startpos}, {endpos}")
            G_no_exons.remove_node(endpos)
        G_no_exons.remove_node(startpos)
print(datetime.now().strftime("%H:%M:%S"))