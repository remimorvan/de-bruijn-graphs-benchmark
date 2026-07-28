import sys 

from vizitig.info import get_graph

if len(sys.argv) != 4:
    print(f"Usage: python {sys.argv[0]} vizitig_graph_name color1 color2")
    sys.exit(1)

G = get_graph(sys.argv[1])

# The graph is symmetric: neighbours are counted twice
# once as a predecessor, and once as a succesor
c1 = [c for c in G.metadata.get_all_by_type("Color") if c.id == sys.argv[2]][0]
c2 = [c for c in G.metadata.get_all_by_type("Color") if c.id == sys.argv[3]][0]
s1 = set(G.find_all_nodes(c1))
s2 = set(G.find_all_nodes(c2))
res = [x for x in s1 if x in s2]
assert(all(res[i] <= res[i+1] for i in range(len(res) - 1)))
print("\n".join(str(n) for n in res))