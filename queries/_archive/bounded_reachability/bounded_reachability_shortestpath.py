import sys

from utils.graph_backend import get_signed_graph
from utils.signed_graph import node_states, collapse_min
import networkx as nx

if len(sys.argv) != 4:
    print(f"Usage: python {sys.argv[0]} vizitig_graph_name source_node maxdist")
    sys.exit(1)

H = get_signed_graph(sys.argv[1])
source = int(sys.argv[2])
maxdist = int(sys.argv[3])

# Include the source itself, to match the SQL variant (its recursive CTE seeds
# with the source, so the source is part of its output). cutoff counts hops
# in the signed graph, which is exactly the bidirected-path edge count in
# the original graph (each hop crosses exactly one original edge) -- see
# signed_graph.py. One search per start state of source, keeping the minimum.
dists = collapse_min(*(
    nx.single_source_shortest_path_length(H, s, cutoff=maxdist) for s in node_states(source)
))
res = sorted(dists.items())
print("\n".join(str((node, dist)) for (node, dist) in res))
