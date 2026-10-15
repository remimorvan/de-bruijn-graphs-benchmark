"""The graph of .py queries.

The benchmark runs each .py query once per engine in PY_ENGINES
(utils/engines.py), which only sets the GRAPH_BACKEND env var. Every query
reads the signed graph of its graph (dbs/<name>_signed.sqlite, built by
export_dbs/export_signed_sqlite.py): the signed graph (see signed_graph.py),
whose states carry their node's data. Plain graph algorithms run on it
directly implement bidirected-path semantics.

Node data keys are "sequence" and, for each metadata, its id (an int), named
by meta.metadata_names; `drop` names the kinds of data
(utils.vzgraph.NODE_DATA_KINDS) a query does not read.
"""

import os
from collections.abc import Iterable
from typing import Any

from utils.engines import NX_SQLITE, NX_SQLITE_RAM, SIGNED_SQLITE_SUFFIX
from utils.run_state import db_dir
from utils.vzgraph import NODE_DATA_KINDS, SignedSqliteGraph, check_drop

# NetworkDisk, disabled: its backends ("disk", "ram") read
# dbs/<name>_signed_data.graphdb through networkdisk.
# from utils.engines import NETWORKDISK, NETWORKDISK_RAM, SIGNED_DATA_GRAPH_SUFFIX
# from utils.vzgraph import SIGNED_DATA_GRAPH_NAME


def get_signed_data_graph(
    name: str, drop: Iterable[str] = frozenset()
) -> tuple[Any, SignedSqliteGraph]:
    """The signed graph of `name`, as GRAPH_BACKEND reads it, and a
    SignedSqliteGraph of it for k and the metadata (names, types, tagged nodes).

    - "nx_sqlite": SignedSqliteGraph on the file, without `drop`;
    - "nx_sqlite_ram": its in-memory copy, without `drop`.
    """
    drop = check_drop(drop, NODE_DATA_KINDS)
    path = db_dir() / f"{name}{SIGNED_SQLITE_SUFFIX}"
    if not path.exists():
        raise FileNotFoundError(f"{path}: run export_dbs/export_signed_sqlite.py {name}")
    backend = os.environ.get("GRAPH_BACKEND", NX_SQLITE)
    if backend not in (NX_SQLITE, NX_SQLITE_RAM):
        raise ValueError(f"unknown GRAPH_BACKEND {backend!r}")
    meta = SignedSqliteGraph(path, drop)
    if backend == NX_SQLITE:
        return meta, meta
    return meta.to_networkx(), meta
    # from networkdisk.sqlite import DiGraph
    #
    # H = DiGraph(db=str(db_dir() / f"{name}{SIGNED_DATA_GRAPH_SUFFIX}"), name=SIGNED_DATA_GRAPH_NAME)
    # return (H if backend == NETWORKDISK else H.copy_to_networkx()), meta
