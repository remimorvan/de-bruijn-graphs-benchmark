"""Checks utils/vzgraph.py, the signed graph export (from dbs/<graph>.sqlite)
and the compaction against vizitig/networkdisk, on one graph of $VIZITIG_DIR
(read only; the export and a compacted copy go to a temporary directory,
removed at the end).

Usage: python utils/check_vzgraph.py <graph>
Meant for small graphs (cic_k31_f1, covid_000250g_k31_f1): it copies the whole
graph into memory through networkdisk. Prints one line per check; exits 1 if
any fails.
"""

import itertools
import sqlite3
import subprocess
import sys
import tempfile
from collections.abc import Callable
from contextlib import closing
from pathlib import Path
from typing import Any

import networkx as nx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from utils.compact import compact_sqlite
from utils.engines import SIGNED_SQLITE_SUFFIX
from utils.run_state import CODE_DIR, db_dir
from utils.signed_graph import decode_state, node_states, signed_edge
from utils.vzgraph import DATA_KINDS, NODE_DATA_KINDS, SignedSqliteGraph, VzDiGraph, load_vz_graph

from vizitig.info import get_graph  # type: ignore[import-untyped]
from vizitig.paths import graph_path_name  # type: ignore[import-untyped]
from vizitig.types import Color, SubseqData  # type: ignore[import-untyped]

FAILURES: list[str] = []


def check(label: str, test: Callable[[], bool]) -> None:
    try:
        ok = test()
    except Exception as e:  # reported as a failure, the other checks go on
        ok, label = False, f"{label} ({type(e).__name__}: {e})"
    print(("ok    " if ok else "FAIL  ") + label, flush=True)
    if not ok:
        FAILURES.append(label)


def subsets(kinds: frozenset[str]) -> list[frozenset[str]]:
    return [frozenset(c) for r in range(len(kinds) + 1) for c in itertools.combinations(sorted(kinds), r)]


def reference(name: str) -> nx.Graph:
    """networkdisk's copy of the graph, with utils/vzgraph.py's keys."""
    H = get_graph(name).copy_to_networkx()
    for _, data in H.nodes(data=True):
        renamed = {m.offset if isinstance(m, Color | SubseqData) else m: v for m, v in data.items()}
        data.clear()
        data.update(renamed)
    return H


def kind(G: Any, key: str | int) -> str:
    if key == "sequence":
        return "sequences"
    if key == "occurence":
        return "occurrences"
    return "colours" if G.metadata_types[key] == "Color" else "annotations"


def expected_data(G: Any, ref: nx.Graph, node: int, drop: frozenset[str]) -> dict:
    return {k: v for k, v in ref.nodes[node].items() if kind(G, k) not in drop}


def edge_set(G: Any) -> set:
    if G.is_directed():
        return {(u, v, tuple(sorted(d.items()))) for u, v, d in G.edges(data=True)}
    return {(frozenset((u, v)), tuple(sorted(d.items()))) for u, v, d in G.edges(data=True)}


def pragma(path: Path, name: str) -> Any:
    with closing(sqlite3.connect(f"file:{path}?mode=ro", uri=True)) as conn:
        return conn.execute(f"PRAGMA {name}").fetchone()[0]


