"""Read-only graphs over vizitig's networkdisk files and the signed graph's
SQLite file, queried with plain sqlite3.

VzDiGraph and VzGraph read a vizitig graph (`<name>.db`); VzSignedDiGraph
reads a signed data graph built by export_dbs/export_signed_data_graph.py
(NetworkDisk, disabled); SignedSqliteGraph reads `<name>_signed.sqlite`, built
by export_dbs/export_signed_sqlite.py. They expose the
read part of networkx's API (nodes, degree, adjacency) and answer each call
with one SQL query, without loading the graph; to_networkx() copies it into
memory.

Node data keys are "sequence", "occurence" (none in SignedSqliteGraph), and
for each metadata its id (an int: vizitig's offset, or SignedSqliteGraph's
numbering), named by `metadata_names`. `drop` names the kinds of
node data (NODE_DATA_KINDS) left out; to_networkx() also takes DATA_KINDS's
edge kinds.
"""

from __future__ import annotations

import gc
import json
import sqlite3
from collections.abc import Callable, Iterable, Iterator, Mapping
from contextlib import closing
from functools import cached_property
from pathlib import Path
from typing import Any

import networkx as nx

from vizitig import compatible_versions  # type: ignore[import-untyped]
from vizitig.errors import IncompatibleViziGraph  # type: ignore[import-untyped]

from utils.signed_graph import N_SIGNS, SIGN_CODE, decode_state, encode_state

NODE_DATA_KINDS = frozenset({"sequences", "occurrences", "colours", "annotations"})
DATA_KINDS = NODE_DATA_KINDS | {"edge_signs", "edges"}

# vizitig's raw node_data keys: -1, -2, and -(id + 10) for metadata id.
RAW_KEY_NAMES = {-1: "sequence", -2: "occurence"}
NAMED_RAW_KEYS = {name: raw for raw, name in RAW_KEY_NAMES.items()}
METADATA_RAW_OFFSET = 10

def decode_key(raw: int) -> str | int:
    if raw <= -METADATA_RAW_OFFSET:
        return -raw - METADATA_RAW_OFFSET
    if raw in RAW_KEY_NAMES:
        return RAW_KEY_NAMES[raw]
    raise ValueError(f"unknown vizitig node data key {raw}")


def encode_key(key: str | int) -> int:
    if isinstance(key, str):
        return NAMED_RAW_KEYS[key]
    return -key - METADATA_RAW_OFFSET


def check_drop(
    drop: Iterable[str], allowed: frozenset[str] = DATA_KINDS
) -> frozenset[str]:
    if isinstance(drop, str):
        raise TypeError(f"drop must be a collection of kinds, not the string {drop!r}")
    drop = frozenset(drop)
    if not drop <= allowed:
        raise ValueError(
            f"cannot drop {sorted(drop - allowed)}; allowed: {sorted(allowed)}"
        )
    return drop


def connect(path: Path | str) -> sqlite3.Connection:
    """A read-only connection; fails if `path` does not exist."""
    return sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro", uri=True)


class _Adjacency(Mapping):
    """node -> {neighbour: edge data}, one SQL query per lookup."""

    def __init__(self, graph: _VzBase, neighbours_sql: str, n_params: int):
        self._graph = graph
        self._sql = neighbours_sql
        self._n_params = n_params

    def __getitem__(self, node: int) -> dict[int, dict[str, Any]]:
        g = self._graph
        res: dict[int, dict[str, Any]] = {}
        for neighbour, key, value in g.conn.execute(
            self._sql, (node,) * self._n_params
        ):
            data = res.setdefault(neighbour, {})
            if key is not None:
                data[json.loads(key)] = json.loads(value)
        if not res and node not in g:
            raise KeyError(node)
        return res

    def __iter__(self) -> Iterator[int]:
        return iter(self._graph)

    def __len__(self) -> int:
        return len(self._graph)


