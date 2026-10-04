"""Signed-graph logic for bidirected-path semantics.

Every node u of the DBG has two states, (u, '+') and (u, '-'): the last sign
of a bidirected path reaching u. An edge (u, v) with strand orientation
(leftsign, rightsign) becomes the single edge (u, leftsign) -> (v, rightsign),
so the bidirected paths from u are exactly the walks from (u, '+') and from
(u, '-') in the signed graph, and any nx algorithm applies unmodified; results
just need their state keys collapsed back to node ids (collapse_* below).

States are encoded as single ints (node * N_SIGNS + sign code) so the signed
graph can be stored as a plain networkdisk graph (see
export_dbs/export_signed_graph.py), like the original DBG.
"""

from collections.abc import Iterable

SIGNS = ("+", "-")
SIGN_CODE = {"+": 0, "-": 1}
CODE_SIGN = {code: sign for sign, code in SIGN_CODE.items()}
N_SIGNS = len(SIGN_CODE)

SIGNED_GRAPH_NAME = "signed_graph"

# Deliberately not "*.db": ~/.vizitig/data is also where vizitig's own graphs
# live, and vizitig.info.graphs_list() enumerates graphs there by globbing
# "*.db" -- a signed-graph file ending in .db would show up as a bogus graph
# in `vizitig info` and friends.
SIGNED_GRAPH_SUFFIX = "_signed.graphdb"

SIGNED_DATA_GRAPH_NAME = "signed_data_graph"
SIGNED_DATA_GRAPH_SUFFIX = "_signed_data.graphdb"


def signed_graph_filename(name: str) -> str:
    return f"{name}{SIGNED_GRAPH_SUFFIX}"


def signed_data_graph_filename(name: str) -> str:
    return f"{name}{SIGNED_DATA_GRAPH_SUFFIX}"


def encode_state(node: int, sign: str) -> int:
    return node * N_SIGNS + SIGN_CODE[sign]


def decode_state(state: int) -> tuple[int, str]:
    node, code = divmod(state, N_SIGNS)
    return node, CODE_SIGN[code]


def node_states(node: int) -> tuple[int, ...]:
    """(node, '+') and (node, '-'): the start states of the bidirected paths from node."""
    return tuple(encode_state(node, s) for s in SIGNS)


def signed_edge(source: int, target: int, leftsign: str, rightsign: str) -> tuple[int, int]:
    """The signed-graph edge of the DBG edge source -> target."""
    return encode_state(source, leftsign), encode_state(target, rightsign)


def collapse_min(*values_by_state: dict[int, int]) -> dict[int, int]:
    """{state: value}, ... -> {node: min value over that node's states}."""
    best: dict[int, int] = {}
    for values in values_by_state:
        for state, value in values.items():
            node, _ = decode_state(state)
            if node not in best or value < best[node]:
                best[node] = value
    return best


def collapse_nodes(states: Iterable[int]) -> set[int]:
    """Iterable of states -> set of underlying node ids."""
    return {decode_state(s)[0] for s in states}


def collapse_min_paths(*paths_by_state: dict[int, list[int]]) -> dict[int, list[int]]:
    """{state: [state, ...]}, ... -> {node: [node, ...]}, keeping the shortest
    (by hop count) of the paths reaching each node across its states."""
    best: dict[int, list[int]] = {}
    for paths in paths_by_state:
        for state, path in paths.items():
            node, _ = decode_state(state)
            if node not in best or len(path) < len(best[node]):
                best[node] = path
    return {node: [decode_state(s)[0] for s in path] for node, path in best.items()}
