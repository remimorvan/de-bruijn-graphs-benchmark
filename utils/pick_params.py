"""Draws the parameter instances of reachability_between_annotations and
bicoloured_bubbles: for each graph and group, the .params file's current
instance plus PICKS more, drawn at random (seeded by the graph and the group)
among the candidates of the group's rule that pass an exact check
(.agents/queries.md, "Parameter instances"). Prints the rows to add, in
.params format, and logs every candidate checked.

Reads each graph's dbs/<graph>_signed.sqlite and dbs/<graph>.duckdb ($DBG_DBS_DIR). Paths are
checked by a BFS on the signed graph held in memory; bicoloured bubbles by
running the class's DuckDB query on DuckDB 2.0 (dbs/<graph>.duckdb); a region
whose check times out is set aside, neither kept nor rejected, and reported.

Usage: tools/scipy-venv/bin/python -m utils.pick_params GRAPH... > rows 2> log
(the covid graphs given together share their pairs and regions).
"""

import argparse
import random
import re
import sqlite3
import subprocess
import sys
import time
from collections.abc import Callable, Iterable, Sequence
from contextlib import closing
from dataclasses import dataclass, field
from itertools import chain
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from utils.query_specs import read_grouped_rows
from utils.engines import DUCKDB20_ENGINE, ENGINE_CMD
from utils.execution import SQL_CSV_PREFIX
from utils.run_state import CODE_DIR, QUERIESDIR, db_dir

PICKS = 2
# at most this many candidates are checked per graph (or covid series) and group
MAX_TRIES = 300
REACH = "reachability_between_annotations"
BICOLOURED = "bicoloured_bubbles"
# covid genes, in genome order
COVID_GENES = [f"Gene(gene-GU280_gp{i:02d})" for i in range(1, 12)]
# covid long and no_path pairs: at least this many genes in between
COVID_GAP = 5
EXON = re.compile(r"Exon\(exon-(?P<transcript>.+)-(?P<rank>\d+)\)")
# seconds a bicoloured_bubbles check may take, and how many may be set aside (timed out or failed) before
# its draw stops
BICOLOURED_TIMEOUT_S = 3 * 3600
BICOLOURED_TIMEOUTS = 3


def log(message: str) -> None:
    print(f"{time.strftime('%H:%M:%S')} {message}", file=sys.stderr, flush=True)