class _NodeView:
    def __init__(self, graph: _VzBase):
        self._graph = graph

    def __getitem__(self, node: int) -> dict[str | int, Any]:
        g = self._graph
        rows = g.conn.execute(
            f"SELECT key, value FROM {g.t_node_data} WHERE name = ? AND ({g.kept_condition})",
            (node, *g.kept_params),
        )
        res = {g.decode_stored_key(k): g.decode_stored_value(v) for k, v in rows}
        if not res and node not in g:
            raise KeyError(node)
        return res

    def __call__(
        self, data: str | int | bool = False, default: Any = None
    ) -> Iterator[Any]:
        g = self._graph
        if data is False:
            return iter(g)
        if data is True:
            return ((n, self[n]) for n in g)
        if data not in g.kept_keys(data):
            return ((n, default) for n in g)
        rows = g.conn.execute(
            f"SELECT {g.t_nodes}.name, {g.t_node_data}.value FROM {g.t_nodes}"
            f" LEFT JOIN {g.t_node_data} ON {g.t_node_data}.name = {g.t_nodes}.name"
            f" AND {g.t_node_data}.key = ?",
            (g.encode_stored_key(data),),
        )
        return (
            (n, default if v is None else g.decode_stored_value(v)) for n, v in rows
        )

    def __iter__(self) -> Iterator[int]:
        return iter(self._graph)

    def __len__(self) -> int:
        return len(self._graph)

    def __contains__(self, node: object) -> bool:
        return node in self._graph


