import sys

from graph_backend import get_port_graph
from port_graph import start_state, collapse_min
import networkx as nx

if len(sys.argv) != 4:
    print(f"Usage: python {sys.argv[0]} vizitig_graph_name source_node maxdist")
    sys.exit(1)

H = get_port_graph(sys.argv[1])
source = int(sys.argv[2])
maxdist = int(sys.argv[3])

# Include the source itself, to match the SQL variant (its recursive CTE seeds
# with the source, so the source is part of its output). cutoff counts hops
# in the port-state graph, which is exactly the directed-path edge count in
# the original graph (each hop crosses exactly one original edge) -- see
# port_graph.py.
dists = nx.single_source_shortest_path_length(H, start_state(source), cutoff=maxdist)
res = sorted(collapse_min(dists).items())
print("\n".join(str((node, dist)) for (node, dist) in res))
