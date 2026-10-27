"""Estimates the diameter of a graph's signed graph, in edges: the largest
finite distance found by directed double sweeps (2-dSweep, Crescenzi et al.
2012), hence a lower bound. Prints it.

Usage: tools/scipy-venv/bin/python utils/diameter.py dbs/<graph>.sqlite
"""

import argparse
import sqlite3
from contextlib import closing
from itertools import chain
from pathlib import Path

import numpy as np
from numpy.typing import NDArray
from scipy.sparse import csr_array  # type: ignore[import-untyped]
from scipy.sparse.csgraph import breadth_first_order  # type: ignore[import-untyped]

# start vertices of the double sweeps, drawn with a fixed seed
SEEDS = 4


def signed_edges(path: Path) -> tuple[NDArray[np.int64], NDArray[np.int64]]:
    """The sources and targets of the signed graph of dbs/<graph>.sqlite, as in export_signed_sqlite.py."""
    with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as con:
        m = con.execute("SELECT count(*) FROM edges").fetchone()[0]
        rows = con.execute("SELECT 2 * source + (leftsign = -1), 2 * target + (rightsign = -1) FROM edges")
        pairs = np.fromiter(chain.from_iterable(rows), dtype=np.int64, count=2 * m).reshape(-1, 2)
    return pairs[:, 0], pairs[:, 1]


def adjacency(sources: NDArray[np.int64], targets: NDArray[np.int64], n: int) -> csr_array:
    """The n × n adjacency matrix, in the types csgraph works on (so that it copies nothing)."""
    indptr = np.zeros(n + 1, dtype=np.int32)
    np.cumsum(np.bincount(sources, minlength=n), out=indptr[1:])
    indices = targets[np.argsort(sources, kind="stable")].astype(np.int32)
    return csr_array((np.ones(len(indices)), indices, indptr), shape=(n, n))


def sweep(graph: csr_array, source: int) -> tuple[int, int]:
    """The eccentricity of `source` and a farthest vertex: the last one BFS reaches."""
    order, predecessors = breadth_first_order(graph, source, directed=True, return_predecessors=True)
    farthest = vertex = int(order[-1])
    eccentricity = 0
    while vertex != source:
        vertex = int(predecessors[vertex])
        eccentricity += 1
    return eccentricity, farthest


def signed_diameter(path: Path) -> int:
    """The largest eccentricity found by a 2-dSweep from each of SEEDS vertices."""
    sources, targets = signed_edges(path)
    if not len(sources):
        return 0
    n = int(max(sources.max(), targets.max())) + 1
    if max(n, len(sources)) > np.iinfo(np.int32).max:
        raise ValueError(f"{n} vertices, {len(sources)} edges: more than csgraph's 32-bit indices allow")
    forward = adjacency(sources, targets, n)
    backward = adjacency(targets, sources, n)
    del sources, targets
    candidates = np.flatnonzero(np.diff(forward.indptr))
    diameter = 0
    for r in np.random.default_rng(0).choice(candidates, size=min(SEEDS, len(candidates)), replace=False):
        ecc_out, a1 = sweep(forward, int(r))
        ecc_in, a2 = sweep(backward, int(r))
        diameter = max(diameter, ecc_out, ecc_in, sweep(backward, a1)[0], sweep(forward, a2)[0])
    return diameter


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Estimates the diameter of a graph's signed graph.")
    parser.add_argument("path", type=Path, help="dbs/<graph>.sqlite")
    print(signed_diameter(parser.parse_args().path))