class _VzBase:
    """A networkdisk graph file, read with plain sqlite3; `table_id` is the
    graph's id in networkdisk_master (its tables are nodes<id>, edges<id>, …)."""

    directed: bool

    def __init__(self, path: Path | str, table_id: int, drop: Iterable[str] = ()):
        self.path = Path(path)
        self.drop = check_drop(drop, NODE_DATA_KINDS)
        self.conn = connect(self.path)
        self.t_nodes = f"nodes{table_id}"
        self.t_node_data = f"node_data{table_id}"
        self.t_edges = f"edges{table_id}"
        self.t_edge_data = f"edge_data{table_id}"
        self.t_graph_info = f"graph_info{table_id}"
        try:
            self.kept_condition, self.kept_params = self._kept_keys_condition(self.drop)
        except BaseException:
            self.conn.close()
            raise
        self.nodes = _NodeView(self)

    def close(self) -> None:
        self.conn.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # --- how the subclass's file stores node data keys and values

    def decode_stored_key(self, key: Any) -> str | int:
        raise NotImplementedError

    def encode_stored_key(self, key: str | int) -> Any:
        raise NotImplementedError

    def decode_stored_value(self, value: str) -> Any:
        raise NotImplementedError

    def _metadata_condition(self) -> str:
        """SQL condition on node_data.key: the key of a metadata."""
        raise NotImplementedError

    def _load_metadata(self) -> tuple[int, list[str], list[str]]:
        """k, and the names and types of the metadata by id."""
        raise NotImplementedError

    # --- the graph

    def __contains__(self, node: object) -> bool:
        return (
            self.conn.execute(
                f"SELECT 1 FROM {self.t_nodes} WHERE name = ?", (node,)
            ).fetchone()
            is not None
        )

    def __iter__(self) -> Iterator[int]:
        return (row[0] for row in self.conn.execute(f"SELECT name FROM {self.t_nodes}"))

    def __len__(self) -> int:
        return self.conn.execute(f"SELECT COUNT(*) FROM {self.t_nodes}").fetchone()[0]

    def number_of_nodes(self) -> int:
        return len(self)

    def is_directed(self) -> bool:
        return self.directed

    def is_multigraph(self) -> bool:
        return False

    def degree(self) -> Iterator[tuple[int, int]]:
        """(node, degree) for every node, a self-loop counting twice."""
        e = self.t_edges
        return iter(
            self.conn.execute(
                f"SELECT name, (SELECT COUNT(*) FROM {e} WHERE source = name)"
                f" + (SELECT COUNT(*) FROM {e} WHERE target = name) FROM {self.t_nodes}"
            )
        )

    def _adjacency(self, direction: str) -> _Adjacency:
        """`direction`: "out", "in" or "both"."""
        e, d = self.t_edges, self.t_edge_data
        join = f" LEFT JOIN {d} ON {d}.id = {e}.id"
        out = f"SELECT target, {d}.key, {d}.value FROM {e}{join} WHERE source = ?"
        inc = f"SELECT source, {d}.key, {d}.value FROM {e}{join} WHERE target = ?"
        if direction == "out":
            return _Adjacency(self, out, 1)
        if direction == "in":
            return _Adjacency(self, inc, 1)
        return _Adjacency(self, f"{out} UNION ALL {inc}", 2)

    # --- node data

    def kept_keys(self, key: str | int) -> set[str | int]:
        """{key} if data stored under `key` is kept, else the empty set."""
        if key == "sequence":
            return set() if "sequences" in self.drop else {key}
        if key == "occurence":
            return set() if "occurrences" in self.drop else {key}
        if not isinstance(key, int) or not 0 <= key < len(self.metadata_types):
            return set()
        kind = "colours" if self.metadata_types[key] == "Color" else "annotations"
        return set() if kind in self.drop else {key}

    def _kept_keys_condition(self, drop: frozenset[str]) -> tuple[str, list[Any]]:
        """SQL condition on node_data.key keeping the kinds not in `drop`, and its parameters."""
        kept: list[tuple[str, Any]] = []
        if "sequences" not in drop:
            kept.append(("key = ?", self.encode_stored_key("sequence")))
        if "occurrences" not in drop:
            kept.append(("key = ?", self.encode_stored_key("occurence")))
        metadata = self._metadata_condition()
        colours = "key IN (SELECT value FROM json_each(?))"
        if "colours" not in drop and "annotations" not in drop:
            kept.append((metadata, None))
        elif "colours" not in drop:
            kept.append((colours, self._colour_keys()))
        elif "annotations" not in drop:
            kept.append((f"{metadata} AND NOT {colours}", self._colour_keys()))
        if not kept:
            return "0", []
        return (
            " OR ".join(f"({cond})" for cond, _ in kept),
            [param for _, param in kept if param is not None],
        )

    def _colour_keys(self) -> str:
        return json.dumps([self.encode_stored_key(i) for i in self.colour_ids()])

    # --- metadata

    @cached_property
    def _metadata(self) -> tuple[int, list[str], list[str]]:
        return self._load_metadata()

    @property
    def k(self) -> int:
        return self._metadata[0]

    @property
    def metadata_names(self) -> list[str]:
        """The metadata names, "Type(id)", by metadata id."""
        return self._metadata[1]

    @property
    def metadata_types(self) -> list[str]:
        return self._metadata[2]

    @cached_property
    def metadata_ids(self) -> dict[str, int]:
        ids = {name: i for i, name in enumerate(self.metadata_names)}
        if len(ids) != len(self.metadata_names):
            raise ValueError(f"{self.path}: duplicate metadata names")
        return ids

    def colour_ids(self) -> list[int]:
        return [i for i, t in enumerate(self.metadata_types) if t == "Color"]

    def graph_data(self) -> dict[str, Any]:
        return {
            json.loads(key): json.loads(value)
            for key, value in self.conn.execute(
                f"SELECT key, value FROM {self.t_graph_info}"
            )
        }

    # --- copy into memory

    def _copy(
        self, drop: frozenset[str], data_node: Callable[[int], int] | None = None
    ) -> nx.Graph:
        """The graph as a networkx graph, without the `drop` kinds. With
        `data_node`, a node's data is that of node `data_node(node)`, shared,
        and only such nodes' data is read."""
        G: nx.Graph = nx.DiGraph() if self.directed else nx.Graph()
        condition, params = self._kept_keys_condition(drop & NODE_DATA_KINDS)
        if data_node is not None:
            condition = f"({condition}) AND {self._data_node_condition()}"
        G.add_nodes_from(self)
        data: dict[int, dict[str | int, Any]] = {}
        for name, key, value in self.conn.execute(
            f"SELECT name, key, value FROM {self.t_node_data} NOT INDEXED WHERE {condition}",
            params,
        ):
            data.setdefault(name, {})[self.decode_stored_key(key)] = (
                self.decode_stored_value(value)
            )
        nodes: dict[int, dict[str | int, Any]] = G._node  # type: ignore[attr-defined]
        for node in nodes:
            nodes[node] = data.setdefault(
                node if data_node is None else data_node(node), {}
            )
        if "edges" not in drop:
            e, d = self.t_edges, self.t_edge_data
            no_sign = f" AND {d}.key != '\"sign\"'" if "edge_signs" in drop else ""
            G.add_edges_from(
                (
                    source,
                    target,
                    {} if key is None else {json.loads(key): json.loads(value)},
                )
                for source, target, key, value in self.conn.execute(
                    f"SELECT source, target, {d}.key, {d}.value FROM {e}"
                    f" LEFT JOIN {d} ON {d}.id = {e}.id{no_sign}"
                )
            )
        G.graph.update(self.graph_data())
        return G

    def _data_node_condition(self) -> str:
        """SQL condition on node_data.name: the nodes whose data `_copy` reads."""
        raise NotImplementedError


