"""Shared graph-loading helpers for .py queries.

The benchmark runs each .py query once per engine in {"networkdisk_signed",
"networkdisk_signed_ram"}, controlled by the GRAPH_BACKEND env var: "disk"
(default) queries the relevant graph in place; "ram" swaps in an in-memory
nx.DiGraph copy first. Three graphs are available, all loaded through this
module rather than vizitig.info/networkdisk directly:

- get_graph(name, drop): the original DBG, as vizitig/networkdisk built it,
  with a GraphInfo (k, metadata names, nodes by metadata). Used by queries
  with no path/reachability semantics (tips), and for node data.
- get_signed_graph(name): the signed graph of the same graph (see
  signed_graph.py), built ahead of time by export_dbs/export_signed_graph.py.
  Used by every reachability/bubbles query -- plain graph algorithms run
  on it directly implement bidirected-path semantics; see signed_graph.py
  for why, and collapse_min/collapse_nodes for turning its (node, sign)
  state keys back into node ids.
- get_signed_data_graph(name, drop): the signed graph whose states carry
  their node's data, built by export_dbs/export_signed_data_graph.py.

Node data keys are "sequence", "occurence", and for each metadata its id
(an int, vizitig's offset), named by GraphInfo.metadata_names. `drop` names
the kinds of data (DATA_KINDS) left out of the "ram" copy; it changes
nothing under "disk".
"""

import contextlib
import json
import os
import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import networkdisk as nd
import networkx as nx
from networkdisk.sqlite import DiGraph
from networkdisk.sqlite import sqlitedialect as sqlited
from vizitig.env_var import VIZITIG_DIR  # type: ignore[import-untyped]

from utils.signed_graph import (
    N_SIGNS,
    SIGN_CODE,
    SIGNED_DATA_GRAPH_NAME,
    SIGNED_GRAPH_NAME,
    decode_state,
    signed_data_graph_filename,
    signed_graph_filename,
)

DATA_KINDS = frozenset(
    {"sequences", "occurrences", "colours", "annotations", "edge_signs", "edges"}
)

# vizitig's raw node_data1 keys: -1, -2, and -(id + 10) for metadata id.
RAW_KEY_NAMES = {-1: "sequence", -2: "occurence"}
NAMED_RAW_KEYS = {name: raw for raw, name in RAW_KEY_NAMES.items()}
METADATA_RAW_OFFSET = 10


def decode_key(raw: int) -> str | int:
    return RAW_KEY_NAMES.get(raw, -raw - METADATA_RAW_OFFSET)


def encode_key(key: str | int) -> int:
    return NAMED_RAW_KEYS[key] if isinstance(key, str) else -key - METADATA_RAW_OFFSET


def _connect(path: Path) -> contextlib.closing[sqlite3.Connection]:
    return contextlib.closing(
        sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    )


def _graph_data(conn: sqlite3.Connection) -> dict[str, Any]:
    return {
        json.loads(key): json.loads(value)
        for key, value in conn.execute("SELECT key, value FROM graph_info1")
    }


@dataclass(frozen=True)
class GraphInfo:
    path: Path
    k: int
    metadata_names: list[str]
    metadata_types: list[str]
    metadata_ids: dict[str, int]

    @classmethod
    def load(cls, path: Path) -> "GraphInfo":
        with _connect(path) as conn:
            k = _graph_data(conn)["k"]
            fields: dict[str, dict[str, Any]] = {}
            for name, key, value in conn.execute(
                "SELECT name, key, value FROM node_data2"
                " WHERE key IN ('\"type\"', '\"id\"', '\"offset\"')"
            ):
                fields.setdefault(name, {})[json.loads(key)] = json.loads(value)
        metas = sorted(fields.values(), key=lambda m: m["offset"])
        if [m["offset"] for m in metas] != list(range(len(metas))):
            raise ValueError(f"{path}: metadata offsets are not 0..{len(metas) - 1}")
        names = [f"{m['type']}({m['id']})" for m in metas]
        ids = {label: i for i, label in enumerate(names)}
        if len(ids) != len(names):
            raise ValueError(f"{path}: duplicate metadata (type, id)")
        return cls(path, k, names, [m["type"] for m in metas], ids)

    def tagged(self, metadata_id: int) -> list[int]:
        """The nodes carrying metadata `metadata_id`."""
        with _connect(self.path) as conn:
            return [
                row[0]
                for row in conn.execute(
                    "SELECT name FROM node_data1 WHERE key = ?",
                    (encode_key(metadata_id),),
                )
            ]

    def colour_ids(self) -> list[int]:
        return [i for i, t in enumerate(self.metadata_types) if t == "Color"]


