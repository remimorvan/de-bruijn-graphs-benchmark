import sys 

from vizitig.info import get_graph
import networkx as nx

if len(sys.argv) != 4:
    print(f"Usage: python {sys.argv[0]} vizitig_graph_name source_node maxdist")
    sys.exit(1)

G = get_graph(sys.argv[1])
source = int(sys.argv[2])
maxdist = int(sys.argv[3])

# Include the source itself, to match the SQL variant (its recursive CTE seeds
# with the source, so the source is part of its output).
res = sorted(nx.single_source_shortest_path_length(G, source, cutoff=maxdist))
print("\n".join(str(n) for n in res))