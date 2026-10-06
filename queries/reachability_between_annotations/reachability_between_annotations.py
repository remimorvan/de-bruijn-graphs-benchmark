import sys
from functools import cache
from typing import Any

import networkx as nx

from utils.graph_backend import get_signed_data_graph
from utils.signed_graph import decode_state, node_states

if len(sys.argv) != 6:
    print(
        f"Usage: python {sys.argv[0]} vizitig_graph_name left right block maxdepth"
    )
    sys.exit(1)

(H, meta) = get_signed_data_graph(sys.argv[1], drop={"occurrences", "colours"})
k = meta.k
left, right, block = (arg.strip("'") for arg in sys.argv[2:5])


@cache
def unitig(node: int) -> tuple[set[str], set[str], int]:
    """Return the annotations of the inputnode, as "Type(id)" strings, their types, and its sequence length."""
    data: dict[Any, Any] = H.nodes[node_states(node)[0]]
    metas = [m for m in data if isinstance(m, int) and meta.metadata_types[m] != "Color"]
    labels: set[str] = {meta.metadata_names[m] for m in metas}
    types: set[str] = {meta.metadata_types[m] for m in metas}
    return labels, types, len(data["sequence"])


def is_right(node: int) -> bool:
    """Returns whether the node is annotated with `right`."""
    return right in unitig(node)[0]


def weight(u: int, v: int, _) -> int | None:
    """Nucleobases added by the unitig u to a path u -> v; None if the step is forbidden."""
    # Third unnamed parameter is here for compatibility with networkx.
    u, v = decode_state(u)[0], decode_state(v)[0]
    if is_right(u):
        return None
    if not is_right(v) and block in unitig(v)[1]:
        return None
    return unitig(u)[2] - k + 1


def tagged(label: str) -> list[int]:
    """The nodes annotated with label; none if no such annotation exists."""
    metadata_id = meta.metadata_ids.get(label)
    return [] if metadata_id is None else meta.tagged(metadata_id)


seeds = [s for node in tagged(left) for s in node_states(node)]
dists = nx.multi_source_dijkstra_path_length(H, seeds, weight=weight) if seeds else {}
# Length of a path ending in node: its distance from the seeds, plus the unitig node itself.
lengths = [
    d + unitig(node)[2]
    for s, d in dists.items()
    if is_right(node := decode_state(s)[0])
]
res = [min(lengths)] if lengths else []
print("\n".join(str(n) for n in res))