def _in_ram() -> bool:
    return os.environ.get("GRAPH_BACKEND", "disk") == "ram"


def _check_drop(drop: Iterable[str], allowed: frozenset[str] = DATA_KINDS) -> frozenset[str]:
    drop = frozenset(drop)
    if not drop <= allowed:
        raise ValueError(f"cannot drop {sorted(drop - allowed)}; allowed: {sorted(allowed)}")
    return drop


def _kept_keys_condition(drop: frozenset[str], key_of: dict[str, Any]) -> tuple[str, list[Any]]:
    """SQL condition on node_data1.key keeping the kinds not in `drop`, and its
    parameters. `key_of`: the stored "sequence" and "occurence" keys, the SQL
    condition of "metadata" keys, and the "colours" keys as a JSON array."""
    kept: list[tuple[str, Any]] = []
    if "sequences" not in drop:
        kept.append(("key = ?", key_of["sequence"]))
    if "occurrences" not in drop:
        kept.append(("key = ?", key_of["occurence"]))
    metadata = key_of["metadata"]
    colours = "key IN (SELECT value FROM json_each(?))"
    if "colours" not in drop and "annotations" not in drop:
        kept.append((metadata, None))
    elif "colours" not in drop:
        kept.append((colours, key_of["colours"]))
    elif "annotations" not in drop:
        kept.append((f"{metadata} AND NOT {colours}", key_of["colours"]))
    if not kept:
        return "0", []
    return (
        " OR ".join(f"({cond})" for cond, _ in kept),
        [param for _, param in kept if param is not None],
    )


def _restricted_copy(path: Path, info: GraphInfo, drop: frozenset[str]) -> nx.DiGraph:
    """The vizitig graph at `path` as an nx.DiGraph, without the `drop` kinds."""
    condition, params = _kept_keys_condition(
        drop,
        {
            "sequence": encode_key("sequence"),
            "occurence": encode_key("occurence"),
            "metadata": f"key <= {-METADATA_RAW_OFFSET}",
            "colours": json.dumps([encode_key(i) for i in info.colour_ids()]),
        },
    )
    G: nx.DiGraph = nx.DiGraph()
    with _connect(path) as conn:
        G.add_nodes_from(row[0] for row in conn.execute("SELECT name FROM nodes1"))
        nodes: dict[int, dict[str | int, Any]] = G._node  # type: ignore[attr-defined]
        for name, raw, value in conn.execute(
            f"SELECT name, key, value FROM node_data1 NOT INDEXED WHERE {condition}",
            params,
        ):
            nodes[name][decode_key(raw)] = value
        if "edges" not in drop:
            if "edge_signs" in drop:
                G.add_edges_from(conn.execute("SELECT source, target FROM edges1"))
            else:
                G.add_edges_from(
                    (source, target, {} if key is None else {json.loads(key): json.loads(value)})
                    for source, target, key, value in conn.execute(
                        "SELECT source, target, edge_data1.key, edge_data1.value"
                        " FROM edges1 LEFT JOIN edge_data1"
                        "  ON edge_data1.id = edges1.id AND edge_data1.key = '\"sign\"'"
                    )
                )
        G.graph.update(_graph_data(conn))
    return G