@dataclass
class Graph:
    """A graph's signed graph (states 2u for (u,+), 2u+1 for (u,-)) and annotations."""

    name: str
    nodes: int
    indptr: NDArray[np.int64]
    indices: NDArray[np.int32]
    # annotation fullname -> its nodes; annotation fullname -> its type
    tagged: dict[str, NDArray[np.int64]]
    types: dict[str, str]
    # annotation type -> the nodes it tags, as computed by search()
    blocked: dict[str, NDArray[np.bool_]] = field(default_factory=dict)

    @classmethod
    def load(cls, name: str) -> "Graph":
        path = db_dir() / f"{name}_signed.sqlite"
        with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as con:
            nodes, ids = con.execute("SELECT count(*), max(node) + 1 FROM nodes").fetchone()
            if ids != nodes:
                sys.exit(f"pick_params: {path}: node ids are not 0..{nodes - 1}")
            m = con.execute("SELECT count(*) FROM signed_edges").fetchone()[0]
            rows = con.execute("SELECT source, target FROM signed_edges ORDER BY source")
            pairs = np.fromiter(chain.from_iterable(rows), dtype=np.int64, count=2 * m).reshape(-1, 2)
            names = dict(con.execute("SELECT id, fullname FROM annotation_names").fetchall())
            types = dict(con.execute("SELECT fullname, type FROM annotation_names").fetchall())
            by_annotation: dict[str, list[int]] = {}
            for node, annotation in con.execute("SELECT node, annotationid FROM annotations"):
                by_annotation.setdefault(names[annotation], []).append(node)
        indptr = np.zeros(2 * nodes + 1, dtype=np.int64)
        np.cumsum(np.bincount(pairs[:, 0], minlength=2 * nodes), out=indptr[1:])
        tagged = {a: np.array(ns, dtype=np.int64) for a, ns in by_annotation.items()}
        return cls(name, nodes, indptr, pairs[:, 1].astype(np.int32), tagged, types)

    def maxdepth(self) -> str:
        return str(2 * self.nodes)

    def mask(self, annotations: Iterable[str]) -> NDArray[np.bool_]:
        """The nodes tagged with one of `annotations`."""
        mask = np.zeros(self.nodes, dtype=bool)
        for a in annotations:
            mask[self.tagged.get(a, np.zeros(0, dtype=np.int64))] = True
        return mask

    def search(self, left: str, right: str, block: str) -> tuple[bool, int]:
        """Whether a path goes from a :LEFT unitig to a :RIGHT one, through no unitig of type `block`
        but :RIGHT ones and out of no :RIGHT one (the query's paths), and how many unitigs the
        search reached (all those such paths reach, if there is none)."""
        is_right = self.mask([right])
        if block not in self.blocked:
            self.blocked[block] = self.mask(a for a, t in self.types.items() if t == block)
        blocked = self.blocked[block]
        starts = np.concatenate([2 * self.tagged.get(left, np.zeros(0, dtype=np.int64)) + s for s in (0, 1)])
        seen = np.zeros(2 * self.nodes, dtype=bool)
        seen[starts] = True
        frontier = starts
        while len(frontier):
            if is_right[frontier // 2].any():
                return True, int(np.unique(np.flatnonzero(seen) // 2).size)
            begin, end = self.indptr[frontier], self.indptr[frontier + 1]
            lengths = end - begin
            offsets = np.repeat(begin - np.cumsum(lengths) + lengths, lengths) + np.arange(lengths.sum())
            nexts = np.unique(self.indices[offsets].astype(np.int64))
            nexts = nexts[~seen[nexts] & (is_right[nexts // 2] | ~blocked[nexts // 2])]
            seen[nexts] = True
            frontier = nexts
        return False, int(np.unique(np.flatnonzero(seen) // 2).size)


def bicoloured_rows(graph: str, top: str, down: str, region: str, maxdepth: str) -> int | str:
    """The row count of bicoloured_bubbles' DuckDB query on DuckDB 2.0, or why it gave none (timeout, error)."""
    query = (QUERIESDIR / BICOLOURED / f"{BICOLOURED}.duckdb.sql").read_text()
    for placeholder, value in ((":COLORTOP", f"'{top}'"), (":COLORDOWN", f"'{down}'"),
                               (":REGION", f"'{region}'"), (":MAXDEPTH", maxdepth)):
        query = query.replace(placeholder, value)
    cmd = [*ENGINE_CMD[DUCKDB20_ENGINE], str(db_dir() / f"{graph}.duckdb")]
    cmd[0] = str(CODE_DIR / "tools" / "bin" / cmd[0])
    try:
        out = subprocess.run(cmd, input=SQL_CSV_PREFIX + query, capture_output=True, text=True,
                             timeout=BICOLOURED_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        log(f"  {BICOLOURED} timed out on {graph} {region}")
        return f"no answer within {BICOLOURED_TIMEOUT_S // 3600} h"
    if out.returncode != 0 or "Error" in out.stderr:
        log(f"  {BICOLOURED} failed: {out.stderr.strip()}")
        return f"failed: {out.stderr.strip().splitlines()[0] if out.stderr.strip() else out.returncode}"
    return len([line for line in out.stdout.splitlines() if line.strip()])


def current(cls: str, graph: str) -> dict[str, list[str]]:
    """The hand-picked .params row of `graph` in each group: its first, the drawn ones following it;
    without the graph name, quotes stripped."""
    rows: dict[str, list[str]] = {}
    for group, fields in read_grouped_rows(QUERIESDIR / cls / f"{cls}.params"):
        if fields[0] == graph:
            rows.setdefault(group, [f.strip("'") for f in fields[1:]])
    return rows


def draw(seed: str, candidates: Sequence[tuple[str, ...]], taken: set[tuple[str, ...]],
         check: Callable[[tuple[str, ...]], bool | None], give_up: Callable[[], bool] = lambda: False
         ) -> list[tuple[str, ...]]:
    """PICKS candidates not in `taken` (nor their swaps), in a random order seeded by `seed`, that pass `check`
    (None: undecided, set aside)."""
    order = sorted(set(candidates))
    random.Random(seed).shuffle(order)
    picked: list[tuple[str, ...]] = []
    tries = 0
    for candidate in order:
        if len(picked) == PICKS or tries == MAX_TRIES or give_up():
            break
        if candidate in taken or candidate[1::-1] + candidate[2:] in taken:
            continue
        tries += 1
        ok = check(candidate)
        log(f"{seed}: {candidate}: {'kept' if ok else 'set aside' if ok is None else 'rejected'}")
        if ok:
            picked.append(candidate)
            taken.add(candidate)
    if len(picked) < PICKS:
        log(f"{seed}: only {len(picked)} of {PICKS} found in {tries} candidates")
    return picked


class Printed(list[str]):
    """Rows printed as soon as they are added, so that a job stopped by its walltime keeps them."""

    def append(self, line: str) -> None:
        print(line, flush=True)
        super().append(line)

    def __iadd__(self, lines: Iterable[str]) -> "Printed":  # type: ignore[override,misc]
        for line in lines:
            self.append(line)
        return self


class BicolouredCheck:
    """Whether bicoloured_bubbles gives rows on every graph; None (set aside) if a check times out or
    fails before any graph gives none."""

    def __init__(self, graphs: list[Graph], top: str, down: str, out: "Printed"):
        self.graphs, self.top, self.down, self.out, self.timeouts = graphs, top, down, out, 0

    def __call__(self, candidate: tuple[str, ...]) -> bool | None:
        undecided = []
        for g in self.graphs:
            n = bicoloured_rows(g.name, self.top, self.down, candidate[0], g.maxdepth())
            if n == 0:
                return False
            if isinstance(n, str):
                undecided.append(f"{g.name} ({n})")
        if undecided:
            self.timeouts += 1
            self.out.append(f"# set aside: '{candidate[0]}' on {', '.join(undecided)}, DuckDB 2.0")
            return None
        return True

    def give_up(self) -> bool:
        return self.timeouts >= BICOLOURED_TIMEOUTS


def row(graph: Graph, values: Iterable[str]) -> str:
    return "    ".join([graph.name, *(f"'{v}'" for v in values), graph.maxdepth()])


def pick_covid(graphs: list[Graph]) -> list[str]:
    """Pairs and regions shared by every covid graph given."""
    out = Printed()
    first = next((g.name for g in graphs if current(REACH, g.name)), graphs[0].name)
    reach = current(REACH, first)
    adjacent = [(a, b) for a, b in zip(COVID_GENES, COVID_GENES[1:])]
    far = [(a, b) for i, a in enumerate(COVID_GENES) for b in COVID_GENES[i + COVID_GAP + 1:]]

    def short(c: tuple[str, ...]) -> bool:
        return all(g.search(c[0], c[1], "Gene")[0] for g in graphs)

    def long_and_none(c: tuple[str, ...]) -> bool:
        return all(g.search(c[0], c[1], "None")[0] and not g.search(c[0], c[1], "Gene")[0] for g in graphs)

    taken = {tuple(r[:2]) for r in reach.values()}
    out.append(f"## {REACH}")
    for group, candidates, check, block in (("short", adjacent, short, "Gene"),
                                            ("long", far, long_and_none, "None")):
        for a, b in draw(f"covid:{group}", candidates, taken, check):
            out.append(f"# <group> {group}")
            out += [row(g, (a, b, block)) for g in graphs]
            if group == "long":
                out.append("# <group> no_path")
                out += [row(g, (a, b, "Gene")) for g in graphs]
    colour_row = current(BICOLOURED, first).get("")
    if colour_row:
        top, down, region, _ = colour_row
        out.append(f"## {BICOLOURED}")
        regions = [(r,) for r in COVID_GENES]
        colours = BicolouredCheck(graphs, top, down, out)
        for (r,) in draw("covid:bicoloured", regions, {(region,)}, colours, colours.give_up):
            out += [row(g, (top, down, r)) for g in graphs]
    return out


def pick_chromosome(graph: Graph) -> list[str]:
    """Exon pairs and regions of one human, wheat or barley graph."""
    out = Printed()
    exons: dict[str, dict[int, str]] = {}
    for a in graph.tagged:
        match = EXON.fullmatch(a)
        if match:
            exons.setdefault(match["transcript"], {})[int(match["rank"])] = a
    consecutive = [(ranks[r], ranks[r + 1]) for ranks in exons.values() for r in ranks if r + 1 in ranks]
    genes = {a for a, t in graph.types.items() if t == "Gene"}
    gene_of = {}
    if genes:
        node_genes: dict[int, set[str]] = {}
        for g in genes:
            for node in graph.tagged.get(g, np.zeros(0, dtype=np.int64)).tolist():
                node_genes.setdefault(node, set()).add(g)
        gene_of = {a: set().union(*(node_genes.get(n, set()) for n in graph.tagged[a].tolist()))
                   for ranks in exons.values() for a in ranks.values()}
    all_exons = sorted(a for ranks in exons.values() for a in ranks.values())
    rng = random.Random(f"{graph.name}:long:pairs")
    distant = []
    for _ in range(20 * MAX_TRIES if len(all_exons) >= 2 else 0):
        a, b = rng.sample(all_exons, 2)
        if (gene_of[a] and gene_of[b] and not gene_of[a] & gene_of[b]) if genes else \
                EXON.fullmatch(a)["transcript"] != EXON.fullmatch(b)["transcript"]:  # type: ignore[index]
            distant.append((a, b))
    half = graph.nodes / 2

    def no_path(c: tuple[str, ...]) -> bool:
        found, reached = graph.search(c[0], c[1], "Exon")
        return not found and reached > half

    reach = current(REACH, graph.name)
    taken = {tuple(r[:2]) for r in reach.values()}
    out.append(f"## {REACH}")
    checks = {
        "short": (consecutive, lambda c: not np.intersect1d(graph.tagged[c[0]], graph.tagged[c[1]]).size
                  and graph.search(c[0], c[1], "Exon")[0]),
        "long": (distant, lambda c: graph.search(c[0], c[1], "Exon")[0]),
        "no_path": (consecutive, no_path),
    }
    for group, (candidates, check) in checks.items():
        picked = draw(f"{graph.name}:{group}", candidates, taken, check)
        if picked:
            out.append(f"# <group> {group}")
            out += [row(graph, (a, b, "Exon")) for a, b in picked]
    colour_row = current(BICOLOURED, graph.name).get("")
    if colour_row:
        top, down, region, _ = colour_row
        out.append(f"## {BICOLOURED}")
        kind = graph.types.get(region)
        regions = [(a,) for a, t in graph.types.items() if t == kind and a in graph.tagged]
        colours = BicolouredCheck([graph], top, down, out)
        picked = draw(f"{graph.name}:bicoloured", regions, {(region,)}, colours, colours.give_up)
        out += [row(graph, (top, down, r)) for (r,) in picked]
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description="Draws parameter instances; prints the .params rows to add.")
    parser.add_argument("graphs", nargs="+", metavar="GRAPH")
    args = parser.parse_args()
    covid = [g for g in args.graphs if g.startswith("covid_")]
    others = [g for g in args.graphs if not g.startswith("covid_")]
    if covid:
        log(f"loading {', '.join(covid)}")
        pick_covid([Graph.load(g) for g in covid])
    for name in others:
        log(f"loading {name}")
        pick_chromosome(Graph.load(name))


if __name__ == "__main__":
    main()
