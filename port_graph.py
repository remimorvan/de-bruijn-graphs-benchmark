"""Shared "3-port" state-graph logic for directed-path (strand-consistent)
semantics -- see queries/queries.md's "On directed paths".

A directed path requires each edge's right sign to match the next edge's
left sign (NULL/None acting as a wildcard on either side: an unannotated
edge, or the empty path at the very start). Off-the-shelf graph algorithms
(BFS, Dijkstra, DFS, descendants, has_path...) only track "which node am I
at", not "which sign did I arrive with", so they can't express that
constraint directly.

The fix: expand every node into up to 3 states -- (node, '+'), (node, '-'),
(node, None) -- where the third means "unconstrained" (used to start a
search, and reached when following an unannotated edge). An edge (u, v)
with sign (leftsign, rightsign) becomes, in the expanded graph, one edge
(u, p) -> (v, rightsign) for every state p compatible with leftsign (p is
None, or leftsign is None, or p == leftsign). A directed path from `source`
in the original graph is then exactly a walk from (source, None) in the
expanded graph -- so any nx algorithm applies unmodified; results just need
their (node, port) state keys collapsed back to node keys (collapse_min /
collapse_nodes below).

States are encoded as single ints (node * N_CODES + port code) so the
expanded graph can be stored as a plain networkdisk graph (see
export_dbs/export_3port_graph.py), like the original DBG.
"""

PORTS = ("+", "-", None)
PORT_CODE = {"+": 0, "-": 1, None: 2}
CODE_PORT = {code: port for port, code in PORT_CODE.items()}
N_CODES = len(PORT_CODE)

PORT_GRAPH_NAME = "port_graph"
START_PORT = None

# Deliberately not "*.db": ~/.vizitig/data is also where vizitig's own graphs
# live, and vizitig.info.graphs_list() enumerates graphs there by globbing
# "*.db" -- a port-graph file ending in .db would show up as a bogus graph
# in `vizitig info` and friends.
PORT_GRAPH_SUFFIX = "_3port.graphdb"


def port_graph_filename(name: str) -> str:
    return f"{name}{PORT_GRAPH_SUFFIX}"


def encode_state(node: int, port) -> int:
    return node * N_CODES + PORT_CODE[port]


def decode_state(state: int) -> tuple:
    node, code = divmod(state, N_CODES)
    return node, CODE_PORT[code]


def compatible(port, leftsign) -> bool:
    return port is None or leftsign is None or port == leftsign


def start_state(node: int) -> int:
    return encode_state(node, START_PORT)


def node_states(node: int):
    return (encode_state(node, p) for p in PORTS)


def port_edges(source: int, target: int, leftsign, rightsign):
    """The (<=3) expanded-graph edges derived from one original edge."""
    for p in PORTS:
        if compatible(p, leftsign):
            yield encode_state(source, p), encode_state(target, rightsign)


def collapse_min(values_by_state: dict) -> dict:
    """{state: value} -> {node: min value over that node's states}."""
    best = {}
    for state, value in values_by_state.items():
        node, _ = decode_state(state)
        if node not in best or value < best[node]:
            best[node] = value
    return best


def collapse_nodes(states) -> set:
    """Iterable of states -> set of underlying node ids."""
    return {decode_state(s)[0] for s in states}


def collapse_min_paths(paths_by_state: dict) -> dict:
    """{state: [state, ...]} -> {node: [node, ...]}, keeping the shortest
    (by hop count) of the paths reaching each node across its states."""
    best = {}
    for state, path in paths_by_state.items():
        node, _ = decode_state(state)
        if node not in best or len(path) < len(best[node]):
            best[node] = path
    return {node: [decode_state(s)[0] for s in path] for node, path in best.items()}


def sign_of_edge_data(data: dict):
    """(leftsign, rightsign) for an nx edge-data dict as vizitig/networkdisk
    stores it: {"sign": "++"} etc., or no "sign" key at all for a graph
    built without `vizitig create --edge-annotation` (both None then)."""
    sign = data.get("sign")
    return (sign[0], sign[1]) if sign else (None, None)