def _vizitig_graph_path(name: str) -> Path:
    return VIZITIG_DIR / "data" / f"{name}.db"


def _load_vizitig_graph(path: Path) -> Any:
    """The networkdisk graph of the vizitig graph at `path`, with GraphInfo's
    node data keys."""
    with _connect(path) as conn:
        gid = _graph_data(conn)["gid"]
    nd.utils.serialize.encoderFunctions[f"VIZI_{gid}".upper()] = (encode_key, decode_key)
    return sqlited.master.MasterGraphs(db=path).load_graph(name="kmer_graph")


def get_graph(name: str, drop: Iterable[str] = frozenset()) -> tuple[nx.DiGraph, GraphInfo]:
    """Returns the DBG `name` and its GraphInfo."""
    drop = _check_drop(drop)
    path = _vizitig_graph_path(name)
    info = GraphInfo.load(path)
    if _in_ram():
        return (_restricted_copy(path, info, drop), info)
    return (_load_vizitig_graph(path), info)


def get_signed_graph(name: str) -> nx.DiGraph:
    """Returns the signed graph for `name` (nodes are signed_graph-encoded
    states, decodable with signed_graph.decode_state). Bidirected paths from
    source start at either of signed_graph.node_states(source)."""
    path = VIZITIG_DIR / "data" / signed_graph_filename(name)
    H = DiGraph(db=str(path), name=SIGNED_GRAPH_NAME)
    if _in_ram():
        return H.copy_to_networkx()
    return H


def _restricted_signed_copy(path: Path, info: GraphInfo, drop: frozenset[str]) -> nx.DiGraph:
    """The signed data graph at `path` as an nx.DiGraph, without the `drop`
    kinds; both states of a node share one data dict."""
    condition, params = _kept_keys_condition(
        drop,
        {
            "sequence": json.dumps("sequence"),
            "occurence": json.dumps("occurence"),
            "metadata": "substr(key, 1, 1) != '\"'",
            "colours": json.dumps([json.dumps(i) for i in info.colour_ids()]),
        },
    )
    H: nx.DiGraph = nx.DiGraph()
    with _connect(path) as conn:
        H.add_nodes_from(row[0] for row in conn.execute("SELECT name FROM nodes1"))
        data: dict[int, dict[str | int, Any]] = {}
        for state, key, value in conn.execute(
            "SELECT name, key, value FROM node_data1 NOT INDEXED"
            f" WHERE name % {N_SIGNS} = {SIGN_CODE['+']} AND ({condition})",
            params,
        ):
            data.setdefault(decode_state(state)[0], {})[json.loads(key)] = json.loads(value)
        nodes: dict[int, dict[str | int, Any]] = H._node  # type: ignore[attr-defined]
        for state in nodes:
            nodes[state] = data.get(decode_state(state)[0], {})
        H.add_edges_from(conn.execute("SELECT source, target FROM edges1"))
        H.graph.update(_graph_data(conn))
    return H


def get_signed_data_graph(
    name: str, drop: Iterable[str] = frozenset()
) -> tuple[nx.DiGraph, GraphInfo]:
    """Returns the signed graph for `name` whose states carry their node's
    data (see get_signed_graph), and the DBG's GraphInfo."""
    drop = _check_drop(drop, DATA_KINDS - {"edges", "edge_signs"})
    path = VIZITIG_DIR / "data" / signed_data_graph_filename(name)
    if not path.exists():
        raise FileNotFoundError(f"{path}: run export_dbs/export_signed_data_graph.py {name}")
    info = GraphInfo.load(_vizitig_graph_path(name))
    if _in_ram():
        return (_restricted_signed_copy(path, info, drop), info)
    return (DiGraph(db=str(path), name=SIGNED_DATA_GRAPH_NAME), info)