class _VizitigFile(_VzBase):
    """A vizitig graph file: raw int keys, values as stored."""

    def __init__(self, path: Path | str, drop: Iterable[str] = ()):
        with closing(connect(path)) as conn:
            row = conn.execute(
                "SELECT id, type FROM networkdisk_master WHERE name = 'kmer_graph'"
            ).fetchone()
            meta_row = conn.execute(
                "SELECT id FROM networkdisk_master WHERE name = 'metadata_graph'"
            ).fetchone()
            if row is None or meta_row is None:
                raise ValueError(f"{path} is not a vizitig graph")
            version = conn.execute(
                f"SELECT value FROM graph_info{row[0]} WHERE key = '\"vizitig_version\"'"
            ).fetchone()
        if version is None or json.loads(version[0]) not in compatible_versions:
            raise IncompatibleViziGraph(
                None if version is None else json.loads(version[0])
            )
        if (row[1] == "DiGraph") != self.directed:
            raise ValueError(f"{path} is a {row[1]}; open it with load_vz_graph")
        self._metadata_table_id = meta_row[0]
        super().__init__(path, row[0], drop)

    def decode_stored_key(self, key: Any) -> str | int:
        return decode_key(key)

    def encode_stored_key(self, key: str | int) -> Any:
        return encode_key(key)

    def decode_stored_value(self, value: str) -> Any:
        return value

    def _metadata_condition(self) -> str:
        return f"key <= {-METADATA_RAW_OFFSET}"

    def _load_metadata(self) -> tuple[int, list[str], list[str]]:
        fields: dict[str, dict[str, Any]] = {}
        for name, key, value in self.conn.execute(
            f"SELECT name, key, value FROM node_data{self._metadata_table_id}"
            " WHERE key IN ('\"type\"', '\"id\"', '\"offset\"')"
        ):
            fields.setdefault(name, {})[json.loads(key)] = json.loads(value)
        metas = sorted(fields.values(), key=lambda m: m["offset"])
        if [m["offset"] for m in metas] != list(range(len(metas))):
            raise ValueError(
                f"{self.path}: metadata offsets are not 0..{len(metas) - 1}"
            )
        return (
            self.graph_data()["k"],
            [f"{m['type']}({m['id']})" for m in metas],
            [m["type"] for m in metas],
        )

    def tagged(self, metadata_id: int) -> list[int]:
        """The nodes carrying metadata `metadata_id`."""
        return [
            row[0]
            for row in self.conn.execute(
                f"SELECT name FROM {self.t_node_data} WHERE key = ?",
                (encode_key(metadata_id),),
            )
        ]

    def to_networkx(self, drop: Iterable[str] = ()) -> nx.Graph:
        """The graph in memory, without the instance's and `drop`'s kinds."""
        return self._copy(self.drop | check_drop(drop))

    def _data_node_condition(self) -> str:
        return "1"


class VzDiGraph(_VizitigFile):
    directed = True

    def __init__(self, path: Path | str, drop: Iterable[str] = ()):
        super().__init__(path, drop)
        self._succ = self._adj = self._adjacency("out")
        self._pred = self._adjacency("in")

    def successors(self, node: int) -> Iterator[int]:
        return iter(self._succ[node])

    def predecessors(self, node: int) -> Iterator[int]:
        return iter(self._pred[node])

    neighbors = successors


class VzGraph(_VizitigFile):
    directed = False

    def __init__(self, path: Path | str, drop: Iterable[str] = ()):
        super().__init__(path, drop)
        self._adj = self._adjacency("both")

    def neighbors(self, node: int) -> Iterator[int]:
        return iter(self._adj[node])


def load_vz_graph(path: Path | str, drop: Iterable[str] = ()) -> VzGraph | VzDiGraph:
    """The vizitig graph at `path`: a VzGraph if it was built with
    --undirected-edges, a VzDiGraph otherwise."""
    with closing(connect(path)) as conn:
        row = conn.execute(
            "SELECT type FROM networkdisk_master WHERE name = 'kmer_graph'"
        ).fetchone()
    if row is None:
        raise ValueError(f"{path} is not a vizitig graph")
    return VzDiGraph(path, drop) if row[0] == "DiGraph" else VzGraph(path, drop)


