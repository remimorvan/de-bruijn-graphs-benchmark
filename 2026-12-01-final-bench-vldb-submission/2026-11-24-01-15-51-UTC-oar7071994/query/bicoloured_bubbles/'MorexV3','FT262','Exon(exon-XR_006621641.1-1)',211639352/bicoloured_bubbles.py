import sys
from collections import defaultdict
from collections.abc import Iterator
from functools import cache

from utils.graph_backend import get_signed_data_graph
from utils.signed_graph import decode_state, node_states

if len(sys.argv) != 6:
    print(
        f"Usage: python {sys.argv[0]} vizitig_graph_name colortop colordown region maxdepth"
    )
    sys.exit(1)

(H, meta) = get_signed_data_graph(sys.argv[1], drop={"sequences", "occurrences", "annotations"})
top, down, region = (arg.strip("'") for arg in sys.argv[2:5])
colours = (top, down)
colour_ids = [meta.metadata_ids.get(f"Color({c})") for c in colours]


@cache
def has_colours(node: int) -> tuple[bool, ...]:
    """Whether the node has colour `top`, and whether it has colour `down`."""
    data = H.nodes[node_states(node)[0]]
    return tuple(c in data for c in colour_ids)


def tagged(label: str) -> list[int]:
    """The nodes annotated with label; none if no such annotation exists."""
    metadata_id = meta.metadata_ids.get(label)
    return [] if metadata_id is None else meta.tagged(metadata_id)


endpoints = {node for node in tagged(region) if all(has_colours(node))}


def paths(source: int, c: int) -> Iterator[list[int]]:
    """The simple state paths from source to a state of an endpoint, through
    states whose node has colours[c] but not the other colour."""
    path, on_path = [source], set()
    stack = [H.successors(source)]
    while stack:
        state = next(stack[-1], None)
        if state is None:
            stack.pop()
            on_path.discard(path.pop())
            continue
        node = decode_state(state)[0]
        if node in endpoints:
            yield path + [state]
        elif state not in on_path and has_colours(node)[c] and not has_colours(node)[1 - c]:
            path.append(state)
            on_path.add(state)
            stack.append(H.successors(state))


# (source state, target state) -> the node lists of its paths, for each colour
found: defaultdict[tuple[int, int], tuple[list[list[int]], ...]] = defaultdict(lambda: ([], []))
for s in endpoints:
    for source in node_states(s):
        for c in range(2):
            for p in paths(source, c):
                nodes = [decode_state(state)[0] for state in p]
                if s < nodes[-1]:
                    found[(source, p[-1])][c].append(nodes)

res = [
    (nodes[0], nodes[-1], colours[c], "[" + ", ".join(str(n) for n in nodes) + "]")
    for lists in found.values()
    if lists[0] and lists[1]
    for c in range(2)
    for nodes in lists[c]
    if len(nodes) > 2 or any(len(other) > 2 for other in lists[1 - c])
]
print("\n".join(str(r) for r in res))