def check_graph(name: str, path: Path, ref: Any) -> None:
    G: Any = load_vz_graph(path)
    check(f"class {type(G).__name__} matches networkdisk's {type(ref).__name__}",
          lambda: isinstance(G, VzDiGraph) == ref.is_directed())
    V = get_graph(name)
    metas = [m for t in V.metadata.types_list for m in V.metadata.get_all_by_type(t)]
    check("k, metadata names and types", lambda: G.k == V.metadata.k
          and G.metadata_names == [f"{m.type}({m.id})" for m in sorted(metas, key=lambda m: m.offset)]
          and G.metadata_types == [m.type for m in sorted(metas, key=lambda m: m.offset)])
    sample = metas[:: max(1, len(metas) // 50)]
    check(f"tagged() = find_all_nodes() ({len(sample)} metadata)",
          lambda: all(sorted(G.tagged(m.offset)) == sorted(V.find_all_nodes(m)) for m in sample))
    for drop in subsets(NODE_DATA_KINDS):
        Gd = load_vz_graph(path, drop)
        check(f"nodes[n] and nodes(data='sequence'), drop={sorted(drop)}",
              lambda: set(Gd) == set(ref.nodes)
              and all(Gd.nodes[n] == expected_data(Gd, ref, n, drop) for n in ref.nodes)
              and dict(Gd.nodes(data="sequence")) == {
                  n: None if "sequences" in drop else d.get("sequence") for n, d in ref.nodes(data=True)})
        Gd.close()
    check("degree()", lambda: dict(G.degree()) == dict(ref.degree()))
    if ref.is_directed():
        check("successors, predecessors, _succ", lambda: all(
            set(G.successors(n)) == set(ref.successors(n)) and set(G.predecessors(n)) == set(ref.predecessors(n))
            and G._succ[n] == dict(ref._succ[n]) for n in ref.nodes))
    else:
        check("neighbors, _adj", lambda: all(
            set(G.neighbors(n)) == set(ref.neighbors(n)) and G._adj[n] == dict(ref._adj[n]) for n in ref.nodes))

    def copy_ok(drop: frozenset[str]) -> bool:
        H = G.to_networkx(drop)
        expected = ref.copy()
        if "edge_signs" in drop:
            for _, _, d in expected.edges(data=True):
                d.pop("sign", None)
        return (dict(H.nodes(data=True)) == {n: expected_data(G, ref, n, drop) for n in ref.nodes}
                and (H.number_of_edges() == 0 if "edges" in drop else edge_set(H) == edge_set(expected))
                and H.graph == ref.graph)
    check(f"to_networkx(), all {2 ** len(DATA_KINDS)} drop subsets",
          lambda: all(copy_ok(drop) for drop in subsets(DATA_KINDS)))
    G.close()


def check_signed(name: str, path: Path, ref: Any, tmp: Path) -> None:
    sqlite = db_dir() / f"{name}.sqlite"
    if not sqlite.exists():
        print(f"skip  signed export: no {sqlite}", flush=True)
        return
    out = tmp / f"{name}{SIGNED_SQLITE_SUFFIX}"
    subprocess.run([sys.executable, str(CODE_DIR / "export_dbs" / "export_signed_sqlite.py"), name,
                    str(sqlite), str(out)], check=True)
    G = VzDiGraph(path)
    H: Any = SignedSqliteGraph(out)
    states = {s for n in ref.nodes for s in node_states(n)}
    edges = {signed_edge(u, v, *d["sign"]) for u, v, d in ref.edges(data=True)}

    def named(Hd: Any, data: dict) -> dict:
        """Node data with metadata ids replaced by names."""
        return {k if isinstance(k, str) else Hd.metadata_names[k]: v for k, v in data.items()}

    def expected(node: int, drop: frozenset[str]) -> dict:
        """The node's data in SignedSqliteGraph, by name: abundances as ints, annotations as True."""
        res: dict = {}
        for k, v in ref.nodes[node].items():
            if k == "sequence" and "sequences" not in drop:
                res[k] = v
            elif isinstance(k, int) and kind(G, k) not in drop:
                res[G.metadata_names[k]] = int(v) if kind(G, k) == "colours" else True
        return res

    check("signed export: states", lambda: set(H) == states and len(H) == len(states)
          and -1 not in H and max(states) + 1 not in H)
    check("signed export: successors, predecessors", lambda: {(u, v) for u in H for v in H.successors(u)} == edges
          and {(u, v) for v in H for u in H.predecessors(v)} == edges)
    check("signed export: degree()", lambda: dict(H.degree()) == {
        s: sum(u == s for u, _ in edges) + sum(v == s for _, v in edges) for s in states})
    check("signed export: k, metadata names and types", lambda: H.k == G.k
          and dict(zip(H.metadata_names, H.metadata_types)) == dict(zip(G.metadata_names, G.metadata_types))
          and len(H.metadata_names) == len(G.metadata_names) and len(H.metadata_ids) == len(H.metadata_names)
          and H.colour_ids() == [i for i, t in enumerate(H.metadata_types) if t == "Color"])
    sample = range(0, len(H.metadata_names), max(1, len(H.metadata_names) // 50))
    check(f"signed export: tagged() ({len(sample)} metadata)", lambda: all(
        sorted(H.tagged(i)) == sorted(G.tagged(G.metadata_ids[H.metadata_names[i]])) for i in sample))
    check(f"signed export: nodes(data=id) ({len(sample)} metadata)", lambda: all(
        dict(H.nodes(data=i, default=0)) == {s: named(H, H.nodes[s]).get(H.metadata_names[i], 0) for s in states}
        for i in sample))
    check("signed export: 16 KiB pages, packed", lambda: pragma(out, "page_size") == 16384
          and pragma(out, "freelist_count") == 0)

    def signed_drop_ok(drop: frozenset[str]) -> bool:
        Hd = SignedSqliteGraph(out, drop)
        M = Hd.to_networkx()
        ok = (all(named(Hd, Hd.nodes[s]) == expected(decode_state(s)[0], drop) for s in states)
              and dict(Hd.nodes(data="sequence")) == {
                  s: None if "sequences" in drop else ref.nodes[decode_state(s)[0]]["sequence"] for s in states}
              and set(M.edges) == edges
              and all(named(Hd, M.nodes[node_states(n)[0]]) == expected(n, drop)
                      and M.nodes[node_states(n)[0]] is M.nodes[node_states(n)[1]] for n in ref.nodes))
        Hd.close()
        return ok
    check(f"signed graph, all {2 ** len(NODE_DATA_KINDS)} drop subsets, on disk and in RAM",
          lambda: all(signed_drop_ok(drop) for drop in subsets(NODE_DATA_KINDS)))
    seeds = list(node_states(decode_state(next(iter(H)))[0]))
    check("Dijkstra on disk = in RAM", lambda: nx.multi_source_dijkstra_path_length(H, seeds, weight=lambda u, v, d: 1)
          == nx.multi_source_dijkstra_path_length(H.to_networkx(), seeds, weight=lambda u, v, d: 1))
    G.close()
    H.close()


def check_compaction(path: Path, tmp: Path) -> None:
    copy = tmp / "compacted.db"
    with closing(sqlite3.connect(f"file:{path}?mode=ro", uri=True)) as conn:
        conn.execute("VACUUM INTO ?", (str(copy),))
    with load_vz_graph(copy) as G:
        before = G.to_networkx()
    compact_sqlite(copy)
    with load_vz_graph(copy) as G:
        after = G.to_networkx()
    check("compaction: 16 KiB pages, integrity, packed", lambda: pragma(copy, "page_size") == 16384
          and pragma(copy, "integrity_check") == "ok" and pragma(copy, "freelist_count") == 0)
    check("compaction: same nodes, data and edges", lambda: dict(after.nodes(data=True)) == dict(before.nodes(data=True))
          and edge_set(after) == edge_set(before))


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit(f"Usage: python {sys.argv[0]} <graph>")
    name = sys.argv[1]
    path = Path(graph_path_name(name))
    ref = reference(name)
    print(f"{name}: {ref.number_of_nodes()} nodes, {ref.number_of_edges()} edges", flush=True)
    check_graph(name, path, ref)
    with tempfile.TemporaryDirectory() as tmp:
        if ref.is_directed():
            check_signed(name, path, ref, Path(tmp))
        check_compaction(path, Path(tmp))
    print(f"{len(FAILURES)} check(s) failed" if FAILURES else "all checks passed")
    sys.exit(1 if FAILURES else 0)


if __name__ == "__main__":
    main()
