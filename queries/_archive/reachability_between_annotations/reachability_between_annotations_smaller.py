import sys
from collections.abc import Callable
from functools import cache
from heapq import heappop, heappush
from itertools import count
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


SOURCE, SINK = -1, -2  # virtual states; real states are ≥ 0


def weight(u: int, v: int, _) -> int | None:
    """Nucleobases added by the unitig u to a path u -> v (all of u's if v is SINK, none if u is SOURCE);
    None if the step is forbidden."""
    # Third unnamed parameter is here for compatibility with networkx.
    if u == SOURCE:
        return 0
    if v == SINK:
        return unitig(decode_state(u)[0])[2]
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


class _WithEnds:
    """The adjacency `adj`, plus the neighbours `extra[state]` of each state in `extra`."""

    def __init__(self, adj: Any, extra: dict[int, dict[int, dict]]):
        self._adj = adj
        self._extra = extra

    def __getitem__(self, state: int) -> Any:
        extra = self._extra.get(state, {})
        if state in (SOURCE, SINK):
            return extra
        return {**self._adj[state], **extra} if extra else self._adj[state]


class WithEnds:
    """H, plus edges SOURCE -> s for s in `starts` and r -> SINK for r in `ends`."""

    def __init__(self, H: Any, starts: list[int], ends: list[int]):
        self._H = H
        self._succ = _WithEnds(H._succ, {SOURCE: {s: {} for s in starts}} | {r: {SINK: {}} for r in ends})
        self._pred = _WithEnds(H._pred, {SINK: {r: {} for r in ends}} | {s: {SOURCE: {}} for s in starts})

    def __contains__(self, state: object) -> bool:
        return state in (SOURCE, SINK) or state in self._H

    def is_directed(self) -> bool:
        return True


# Copy of networkx 2.8's bidirectional_dijkstra, modified to keep only the
# distances, not the paths, to take `weight` as a function, and to expand
# the side with fewer reached, unsettled nodes.
# Copyright (C) 2004-2022, NetworkX Developers, 3-clause BSD licence
def bidirectional_dijkstra_length(G: Any, source: int, target: int, weight: Callable[[int, int, Any], int | None]) -> int:
    """Length of a shortest path from source to target; raises nx.NetworkXNoPath if there is none."""
    if source not in G or target not in G:
        msg = f"Either source {source} or target {target} is not in G"
        raise nx.NodeNotFound(msg)

    if source == target:
        return 0

    push = heappush
    pop = heappop
    # Init:  [Forward, Backward]
    dists: list[dict[int, int]] = [{}, {}]  # dictionary of final distances
    fringe: list[list[tuple[int, int, int]]] = [[], []]  # heap of (distance, node) for choosing node to expand
    seen = [{source: 0}, {target: 0}]  # dict of distances to seen nodes
    c = count()
    # initialize fringe heap
    push(fringe[0], (0, next(c), source))
    push(fringe[1], (0, next(c), target))
    # neighs for extracting correct neighbor information
    if G.is_directed():
        neighs = [G._succ, G._pred]
    else:
        neighs = [G._adj, G._adj]
    # length of the shortest discovered path
    finaldist: int | None = None
    while fringe[0] and fringe[1]:
        # choose direction: the side with fewer reached, unsettled nodes, forward on ties
        # dir == 0 is forward direction and dir == 1 is back
        dir = 0 if len(seen[0]) - len(dists[0]) <= len(seen[1]) - len(dists[1]) else 1
        # extract closest to expand
        (dist, _, v) = pop(fringe[dir])
        if v in dists[dir]:
            # Shortest path to v has already been found
            continue
        # update distance
        dists[dir][v] = dist  # equal to seen[dir][v]
        if v in dists[1 - dir]:
            # if we have scanned v in both directions we are done
            # we have now discovered the shortest path
            assert finaldist is not None
            return finaldist

        for w, d in neighs[dir][v].items():
            # weight(v, w, d) for forward and weight(w, v, d) for back direction
            cost = weight(v, w, d) if dir == 0 else weight(w, v, d)
            if cost is None:
                continue
            vwLength = dists[dir][v] + cost
            if w in dists[dir]:
                if vwLength < dists[dir][w]:
                    raise ValueError("Contradictory paths found: negative weights?")
            elif w not in seen[dir] or vwLength < seen[dir][w]:
                # relaxing
                seen[dir][w] = vwLength
                push(fringe[dir], (vwLength, next(c), w))
                if w in seen[0] and w in seen[1]:
                    # see if this path is better than the already
                    # discovered shortest path
                    totaldist = seen[0][w] + seen[1][w]
                    if finaldist is None or finaldist > totaldist:
                        finaldist = totaldist
    if finaldist is not None:
        return finaldist
    raise nx.NetworkXNoPath(f"No path between {source} and {target}.")


seeds = [s for node in tagged(left) for s in node_states(node)]
ends = [r for node in tagged(right) for r in node_states(node)]
# Length of a shortest path from SOURCE to SINK: that of a path ending in r, plus the unitig r itself.
try:
    res = [bidirectional_dijkstra_length(WithEnds(H, seeds, ends), SOURCE, SINK, weight)]
except nx.NetworkXNoPath:
    res = []
print("\n".join(str(n) for n in res))