SIGNED_DATA_GRAPH_NAME = "signed_data_graph"


class VzSignedDiGraph(_VzBase):
    """The signed graph of a vizitig graph, whose states carry their node's
    data (see export_dbs/export_signed_data_graph.py); keys and values are stored as JSON."""

    directed = True

    def __init__(self, path: Path | str, drop: Iterable[str] = ()):
        with closing(connect(path)) as conn:
            row = conn.execute(
                "SELECT id FROM networkdisk_master WHERE name = ?",
                (SIGNED_DATA_GRAPH_NAME,),
            ).fetchone()
        if row is None:
            raise ValueError(f"{path} is not a signed data graph")
        super().__init__(path, row[0], drop)
        self._succ = self._adj = self._adjacency("out")
        self._pred = self._adjacency("in")

    def decode_stored_key(self, key: Any) -> str | int:
        return json.loads(key)

    def encode_stored_key(self, key: str | int) -> Any:
        return json.dumps(key)

    def decode_stored_value(self, value: str) -> Any:
        return json.loads(value)

    def _metadata_condition(self) -> str:
        return "substr(key, 1, 1) != '\"'"

    def _load_metadata(self) -> tuple[int, list[str], list[str]]:
        data = self.graph_data()
        return data["k"], data["metadata_names"], data["metadata_types"]

    def successors(self, state: int) -> Iterator[int]:
        return iter(self._succ[state])

    def predecessors(self, state: int) -> Iterator[int]:
        return iter(self._pred[state])

    neighbors = successors

    def tagged(self, metadata_id: int) -> list[int]:
        """The nodes (not states) carrying metadata `metadata_id`."""
        return [
            row[0]
            for row in self.conn.execute(
                f"SELECT DISTINCT name / {N_SIGNS} FROM {self.t_node_data} WHERE key = ?",
                (json.dumps(metadata_id),),
            )
        ]

    def to_networkx(self, drop: Iterable[str] = ()) -> nx.DiGraph:
        """The graph in memory, without the instance's and `drop`'s kinds;
        both states of a node share one data dict."""
        drop = self.drop | check_drop(drop, NODE_DATA_KINDS)
        H = self._copy(drop, lambda state: encode_state(decode_state(state)[0], "+"))
        assert isinstance(H, nx.DiGraph)
        return H

    def _data_node_condition(self) -> str:
        return f"name % {N_SIGNS} = {SIGN_CODE['+']}"


# The states of every node, as rows (node, state) of a subquery.
_STATES = (
    f"(SELECT nodes.node, {N_SIGNS} * nodes.node + codes.code AS state FROM nodes CROSS JOIN ("
    + " UNION ALL ".join(f"SELECT {code} AS code" for code in sorted(SIGN_CODE.values()))
    + ") AS codes)"
)


class _SignedAdjacency(Mapping):
    """state -> {neighbour: {}}, one SQL query per lookup."""

    def __init__(self, graph: SignedSqliteGraph, neighbours_sql: str):
        self._graph = graph
        self._sql = neighbours_sql

    def __getitem__(self, state: int) -> dict[int, dict[str, Any]]:
        res: dict[int, dict[str, Any]] = {row[0]: {} for row in self._graph.conn.execute(self._sql, (state,))}
        if not res and state not in self._graph:
            raise KeyError(state)
        return res

    def __iter__(self) -> Iterator[int]:
        return iter(self._graph)

    def __len__(self) -> int:
        return len(self._graph)


