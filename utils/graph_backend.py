"""The graph of .py queries.

The benchmark runs each .py query once per engine in PY_ENGINES
(utils/engines.py), which only sets the GRAPH_BACKEND env var. Every query
reads the signed data graph of its graph (dbs/<name>_signed_data.graphdb,
built by export_dbs/export_signed_data_graph.py): the signed graph (see
signed_graph.py), whose states carry their node's data. Plain graph
algorithms run on it directly implement bidirected-path semantics.

Node data keys are "sequence", "occurence", and for each metadata its id (an
int), named by meta.metadata_names; `drop` names the kinds of data
(utils.vzgraph.NODE_DATA_KINDS) a query does not read.
"""

import os
from collections.abc import Iterable
from typing import Any

from utils.engines import (NETWORKDISK, NETWORKDISK_RAM, NX_SQLITE, NX_SQLITE_RAM,
                           SIGNED_DATA_GRAPH_SUFFIX)
from utils.run_state import db_dir
from utils.vzgraph import NODE_DATA_KINDS, SIGNED_DATA_GRAPH_NAME, VzSignedDiGraph, check_drop


def get_signed_data_graph(
    name: str, drop: Iterable[str] = frozenset()
) -> tuple[Any, VzSignedDiGraph]:
    """The signed data graph of `name`, as GRAPH_BACKEND reads it, and a
    VzSignedDiGraph of it for k and the metadata (names, types, tagged nodes).

    - "disk": networkdisk's graph on the file;
    - "ram": networkdisk's copy_to_networkx(), with all the data;
    - "nx_sqlite": VzSignedDiGraph on the file, without `drop`;
    - "nx_sqlite_ram": its in-memory copy, without `drop`.
    """
    drop = check_drop(drop, NODE_DATA_KINDS)
    path = db_dir() / f"{name}{SIGNED_DATA_GRAPH_SUFFIX}"
    if not path.exists():
        raise FileNotFoundError(f"{path}: run export_dbs/export_signed_data_graph.py {name}")
    backend = os.environ.get("GRAPH_BACKEND", NETWORKDISK)
    if backend not in (NETWORKDISK, NETWORKDISK_RAM, NX_SQLITE, NX_SQLITE_RAM):
        raise ValueError(f"unknown GRAPH_BACKEND {backend!r}")
    meta = VzSignedDiGraph(path, drop)
    if backend == NX_SQLITE:
        return meta, meta
    if backend == NX_SQLITE_RAM:
        return meta.to_networkx(), meta
    from networkdisk.sqlite import DiGraph

    H = DiGraph(db=str(path), name=SIGNED_DATA_GRAPH_NAME)
    return (H if backend == NETWORKDISK else H.copy_to_networkx()), meta