class _SignedNodeView:
    def __init__(self, graph: SignedSqliteGraph):
        self._graph = graph

    def __getitem__(self, state: int) -> dict[str | int, Any]:
        g = self._graph
        node = state // N_SIGNS if isinstance(state, int) else None
        res: dict[str | int, Any] = {}
        if "sequences" not in g.drop:
            res.update(("sequence", row[0]) for row in g.conn.execute(
                "SELECT sequence FROM nodes WHERE node = ?", (node,)))
        if "colours" not in g.drop:
            res.update((g._colour_metadata[c], a) for c, a in g.conn.execute(
                "SELECT colorid, abundance FROM colors WHERE node = ?", (node,)))
        if "annotations" not in g.drop:
            res.update((g._annotation_metadata[a], True) for (a,) in g.conn.execute(
                "SELECT annotationid FROM annotations WHERE node = ?", (node,)))
        if not res and state not in g:
            raise KeyError(state)
        return res

    def __call__(
        self, data: str | int | bool = False, default: Any = None
    ) -> Iterator[Any]:
        g = self._graph
        if data is False:
            return iter(g)
        if data is True:
            return ((s, self[s]) for s in g)
        if data not in g.kept_keys(data):
            return ((s, default) for s in g)
        if data == "sequence":
            rows = g.conn.execute(f"SELECT state, sequence FROM {_STATES} JOIN nodes USING (node)")
            return ((s, v) for s, v in rows)
        assert isinstance(data, int)
        if g.metadata_types[data] == "Color":
            rows = g.conn.execute(
                f"SELECT state, colors.abundance FROM {_STATES} AS s"
                " LEFT JOIN colors ON colors.node = s.node AND colors.colorid = ?",
                (g._colorid[data],))
            return ((s, default if v is None else v) for s, v in rows)
        rows = g.conn.execute(
            f"SELECT state, annotations.node FROM {_STATES} AS s"
            " LEFT JOIN annotations ON annotations.node = s.node AND annotations.annotationid = ?",
            (g._annotation_id[data],))
        return ((s, default if v is None else True) for s, v in rows)

    def __iter__(self) -> Iterator[int]:
        return iter(self._graph)

    def __len__(self) -> int:
        return len(self._graph)

    def __contains__(self, state: object) -> bool:
        return state in self._graph


class SignedSqliteGraph:
    """The signed graph of a .sqlite export, whose states carry their node's
    data (see export_dbs/export_signed_sqlite.py), queried with plain sqlite3.
    Metadata ids number the colours, then the annotations, each in id order."""

    def __init__(self, path: Path | str, drop: Iterable[str] = ()):
        self.path = Path(path)
        self.drop = check_drop(drop, NODE_DATA_KINDS)
        self.conn = connect(self.path)
        self.nodes = _SignedNodeView(self)
        self._succ = self._adj = _SignedAdjacency(self, "SELECT target FROM signed_edges WHERE source = ?")
        self._pred = _SignedAdjacency(self, "SELECT source FROM signed_edges WHERE target = ?")

    def close(self) -> None:
        self.conn.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # --- the graph

    def __contains__(self, state: object) -> bool:
        return (
            isinstance(state, int) and state >= 0
            and self.conn.execute("SELECT 1 FROM nodes WHERE node = ?", (state // N_SIGNS,)).fetchone()
            is not None
        )

    def __iter__(self) -> Iterator[int]:
        return (row[0] for row in self.conn.execute(f"SELECT state FROM {_STATES}"))

    def __len__(self) -> int:
        return N_SIGNS * self.conn.execute("SELECT COUNT(*) FROM nodes").fetchone()[0]

    def number_of_nodes(self) -> int:
        return len(self)

    def is_directed(self) -> bool:
        return True

    def is_multigraph(self) -> bool:
        return False

    def degree(self) -> Iterator[tuple[int, int]]:
        """(state, degree) for every state, a self-loop counting twice."""
        return iter(
            self.conn.execute(
                "SELECT state, (SELECT COUNT(*) FROM signed_edges WHERE source = state)"
                f" + (SELECT COUNT(*) FROM signed_edges WHERE target = state) FROM {_STATES}"
            )
        )

    def successors(self, state: int) -> Iterator[int]:
        return iter(self._succ[state])

    def predecessors(self, state: int) -> Iterator[int]:
        return iter(self._pred[state])

    neighbors = successors

    # --- node data

    def kept_keys(self, key: str | int) -> set[str | int]:
        """{key} if data stored under `key` is kept, else the empty set."""
        if key == "sequence":
            return set() if "sequences" in self.drop else {key}
        if not isinstance(key, int) or not 0 <= key < len(self.metadata_types):
            return set()
        kind = "colours" if self.metadata_types[key] == "Color" else "annotations"
        return set() if kind in self.drop else {key}

    # --- metadata

    @cached_property
    def k(self) -> int:
        return self.conn.execute("SELECT k FROM graph_info").fetchone()[0]

    @cached_property
    def _colours(self) -> list[tuple[int, str]]:
        """(colorid, name) in id order."""
        return list(self.conn.execute("SELECT id, name FROM color_names ORDER BY id"))

    @cached_property
    def _annotations(self) -> list[tuple[int, str, str]]:
        """(annotation id, type, fullname) in id order."""
        return list(self.conn.execute("SELECT id, type, fullname FROM annotation_names ORDER BY id"))

    @cached_property
    def _colour_metadata(self) -> dict[int, int]:
        """colorid -> metadata id."""
        return {c: i for i, (c, _) in enumerate(self._colours)}

    @cached_property
    def _annotation_metadata(self) -> dict[int, int]:
        """annotation id -> metadata id."""
        return {a: len(self._colours) + i for i, (a, _, _) in enumerate(self._annotations)}

    @cached_property
    def _colorid(self) -> dict[int, int]:
        """metadata id -> colorid."""
        return {i: c for c, i in self._colour_metadata.items()}

    @cached_property
    def _annotation_id(self) -> dict[int, int]:
        """metadata id -> annotation id."""
        return {i: a for a, i in self._annotation_metadata.items()}

    @cached_property
    def metadata_names(self) -> list[str]:
        """The metadata names, "Type(id)", by metadata id."""
        return [f"Color({name})" for _, name in self._colours] + [f for _, _, f in self._annotations]

    @cached_property
    def metadata_types(self) -> list[str]:
        return ["Color"] * len(self._colours) + [t for _, t, _ in self._annotations]

    @cached_property
    def metadata_ids(self) -> dict[str, int]:
        ids = {name: i for i, name in enumerate(self.metadata_names)}
        if len(ids) != len(self.metadata_names):
            raise ValueError(f"{self.path}: duplicate metadata names")
        return ids

    def colour_ids(self) -> list[int]:
        return list(range(len(self._colours)))

    def tagged(self, metadata_id: int) -> list[int]:
        """The nodes (not states) carrying metadata `metadata_id`."""
        if metadata_id in self._colorid:
            sql, key = "SELECT node FROM colors WHERE colorid = ?", self._colorid[metadata_id]
        elif metadata_id in self._annotation_id:
            sql, key = "SELECT node FROM annotations WHERE annotationid = ?", self._annotation_id[metadata_id]
        else:
            return []
        return [row[0] for row in self.conn.execute(sql, (key,))]

    # --- copy into memory

    def to_networkx(self, drop: Iterable[str] = ()) -> nx.DiGraph:
        """The graph in memory, without the instance's and `drop`'s kinds;
        both states of a node share one data dict. Its graph data is k.
        Python's cyclic garbage collector skips the copy."""
        enabled = gc.isenabled()
        gc.disable()
        try:
            H = self._copy_signed(self.drop | check_drop(drop, NODE_DATA_KINDS))
            gc.freeze()
            return H
        finally:
            if enabled:
                gc.enable()

    def _copy_signed(self, drop: frozenset[str]) -> nx.DiGraph:
        H: nx.DiGraph = nx.DiGraph()
        # networkx 2.8's internal dicts, as add_nodes_from/add_edges_from build them
        states = list(self)
        succ: dict[int, dict[int, dict[str, Any]]] = {s: {} for s in states}
        pred: dict[int, dict[int, dict[str, Any]]] = {s: {} for s in states}
        H._succ = H._adj = succ  # type: ignore[attr-defined]
        H._pred = pred  # type: ignore[attr-defined]
        H._node = dict.fromkeys(states)  # type: ignore[attr-defined]
        data: dict[int, dict[str | int, Any]] = {}
        if "sequences" not in drop:
            for node, sequence in self.conn.execute("SELECT node, sequence FROM nodes"):
                data.setdefault(node, {})["sequence"] = sequence
        if "colours" not in drop:
            for node, c, a in self.conn.execute("SELECT node, colorid, abundance FROM colors"):
                data.setdefault(node, {})[self._colour_metadata[c]] = a
        if "annotations" not in drop:
            for node, a in self.conn.execute("SELECT node, annotationid FROM annotations"):
                data.setdefault(node, {})[self._annotation_metadata[a]] = True
        nodes: dict[int, dict[str | int, Any]] = H._node  # type: ignore[attr-defined]
        for state in nodes:
            nodes[state] = data.setdefault(state // N_SIGNS, {})
        for source, target in self.conn.execute("SELECT source, target FROM signed_edges"):
            succ[source][target] = pred[target][source] = {}
        H.graph["k"] = self.k
        return H
