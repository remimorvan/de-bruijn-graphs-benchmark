#!/usr/bin/env python3
"""Plots the query times of benchmark runs, one PDF per query class and group (see .agents/plots.md)."""

import argparse
import collections
import csv
import hashlib
import io
import math
import os
import re
import shlex
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
import tomllib
from dataclasses import dataclass, replace
from pathlib import Path
from typing import IO, Any, NoReturn, TextIO, cast

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from fontTools.ttLib import TTFont
from matplotlib import font_manager, patheffects
from matplotlib.axes import Axes
from matplotlib.colors import is_color_like
from matplotlib.figure import Figure
from matplotlib.gridspec import GridSpec
from matplotlib.lines import Line2D
from matplotlib.transforms import offset_copy

HERE = Path(__file__).resolve().parent
sys.path.append(str(HERE.parent))
from utils import database_sizes
# the results worktree, as for the benchmark (utils/run_state.py)
RESULTS_DIR = HERE.parent.parent / "results"
# set by plot_times.sh: how it was invoked, for plot.log
ARGV0_ENV = "DBG_PLOT_ARGV0"

# the paper's \textwidth, in inches
TEXT_WIDTH = 506.30 / 72.27

INK, INK2, MUTED = "#0b0b0b", "#52514e", "#6f6e69"
GRID, AXIS, BAND = "#e1e0d9", "#c3c2b7", "#f3f2ee"
BLUE, PINK, ORANGE, GREEN, PURPLE = "#2196F3", "#E91E63", "#F59200", "#4CAF50", "#9C27B0"
PALETTE = {"blue": BLUE, "pink": PINK, "orange": ORANGE, "green": GREEN, "purple": PURPLE}
# a marker's fill: full, none (hollow), or the half that is filled
FILLS = ("full", "none", "left", "right", "top", "bottom")
# size factor of a marker, in the panels and the legend; 1 if absent
MARKER_SCALE = {"p": 1.44, "v": 1.2, "P": 1.3, "X": 1.3}
ENGINES_FILE = HERE / "engines.toml"
# (engine, suffix) -> the engine its query `<class><suffix>` is plotted as
VARIANTS = {("neo4j", "_gds"): "neo4j_gds", ("neo4j", "_all"): "neo4j"}

CLUSTERS = ["covid", "human", "wheat", "barley"]
CLUSTER_NAMES = {"covid": "SARS-CoV-2", "human": "Human", "wheat": "Bread wheat", "barley": "Barley"}
GRAPH_NAME = re.compile(r"(?P<data>.+)_k(?P<k>\d+)_f(?P<f>\d+)")
DATA_NAME = {
    "covid": re.compile(r"covid_(?P<id>\d+)g"),
    "human": re.compile(r"human_chr(?P<id>\w+)"),
    "wheat": re.compile(r"wheat_chr(?P<id>\w+)"),
    "barley": re.compile(r"barley_chr(?P<id>\w+)"),
}

# EXPORT_TIMEOUT, EXPORT_OOM, NOEXPORT: not time.csv values, but a query not run because its database's export
# timed out, ran out of memory, or failed otherwise
# WRONG: not a time.csv value, but an output that varies between repetitions or is not the run's most common one
FAILURES = {"TIMEOUT": "timeout", "DISKFULL": "disk full", "OOM": "out of memory",
            "EXPORT_TIMEOUT": "export timeout", "EXPORT_OOM": "export out of memory", "NOEXPORT": "export failed",
            "NOT_IMPLEMENTED": "not implemented yet", "WRONG": "wrong answer",
            "NOT_EXPRESSIBLE": "not expressible"}
# time.csv values of a query with no file for the engine, also with a blank repetition
NOT_RUN = ("NOT_IMPLEMENTED", "NOT_EXPRESSIBLE")
NOT_PLOTTED = ("ERROR", "SKIPPED")
# time.csv value of a query not run, its export having failed -> its band; others: NOEXPORT
EXPORT_FAILURES = {"TIMEOUT": "EXPORT_TIMEOUT", "OOM": "EXPORT_OOM", "MEMLIMIT": "EXPORT_OOM"}
# time.csv value of an engine that ran out of the memory it may use, plotted in the "out of memory" band
MEMLIMIT = "MEMLIMIT"
EXPORT_BANDS = (*EXPORT_FAILURES.values(), "NOEXPORT")
PLOT_HEIGHT, BAND_HEIGHT, BAND_GAP = 1.6, 0.11, 0.06
TITLE_HEIGHT = 0.27
LEGEND_ROW_HEIGHT = 0.15  # in inches, one row of the engine legend
# in inches: between the panels and the right-hand legend, and between its categories
LEGEND_GAP, LEGEND_CATEGORY_GAP = 0.4, 0.08
RIGHT_MARGIN = 0.03
GRAPH_LINE_EXTEND = 5 / 72  # in inches, 5 pt below and above canvas
MAX_COLUMNS = 6
MIN_COLUMNS = 4
ROW_GAP = 0.73
# fewest repetitions of a query whose quartiles are drawn, as in utils/recording.py
QUARTILES_FROM = 5
DACHSHUND = HERE / "dachshund.png"
# the paper's label halo, `\contourlength{.9pt}`, on each side of the stroke
HALO = [patheffects.withStroke(linewidth=1.8, foreground="white")]


@dataclass(frozen=True)
class Timing:
    """The median time of a query's repetitions, and its quartiles from QUARTILES_FROM of them, in seconds;
    for a compiled engine, also the median of the execution times its time includes (its compile time excluded)."""

    median: float
    q1: float | None = None
    q3: float | None = None
    execution: float | None = None


Result = Timing | str
Key = tuple[str, str, str, str]


@dataclass(frozen=True)
class Sizes:
    nodes: int | None
    genomes: int | None
    csv_bytes: int | None


SIZE_COLUMNS = {
    "nodes": "nodes",
    "genomes": "genomes",
    "csv_bytes": "csv size (bytes)",
}


@dataclass(frozen=True)
class Database:
    name: str
    cluster: str
    label: str
    order: int | None
    sizes: Sizes
    k: int
    f: int


@dataclass(frozen=True)
class Style:
    """How an engine is drawn: its legend name, row and category, and its marker."""

    name: str
    colour: str
    marker: str
    fill: str
    legend_row: int
    category: str


@dataclass(frozen=True)
class Engines:
    """The engines to plot, in order, the distance between neighbours in a column,
    and the categories of the right-hand legend, in order."""

    styles: dict[str, Style]
    offset_step: float
    categories: list[str]


# an engine's vote on a query whose outputs differ (disputes())
MOST_COMMON, OTHER_OUTPUT, VARIES, TIE = "most common", "other output", "varies", "tie"
UNKNOWN_ENGINE = "not plotted (unknown engine)"
WRONG_VOTES = (OTHER_OUTPUT, VARIES)
# ANSI colour of a vote's rows in the "Differing outputs" warning: red, yellow
VOTE_COLOURS = {OTHER_OUTPUT: "31", VARIES: "31", TIE: "33"}


@dataclass(frozen=True)
class Output:
    """An engine's output on a disputed query, with its vote; one per repetition (`repetition` set) when they vary."""

    engine: str
    repetition: str
    rows: str
    sha: str
    vote: str


@dataclass(frozen=True)
class Dispute:
    """A query of a run whose outputs differ across engines or repetitions."""

    run: Path
    db: str
    cls: str
    query: str
    outputs: tuple[Output, ...]


@dataclass
class Data:
    results: dict[Key, Result]
    databases: dict[str, Database]
    # each experiment's group and timeout (s), from the run its result comes from
    groups: dict[Key, str]
    timeouts: dict[Key, float]
    # each experiment's export timeout (s; None: none), from the run its result comes from
    export_timeouts: dict[Key, float | None]
    # (graph, class, group) -> its parameter instances
    instances: dict[tuple[str, str, str], set[str]]


def note(title: str, message: str) -> None:
    """A warning under its headline, bold and orange on a terminal, after an empty line."""
    headline = f"\033[1;38;5;214m{title}\033[0m" if sys.stderr.isatty() else title
    print(f"\n{headline}\n{message}", file=sys.stderr)


def listing(items: list[str], limit: int = 12) -> str:
    shown = [f"  {item}" for item in items[:limit]]
    if len(items) > limit:
        shown.append(f"  … and {len(items) - limit} more")
    return "\n".join(shown)


def table(header: list[str], rows: list[list[str]], limit: int | None = 12, indent: str = "  ",
          colours: list[str | None] | None = None) -> str:
    """rows under header in aligned columns, integer columns right-aligned, each row in its colour (an ANSI
    code, on a terminal); past limit rows, how many are left out."""
    shown = rows if limit is None else rows[:limit]
    widths = [max(len(row[i]) for row in [header, *shown]) for i in range(len(header))]
    numeric = [any(row[i] for row in shown) and all(row[i].isdigit() for row in shown if row[i])
               for i in range(len(header))]
    lines = ["  ".join(cell.rjust(w) if right else cell.ljust(w)
                       for cell, w, right in zip(row, widths, numeric)).rstrip()
             for row in [header, *shown]]
    if colours is not None and sys.stderr.isatty():
        lines[1:] = [f"\033[{c}m{line}\033[0m" if c else line for line, c in zip(lines[1:], colours)]
    lines = [indent + line for line in lines]
    if limit is not None and len(rows) > limit:
        lines.append(f"{indent}… and {len(rows) - limit} more")
    return "\n".join(lines)


def read_timeout_s(run: Path) -> float:
    log = run / "environment.log"
    match = (
        re.search(r"^timeout\s+(\d+) ms$", log.read_text(), re.MULTILINE)
        if log.exists()
        else None
    )
    if match is None:
        sys.exit(f"plot_times: no timeout found in {log}")
    return int(match[1]) / 1000


def read_export_timeout_s(run: Path) -> float | None:
    """The run's export timeout, None for none (or a run that does not give it)."""
    log = run / "environment.log"
    match = (
        re.search(r"^export timeout\s+(.*)$", log.read_text(), re.MULTILINE)
        if log.exists()
        else None
    )
    if match is None or match[1] == "none":
        return None
    try:
        return float(match[1].removesuffix(" min")) * 60
    except ValueError:
        sys.exit(f"plot_times: unreadable export timeout in {log}: {match[1]}")


def read_sizes(run: Path) -> dict[str, Sizes]:
    path = run / "databases.csv"
    if not path.exists():
        sys.exit(
            f"plot_times: {run} has no databases.csv (the run predates it), so its graphs' sizes are unknown"
        )
    sizes = {}
    with path.open(newline="") as f:
        reader = csv.DictReader(f)
        missing = [
            c for c in SIZE_COLUMNS.values() if c not in (reader.fieldnames or [])
        ]
        if missing:
            sys.exit(
                f"plot_times: {path} lacks the columns {', '.join(missing)} (written by an older benchmark)"
            )
        for row in reader:
            sizes[row["database"]] = Sizes(
                *(int(row[c]) if row[c] else None for c in SIZE_COLUMNS.values())
            )
    return sizes


def read_engines(path: Path) -> Engines:
    def fail(message: str) -> NoReturn:
        sys.exit(f"plot_times: {path}: {message}")

    try:
        doc = tomllib.loads(path.read_text())
    except OSError as e:
        fail(e.strerror or str(e))
    except tomllib.TOMLDecodeError as e:
        fail(str(e))
    if "offset_step" not in doc:
        fail("no offset_step")
    offset_step = doc.pop("offset_step")
    if (
        isinstance(offset_step, bool)
        or not isinstance(offset_step, (int, float))
        or offset_step <= 0
    ):
        fail(f"offset_step must be a positive number, not {offset_step!r}")
    if "categories" not in doc:
        fail("no [categories] table")
    categories = doc.pop("categories")
    if not isinstance(categories, dict) or not all(
        isinstance(t, str) for t in categories.values()
    ):
        fail(f"[categories] must map colours to titles, not {categories!r}")
    types = {
        "name": str,
        "colour": str,
        "marker": str,
        "fill": str,
        "legend_row": int,
    }
    styles = {}
    for engine, entry in doc.items():
        if not isinstance(entry, dict):
            fail(f"unknown key {engine} (an engine is a table, [{engine}])")
        missing = [k for k in types if k not in entry]
        unknown = [k for k in entry if k not in types]
        if missing or unknown:
            fail(
                f"[{engine}] "
                + "; ".join(
                    f"{what}: {', '.join(keys)}"
                    for what, keys in (("missing", missing), ("unknown", unknown))
                    if keys
                )
            )
        for key, t in types.items():
            value = entry[key]
            if not isinstance(value, t) or (t is int and isinstance(value, bool)):
                fail(f"[{engine}] {key} must be a {t.__name__}, not {value!r}")
        colour = (
            PALETTE[entry["colour"]] if entry["colour"] in PALETTE else entry["colour"]
        )
        if not is_color_like(colour):
            fail(
                f"[{engine}] colour {entry['colour']!r} is neither {', '.join(PALETTE)} nor a matplotlib colour"
            )
        if entry["marker"] not in Line2D.markers:
            fail(f"[{engine}] marker {entry['marker']!r} is not a matplotlib marker")
        if entry["fill"] not in FILLS:
            fail(
                f"[{engine}] fill must be one of {', '.join(FILLS)}, not {entry['fill']!r}"
            )
        if entry["legend_row"] < 1:
            fail(
                f"[{engine}] legend_row must be at least 1, not {entry['legend_row']}"
            )
        if entry["colour"] not in categories:
            fail(f"[{engine}] colour {entry['colour']!r} has no title in [categories]")
        styles[engine] = Style(
            entry["name"],
            colour,
            entry["marker"],
            entry["fill"],
            entry["legend_row"],
            categories[entry["colour"]],
        )
    if not styles:
        fail("no engines")
    unused = [c for c in categories if all(doc[e]["colour"] != c for e in styles)]
    if unused:
        fail(f"[categories] {', '.join(unused)}: no engine has this colour")
    return Engines(styles, float(offset_step), list(dict.fromkeys(categories.values())))


def parse_database(name: str, sizes: Sizes) -> Database | None:
    graph = GRAPH_NAME.fullmatch(name)
    if graph is None:
        return None
    k, f = int(graph["k"]), int(graph["f"])
    for cluster, pattern in DATA_NAME.items():
        data = pattern.fullmatch(graph["data"])
        if data is None:
            continue
        if cluster == "covid":
            n = int(data["id"])
            return Database(name, cluster, fmt_count(n), n, sizes, k, f)
        label = f"chr {data['id']}"
        return Database(name, cluster, label, sizes.nodes, sizes, k, f)
    return None


def confirm_duplicates(duplicates: dict[Key, list[Path]]) -> None:
    rows = [
        [q, db, e, ", ".join(str(r) for r in runs)]
        for (db, e, _, q), runs in sorted(duplicates.items())
    ]
    note(
        "Experiments in several runs",
        f"{len(rows)} experiment(s) appear in more than one run:\n"
        f"{table(['query', 'graph', 'engine', 'runs'], rows)}\n"
        "Each takes its value (a time or a status) from the last of its runs on the command line; "
        "the values from the other runs are ignored."
    )
    if not sys.stdin.isatty():
        sys.exit("plot_times: stopping, as there is no terminal to confirm on")
    try:
        answer = input("Continue? [y/N] ")
    except (EOFError, KeyboardInterrupt):
        print(file=sys.stderr)
        answer = ""
    # input() writes its prompt past the Tee
    if isinstance(sys.stderr, Tee):
        sys.stderr.record(f"Continue? [y/N] {answer}\n")
    if answer.strip().lower() not in ("y", "yes"):
        sys.exit("plot_times: stopped")


def series(engine: str, cls: str, query: str) -> tuple[str, str]:
    """The plotted engine and query instance of a time.csv row: a query
    `<class><suffix>[…]` of a variant in VARIANTS is its variant's engine on `<class>[…]`."""
    for (variant_of, suffix), variant in VARIANTS.items():
        name = cls + suffix
        if engine == variant_of and (query == name or query.startswith(name + "[")):
            return variant, cls + query[len(name):]
    return engine, query


def asymmetric_counts(run: Path, engines: Engines) -> list[list[str]]:
    """Each graph, plotted engine and swapped instance (result.csv's `swap of`) of the run whose
    row count differs from its count on the instance it swaps, both having an output."""
    path = run / "result.csv"
    if not path.exists():
        return []
    counts: dict[tuple[str, str, str], set[str]] = {}
    swaps: set[tuple[str, str, str, str]] = set()
    with path.open(newline="") as f:
        for row in csv.DictReader(f):
            engine, query = series(row["engine"], row["query class"], row["query"])
            if engine not in engines.styles:
                continue
            if row["sha256"]:
                counts.setdefault((row["database"], engine, query), set()).add(row["rows"])
            if row.get("swap of"):
                _, original = series(row["engine"], row["query class"], row["swap of"])
                swaps.add((row["database"], engine, original, query))
    return [[db, engine, original, ", ".join(sorted(counts[(db, engine, original)])), swapped,
             ", ".join(sorted(counts[(db, engine, swapped)])), str(run)]
            for db, engine, original, swapped in sorted(swaps)
            if (db, engine, original) in counts and (db, engine, swapped) in counts
            and counts[(db, engine, original)] != counts[(db, engine, swapped)]]


def disputes(run: Path, engines: Engines) -> list[Dispute]:
    """The queries of run's result.csv whose hashes differ across engines or repetitions. An engine whose
    repetitions differ varies; every other plotted engine votes for its hash, the hash with strictly the most
    votes is the most common and the others are other outputs; with no such hash, the voting engines tie."""
    path = run / "result.csv"
    if not path.exists():
        return []
    # (graph, class, query) -> engine -> its hashed repetitions: (repetition, rows, sha256)
    outputs: dict[tuple[str, str, str], dict[str, list[tuple[str, str, str]]]] = {}
    with path.open(newline="") as f:
        for row in csv.DictReader(f):
            if not row["sha256"]:
                continue
            engine, query = series(row["engine"], row["query class"], row["query"])
            outputs.setdefault((row["database"], row["query class"], query), {}).setdefault(engine, []).append(
                (row.get("repetition") or "", row["rows"], row["sha256"]))
    order = {engine: i for i, engine in enumerate(engines.styles)}
    found = []
    for (db, cls, query), by_engine in sorted(outputs.items()):
        shas = {engine: {sha for _, _, sha in reps} for engine, reps in by_engine.items()}
        if len(set().union(*shas.values())) < 2:
            continue
        votes = collections.Counter(
            sha for engine, s in shas.items() if engine in engines.styles and len(s) == 1 for sha in s)
        ranked = votes.most_common(2)
        top = ranked[0][0] if ranked and (len(ranked) == 1 or ranked[0][1] > ranked[1][1]) else None
        lines: list[Output] = []
        for engine in sorted(by_engine, key=lambda e: (order.get(e, len(order)), e)):
            reps = by_engine[engine]
            if len(shas[engine]) > 1:
                vote = VARIES if engine in engines.styles else UNKNOWN_ENGINE
                lines += [Output(engine, r, n, sha, vote) for r, n, sha in reps]
                continue
            if engine not in engines.styles:
                vote = UNKNOWN_ENGINE
            elif top is None:
                vote = TIE
            else:
                vote = MOST_COMMON if shas[engine] == {top} else OTHER_OUTPUT
            lines.append(Output(engine, "", reps[0][1], reps[0][2], vote))
        found.append(Dispute(run, db, cls, query, tuple(lines)))
    return found


def differing_outputs(found: list[Dispute], results: dict[Key, Result], seen: dict[Key, list[Path]],
                      dropped: dict[Key, str], plotted_graphs: set[str]) -> None:
    """The disputes as a warning, one table per query, each engine's vote with where a wrong one is plotted."""
    wrong: set[Key] = set()
    ties = 0
    blocks = []
    for d in found:
        rows, colours = [], []
        for o in d.outputs:
            key = (d.db, o.engine, d.cls, d.query)
            runs = seen.get(key, [])
            current = bool(runs) and runs[-1] == d.run
            verdict = o.vote
            if o.vote in WRONG_VOTES and current:
                value = results.get(key)
                if d.db not in plotted_graphs:
                    verdict += ", graph not plotted"
                elif value == "WRONG":
                    verdict += ", in the 'wrong answer' band"
                    wrong.add(key)
                elif isinstance(value, str):
                    verdict += f", in the '{FAILURES[value]}' band"
                elif value is None:
                    verdict += f", not plotted ({dropped.get(key, 'no time')})"
            elif o.vote in WRONG_VOTES and not runs:
                verdict += ", not in time.csv"
            if runs and not current:
                verdict += f"; overridden by {runs[-1]}"
            rows.append([o.engine, o.repetition, o.rows, o.sha[:12], verdict])
            colours.append(VOTE_COLOURS.get(o.vote))
        ties += any(o.vote == TIE for o in d.outputs)
        blocks.append(f"  {d.query} on {d.db} ({d.run})\n"
                      + table(["engine", "rep", "rows", "sha256", "verdict"], rows, limit=None, indent="    ",
                            colours=colours))
    note(
        "Differing outputs",
        f"{len(found)} query(ies) whose outputs differ across engines or repetitions; {len(wrong)} experiment(s) "
        f"in the 'wrong answer' band; {ties} with tied votes, no voting engine plotted as wrong:\n\n" + "\n\n".join(blocks)
    )


def figure_name(cls: str, group: str) -> str:
    return f"{cls}.{group}" if group else cls


def load(runs: list[Path], engines: Engines) -> Data:
    results: dict[Key, Result] = {}
    groups: dict[Key, str] = {}
    timeouts: dict[Key, float] = {}
    export_timeouts: dict[Key, float | None] = {}
    instances: dict[tuple[str, str, str], set[str]] = {}
    seen: dict[Key, list[Path]] = {}
    sizes: dict[str, Sizes] = {}
    size_runs: dict[str, Path] = {}
    unknown_engines, not_plotted, below_1ms = set(), [], 0
    lost_exports: set[tuple[str, str, str]] = set()
    asymmetric: list[list[str]] = []
    memlimits: dict[tuple[str, ...], None] = {}
    found: list[Dispute] = []
    # each experiment's failure, when it is not plotted for it
    dropped: dict[Key, str] = {}
    for run in runs:
        if not run.is_dir():
            sys.exit(
                f"plot_times: {run} {'is not a directory' if run.exists() else 'does not exist'}"
            )
        if not (run / "time.csv").exists():
            sys.exit(f"plot_times: {run} has no time.csv")
        for name, size in read_sizes(run).items():
            if name in sizes and sizes[name] != size:
                sys.exit(
                    f"plot_times: {name} has different sizes in {size_runs[name]} ({sizes[name]}) "
                    f"and in {run} ({size})"
                )
            sizes[name], size_runs[name] = size, run
        repetitions: dict[Key, list[str]] = {}
        executions: dict[Key, list[str]] = {}
        settings: dict[Key, tuple[str, float]] = {}
        run_export_timeout = read_export_timeout_s(run)
        with (run / "time.csv").open(newline="") as f:
            reader = csv.DictReader(f)
            # runs from before the group and timeout columns: one timeout, no group
            run_timeout = (
                None
                if "timeout (in ms)" in (reader.fieldnames or [])
                else read_timeout_s(run)
            )
            for row in reader:
                db, engine, cls, query, value = (
                    row["database"],
                    row["engine"],
                    row["query class"],
                    row["query"],
                    row["time (in ms)"],
                )
                engine, query = series(engine, cls, query)
                if engine not in engines.styles:
                    unknown_engines.add(engine)
                    continue
                if value == MEMLIMIT:
                    lost = row.get("repetition") == ""
                    memlimits[(db, engine, "(its export)" if lost else query, str(run))] = None
                # a blank repetition: the query was not run, its export having failed
                if row.get("repetition") == "" and value not in NOT_RUN:
                    value = EXPORT_FAILURES.get(value, "NOEXPORT")
                elif value == MEMLIMIT:
                    value = "OOM"
                repetitions.setdefault((db, engine, cls, query), []).append(value)
                executions.setdefault((db, engine, cls, query), []).append(row.get("execution time (in ms)") or "")
                settings[(db, engine, cls, query)] = (
                    row.get("group") or "",
                    run_timeout
                    if run_timeout is not None
                    else int(row["timeout (in ms)"]) / 1000,
                )
        for key, values in repetitions.items():
            db, engine, cls, query = key
            seen.setdefault(key, []).append(run)
            groups[key], timeouts[key] = settings[key]
            export_timeouts[key] = run_export_timeout
            failure = next(
                (v for v in values if v in NOT_PLOTTED or v in FAILURES), None
            )
            if failure in NOT_PLOTTED:
                not_plotted.append([query, db, engine, failure, str(run)])
                dropped[key] = failure
                results.pop(key, None)
            elif failure is not None:
                dropped.pop(key, None)
                if failure in EXPORT_BANDS:
                    lost_exports.add((db, engine, FAILURES[failure]))
                results[key] = failure
            else:
                dropped.pop(key, None)
                ms = [int(v) for v in values]
                below_1ms += ms.count(0)
                seconds = [max(t, 1) / 1000 for t in ms]
                quartiles = (
                    statistics.quantiles(seconds, n=4, method="inclusive")
                    if len(seconds) >= QUARTILES_FROM
                    else None
                )
                execution_ms = executions[key]
                results[key] = Timing(
                    statistics.median(seconds),
                    quartiles[0] if quartiles else None,
                    quartiles[2] if quartiles else None,
                    statistics.median(max(int(t), 1) / 1000 for t in execution_ms)
                    if all(execution_ms) else None,
                )
        run_disputes = disputes(run, engines)
        found += run_disputes
        asymmetric += asymmetric_counts(run, engines)
        wrong = {(d.db, o.engine, d.cls, d.query) for d in run_disputes for o in d.outputs if o.vote in WRONG_VOTES}
        for key in sorted(wrong & repetitions.keys()):
            if isinstance(results.get(key), Timing):
                results[key] = "WRONG"
    for key in seen:
        instances.setdefault((key[0], key[2], groups[key]), set()).add(key[3])
    duplicates = {key: rs for key, rs in seen.items() if len(rs) > 1}
    if duplicates:
        confirm_duplicates(duplicates)
    if unknown_engines:
        note("Unknown engines", f"not plotted: {', '.join(sorted(unknown_engines))}")
    if not_plotted:
        note(
            "Errors",
            f"{len(not_plotted)} experiment(s) without a time are not plotted:\n"
            + table(["query", "graph", "engine", "status", "run"], not_plotted)
        )
    if lost_exports:
        note(
            "Failed exports",
            f"{len(lost_exports)} graph and engine pair(s) whose export failed, in an export band:\n"
            + table(["graph", "engine", "band"],
                    [list(lost) for lost in sorted(lost_exports)])
        )
    if memlimits:
        note(
            "Engine memory limits",
            f"{len(memlimits)} experiment(s) whose engine ran out of the memory it may use (MEMLIMIT), "
            "in an out-of-memory band:\n"
            + table(["graph", "engine", "query", "run"], [list(m) for m in memlimits])
        )
    if asymmetric:
        note(
            "Row counts differ between orientations",
            f"{len(asymmetric)} swapped instance(s) whose row count differs from the instance they swap:\n"
            + table(["graph", "engine", "query", "rows", "swapped", "rows", "run"], asymmetric)
        )
    if below_1ms:
        note(
            "Times of 0 ms",
            f"{below_1ms} time(s) of 0 ms are plotted at 1 ms, the resolution of time.csv"
        )
    databases, outside, unknown = {}, [], []
    for name in sorted({key[0] for key in results}):
        size = sizes.get(name, Sizes(None, None, None))
        parsed = parse_database(name, size)
        if parsed is None:
            outside.append(name)
            continue
        databases[name] = parsed
        if None in vars(size).values():
            unknown.append(name)
    if outside:
        note("Graphs outside the clusters", f"not plotted: {', '.join(outside)}")
    if unknown:
        note(
            "Unknown sizes",
            f"graphs of partly or wholly unknown size, shown with '?': {', '.join(unknown)}"
        )
    for cluster in CLUSTERS:
        names = sorted(d.name for d in databases.values() if d.cluster == cluster)
        if len({(databases[n].k, databases[n].f) for n in names}) > 1:
            sys.exit(
                f"plot_times: the {cluster} graphs mix values of k or f: {', '.join(names)}"
            )
    results = {k: v for k, v in results.items() if k[0] in databases}
    figure_timeouts: dict[tuple[str, str], dict[float, set[Path]]] = {}
    for key in results:
        figure_timeouts.setdefault((key[2], groups[key]), {}).setdefault(
            timeouts[key], set()
        ).add(seen[key][-1])
    mixed = [
        f"  {figure_name(cls, group)}: "
        + "; ".join(
            f"{t:g} s in {', '.join(sorted(map(str, rs)))}"
            for t, rs in sorted(ts.items())
        )
        for (cls, group), ts in sorted(figure_timeouts.items())
        if len(ts) > 1
    ]
    if mixed:
        sys.exit(
            "plot_times: one figure, one timeout; these mix several:\n"
            + "\n".join(mixed)
        )
    if found:
        differing_outputs(found, results, seen, dropped, set(databases))
    return Data(results, databases, groups, timeouts, export_timeouts, instances)


def setup_style(halo: bool) -> None:
    try:
        found = subprocess.run(
            ["kpsewhich", "LinLibertine_R.otf"], capture_output=True, text=True
        ).stdout.strip()
    except OSError:
        found = ""
    if not found:
        sys.exit(
            "plot_times: kpsewhich cannot find LinLibertine_R.otf (TeX Live's libertine package)"
        )
    fonts = Path(found).parent
    names = [
        "LinLibertine_R.otf",
        "LinLibertine_RI.otf",
        "LinLibertine_RB.otf",
        "LinBiolinum_R.otf",
    ]
    missing = [name for name in names if not (fonts / name).exists()]
    if missing:
        sys.exit(
            f"plot_times: {', '.join(missing)} not found in {fonts} (TeX Live's libertine package)"
        )
    for name in names:
        font_manager.fontManager.addfont(str(fonts / name))
    regular = fonts / "LinLibertine_R.otf"
    digest = hashlib.sha256(regular.read_bytes()).hexdigest()[:12]
    sc_path = (
        Path(tempfile.gettempdir()) / f"LinLibertine_SC-{os.getuid()}-{digest}.otf"
    )
    if not sc_path.exists():
        font = TTFont(regular)
        cmap = font.getBestCmap()
        for c in "abcdefghijklmnopqrstuvwxyz":
            cmap[ord(c)] = f"{c}.sc"
        for r in font["name"].names:
            if r.nameID in (1, 4, 6):
                s = r.toUnicode() + " SC"
                r.string = (
                    s.encode("utf-16-be") if r.isUnicode() else s.encode("latin1")
                )
        with tempfile.NamedTemporaryFile(
            dir=sc_path.parent, prefix=sc_path.stem, suffix=".tmp", delete=False
        ) as tmp:
            try:
                font.save(tmp)
            except BaseException:
                os.unlink(tmp.name)
                raise
        os.replace(tmp.name, sc_path)
    font_manager.fontManager.addfont(str(sc_path))
    plt.rcParams.update(
        {
            "font.family": "Linux Libertine O",
            "mathtext.fontset": "custom",
            "mathtext.rm": "Linux Libertine O",
            "font.size": 8,
            "axes.labelsize": 8,
            "axes.titlesize": 8,
            "legend.fontsize": 7,
            "xtick.labelsize": 7,
            "ytick.labelsize": 7,
            "text.color": INK,
            "axes.labelcolor": INK2,
            "xtick.color": MUTED,
            "ytick.color": MUTED,
            "xtick.labelcolor": INK2,
            "ytick.labelcolor": INK2,
            "axes.edgecolor": AXIS,
            "axes.linewidth": 0.6,
            "xtick.major.width": 0.6,
            "ytick.major.width": 0.6,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "legend.frameon": False,
            "pdf.fonttype": 42,
            "path.effects": HALO if halo else [],
        }
    )


def sig2(x: float) -> str:
    return f"{float(f'{x:.2g}'):,g}"


def fmt_time(t: float) -> str:
    return f"{sig2(t)} s" if t >= 1 else f"{sig2(t * 1000)} ms"


def fmt_count(n: int) -> str:
    for scale, prefix in ((1e9, "G"), (1e6, "M"), (1e3, "k")):
        if n >= scale:
            return f"{sig2(n / scale)} {prefix}"
    return str(n)


def fmt_bytes(n: int) -> str:
    return f"{fmt_count(n)}B" if n >= 1e3 else f"{n} B"


def class_title(cls: str) -> str:
    return " ".join(w.capitalize() for w in cls.split("_"))


def describe(cluster: str, dbs: list[Database]) -> str:
    if cluster == "covid":
        return "by number of genomes"
    genomes = {d.sizes.genomes for d in dbs}
    if len(genomes) == 1 and None not in genomes:
        return f"{genomes.pop()} genomes each"
    return ""


@dataclass
class TimeScale:
    lo: float
    hi: float
    bands: dict[str, tuple[float, float]]
    top: float
    decades_per_inch: float

    def position(self, r: Result) -> float:
        if isinstance(r, Timing):
            return r.median
        a, b = self.bands[r]
        return math.sqrt(a * b)


def time_scale(
    values: list[Result], timeout_s: float, quartiles: bool, failures: list[str]
) -> TimeScale:
    measured = [
        v.median if v.q1 is None or not quartiles else v.q1
        for v in values
        if isinstance(v, Timing)
    ] + [v.execution for v in values if isinstance(v, Timing) and v.execution is not None]
    hi = timeout_s
    lo = 10 ** math.floor(math.log10(min(measured) / 1.5)) if measured else hi / 1000
    decades_per_inch = math.log10(hi / lo) / (
        PLOT_HEIGHT - BAND_GAP - len(failures) * BAND_HEIGHT
    )
    band_factor = 10 ** (decades_per_inch * BAND_HEIGHT)
    bands, start = {}, hi * 10 ** (decades_per_inch * BAND_GAP)
    for f in failures:
        bands[f] = (start, start * band_factor)
        start *= band_factor
    return TimeScale(lo, hi, bands, start, decades_per_inch)


def band_label(failure: str, timeout_s: float, export_limit: str) -> str:
    if failure == "TIMEOUT":
        return f"{FAILURES[failure]} ({sig2(timeout_s / 60)} min)"
    if failure == "EXPORT_TIMEOUT" and export_limit:
        return f"{FAILURES[failure]} ({export_limit})"
    return FAILURES[failure]


def export_limit_label(timeouts: set[float | None]) -> str:
    """The export timeout of a figure's runs, for its band's label: "" if none."""
    if len(timeouts) > 1:
        return "varying"
    (t,) = timeouts
    return "" if t is None else f"{sig2(t / 60)} min"


def draw_time_axis(
    ax: Axes, scale: TimeScale, label: str, band_alpha: float | None, export_limit: str
) -> None:
    ks = range(math.floor(math.log10(scale.lo)), math.floor(math.log10(scale.hi)) + 1)
    decades = [10.0**k for k in ks if scale.lo <= 10.0**k <= scale.hi]
    halves = [
        10.0 ** (k + 0.5) for k in ks if scale.lo <= 10.0 ** (k + 0.5) <= scale.hi
    ]
    ax.set_yscale("log")
    ax.set_ylim(scale.lo, scale.top)
    ax.set_yticks(
        decades + [math.sqrt(a * b) for a, b in scale.bands.values()],
        [fmt_time(v) for v in decades] + [band_label(f, scale.hi, export_limit) for f in scale.bands],
    )
    ax.set_ylabel(label)
    ax.minorticks_off()
    ax.grid(False)
    for v in decades + halves:
        ax.axhline(v, color=GRID, lw=0.5, zorder=0, path_effects=[])
    for a, b in scale.bands.values():
        ax.axhspan(a, b, color=BAND, alpha=band_alpha, lw=0, zorder=0, path_effects=[])
    for _, b in list(scale.bands.values())[:-1]:
        ax.axhline(b, color="white", lw=1.0, zorder=0.5, path_effects=[])


def align_time_labels(fig: Figure, axes: list[Axes], scale: TimeScale) -> None:
    """Centres the time label vertically on the measured range, and horizontally between the left edges of
    the band labels and of the measured range's tick labels."""
    fig.canvas.draw()
    middle = 0.5 * math.log(scale.hi / scale.lo) / math.log(scale.top / scale.lo)
    for ax in axes:
        if not ax.get_ylabel():
            continue
        ticks = [tick for tick in ax.yaxis.get_major_ticks() if tick.label1.get_text()]
        measured = [t.label1.get_window_extent().x0 for t in ticks if t.get_loc() <= scale.hi]
        bands = [t.label1.get_window_extent().x0 for t in ticks if t.get_loc() > scale.hi]
        left = (min(measured or bands) + min(bands or measured)) / 2
        distance = (ax.get_window_extent().x0 - left) * 72 / fig.dpi
        ax.yaxis.label.set_rotation_mode("anchor")
        ax.yaxis.label.set_verticalalignment("center")
        ax.yaxis.set_label_coords(
            0.0, middle, transform=offset_copy(ax.transAxes, fig=fig, x=-distance, units="points")
        )


def marker_face(style: Style) -> dict[str, Any]:
    """The face of `style`'s marker: its colour on the filled part, white elsewhere."""
    if style.fill == "none":
        return {"fillstyle": "full", "mfc": "white"}
    return {"fillstyle": style.fill, "mfc": style.colour, "mfcalt": "white"}


def dot(ax: Axes, style: Style, x: float, y: float) -> None:
    ax.plot(
        [x],
        [y],
        ls="none",
        marker=style.marker,
        ms=3.1 * MARKER_SCALE.get(style.marker, 1),
        **marker_face(style),
        mec=style.colour,
        mew=0.7,
        zorder=3,
        clip_on=False,
    )


def quartile_bar(ax: Axes, style: Style, x: float, timing: Timing) -> None:
    if timing.q1 is None or timing.q3 is None:
        return
    ax.plot(
        [x, x],
        [timing.q1, timing.q3],
        color=style.colour,
        lw=0.7,
        solid_capstyle="butt",
        zorder=2.5,
        clip_on=False,
    )


def legend_rows(styles: dict[str, Style], engines: list[str]) -> list[list[str]]:
    """The legend's rows of `engines`, in order of legend_row; empty rows are dropped."""
    rows: dict[int, list[str]] = {}
    for e in engines:
        rows.setdefault(styles[e].legend_row, []).append(e)
    return [rows[r] for r in sorted(rows)]


def legend_categories(engines: Engines, present: list[str]) -> list[tuple[str, list[str]]]:
    """The right-hand legend's categories, in order, each with its engines of `present`; empty ones are dropped."""
    return [
        (c, es)
        for c in engines.categories
        if (es := [e for e in present if engines.styles[e].category == c])
    ]


def right_legend(
    fig: Figure,
    styles: dict[str, Style],
    categories: list[tuple[str, list[str]]],
    first_title: float,
    compiled: set[str],
) -> tuple[float, float, float]:
    """Draws the legend at the figure's right edge, the middle of its first title `first_title`
    below the figure's top, one category under the other; returns its width, and how far below
    the figure's top it starts and ends, in inches."""
    legends = [
        fig.legend(
            handles=engine_handles(styles, es, compiled),
            loc="upper left",
            title=c,
            title_fontproperties={"family": "Linux Libertine O SC", "size": 7.5},
            alignment="left",
            borderaxespad=0.0,
            borderpad=0.0,
            handlelength=0.5,
            handletextpad=1,
        )
        for c, es in categories
    ]
    boxes = [lg.get_window_extent() for lg in legends]
    width = max(b.width for b in boxes) / fig.dpi
    start = y = first_title - legends[0].get_title().get_window_extent().height / 2 / fig.dpi
    for lg, b in zip(legends, boxes):
        lg.get_title().set_color(INK)
        lg.set_bbox_to_anchor(
            (1.0, 1.0),
            transform=offset_copy(
                fig.transFigure, fig=fig, x=-RIGHT_MARGIN - width, y=-y, units="inches"
            ),
        )
        y += b.height / fig.dpi + LEGEND_CATEGORY_GAP
    return width, start, y - LEGEND_CATEGORY_GAP


def execution_style(style: Style) -> Style:
    """How the execution times of a compiled engine are drawn: its marker, hollow."""
    return replace(style, name=f"{style.name} (execution)", fill="none")


def engine_handles(styles: dict[str, Style], engines: list[str], compiled: set[str]) -> list[Line2D]:
    """The legend entries of `engines`; one in `compiled` is labelled as its total, followed by its execution
    times'."""
    return [
        engine_handle(s)
        for e in engines
        for s in ([replace(styles[e], name=f"{styles[e].name} (compilation & execution)"), execution_style(styles[e])]
                  if e in compiled else [styles[e]])
    ]


def engine_handle(style: Style) -> Line2D:
    return Line2D(
        [],
        [],
        ls="none",
        marker=style.marker,
        ms=3.6 * MARKER_SCALE.get(style.marker, 1),
        **marker_face(style),
        mec=style.colour,
        mew=0.7,
        label=style.name,
    )


def by_cluster(dbs: list[Database]) -> dict[str, list[Database]]:
    groups = {
        c: sorted(
            (d for d in dbs if d.cluster == c),
            key=lambda d: (d.order is None, d.order or 0, d.name),
        )
        for c in CLUSTERS
    }
    return {c: g for c, g in groups.items() if g}


def place(
    fig: Figure,
    gs: GridSpec,
    left: float,
    right: float,
    top: float,
    bottom: float,
    plot_height: float,
    num_rows: int,
    row_gap: float,
) -> None:
    height = top + num_rows * plot_height + (num_rows - 1) * row_gap + bottom
    width = fig.get_figwidth()
    fig.set_figheight(height)
    gs.update(
        left=left / width,
        right=1 - right / width,
        top=1 - top / height,
        bottom=bottom / height,
    )


def fit(
    fig: Figure,
    gs: GridSpec,
    axes: list[Axes],
    left: float,
    right: float,
    top: float,
    bottom: float,
    plot_height: float,
    num_rows: int,
    row_gap: float,
    pad: float = 0.03,
    min_height: float = 0.0,
) -> None:
    """Places the axes, growing the left and bottom margins to fit their labels, and the
    bottom one further to make the figure at least `min_height` tall."""
    place(fig, gs, left, right, top, bottom, plot_height, num_rows, row_gap)
    fig.canvas.draw()
    boxes = [ax.get_tightbbox() for ax in axes]
    x0 = min(b.x0 for b in boxes if b is not None) / fig.dpi
    y0 = min(b.y0 for b in boxes if b is not None) / fig.dpi
    place(
        fig,
        gs,
        left - x0 + pad,
        right,
        top,
        max(
            bottom - y0 + pad,
            min_height - top - num_rows * plot_height - (num_rows - 1) * row_gap,
        ),
        plot_height,
        num_rows,
        row_gap,
    )


def draw_background(fig: Figure, image: np.ndarray) -> None:
    """Draws `image` behind the axes, as wide as the figure and centred vertically."""
    height = fig.get_figwidth() * image.shape[0] / image.shape[1] / fig.get_figheight()
    ax = fig.add_axes((0, (1 - height) / 2, 1, height), zorder=-1)
    ax.imshow(image, aspect="auto", interpolation="none")
    ax.set_axis_off()
    for a in fig.axes:
        a.patch.set_visible(False)


def parameters(cls: str, query: str) -> str:
    return query.removeprefix(cls)


def partition_databases(
    dbs: list[Database], widths: dict[str, int]
) -> list[list[Database]]:
    groups = by_cluster(dbs)
    ordered_dbs = [d for group in groups.values() for d in group]
    total_cols = sum(widths[d.name] for d in ordered_dbs)
    if total_cols <= MAX_COLUMNS:
        return [ordered_dbs]

    n = len(ordered_dbs)
    best = None

    def search(idx: int, current_rows: list[list[Database]]) -> None:
        nonlocal best
        if idx == n:
            num_rows = len(current_rows)
            clusters_seen: dict[str, int] = {}
            splits = 0
            for r_i, row in enumerate(current_rows):
                for d in row:
                    if d.cluster in clusters_seen and clusters_seen[d.cluster] != r_i:
                        splits += 1
                    clusters_seen[d.cluster] = r_i
            imbalance = sum(
                (sum(widths[d.name] for d in r) - MAX_COLUMNS) ** 2
                for r in current_rows
            )
            score = (num_rows, splits, imbalance)
            if best is None or score < best[0]:
                best = (score, current_rows)
            return

        d = ordered_dbs[idx]
        cols = widths[d.name]

        if current_rows:
            curr = current_rows[-1]
            curr_cols = sum(widths[x.name] for x in curr)
            if curr_cols + cols <= MAX_COLUMNS:
                search(idx + 1, current_rows[:-1] + [curr + [d]])

        if (
            not current_rows
            or sum(widths[x.name] for x in current_rows[-1]) >= MIN_COLUMNS
        ):
            if cols <= MAX_COLUMNS:
                search(idx + 1, current_rows + [[d]])

    search(0, [])
    if best is None:

        def search_fallback(idx: int, current_rows: list[list[Database]]) -> None:
            nonlocal best
            if idx == n:
                score = (len(current_rows), 0, 0)
                if best is None or score < best[0]:
                    best = (score, current_rows)
                return
            d = ordered_dbs[idx]
            cols = widths[d.name]
            if current_rows:
                curr = current_rows[-1]
                if sum(widths[x.name] for x in curr) + cols <= MAX_COLUMNS:
                    search_fallback(idx + 1, current_rows[:-1] + [curr + [d]])
            if cols <= MAX_COLUMNS:
                search_fallback(idx + 1, current_rows + [[d]])

        search_fallback(0, [])

    return best[1] if best else [ordered_dbs]


def merge_overlapping_positions(
    ys: list[float], scale: TimeScale, overlap_pt: float = 4.0
) -> list[tuple[float, int]]:
    if not ys:
        return []
    if len(ys) == 1:
        return [(ys[0], 1)]

    decades_per_pt = scale.decades_per_inch / 72

    pts = [math.log10(y / scale.lo) / decades_per_pt for y in ys]
    sorted_pts = sorted(pts)

    clusters: list[list[float]] = []
    for pt in sorted_pts:
        if not clusters:
            clusters.append([pt])
        elif pt - clusters[-1][0] < overlap_pt:
            clusters[-1].append(pt)
        else:
            clusters.append([pt])

    results = []
    for c in clusters:
        mean_pt = statistics.mean(c)
        y = scale.lo * (10 ** (mean_pt * decades_per_pt))
        results.append((y, len(c)))
    return results


def markers(ax: Axes, style: Style, x: float, ys: list[float], scale: TimeScale) -> None:
    """`style`'s markers at `ys`, those within a marker's size merged with their count, joined by a bar."""
    merged = merge_overlapping_positions(ys, scale)
    merged_ys = [y for y, _ in merged]
    if min(merged_ys) < max(merged_ys):
        ax.plot(
            [x, x],
            [min(merged_ys), max(merged_ys)],
            color=style.colour,
            lw=0.8,
            solid_capstyle="round",
            zorder=2.0,
            clip_on=False,
        )
    for y, count in merged:
        dot(ax, style, x, y)
        if count > 1:
            ax.annotate(
                str(count),
                xy=(x, y),
                xytext=(1.2, 0.8),
                textcoords="offset points",
                color=style.colour,
                fontfamily=["Linux Biolinum O", "sans-serif"],
                fontsize=4.8,
                ha="left",
                va="bottom",
                zorder=4,
                path_effects=[
                    patheffects.withStroke(
                        linewidth=0.8, foreground="white"
                    )
                ],
            )


def partial_columns(
    cls: str,
    group: str,
    times: dict[tuple[str, str, str], Result],
    instances: dict[tuple[str, str, str], set[str]],
) -> list[list[str]]:
    """The figure's columns merging fewer parameter instances than their graph has: figure, graph, engine, count."""
    counts: dict[tuple[str, str], int] = {}
    for db, _, engine in times:
        counts[(db, engine)] = counts.get((db, engine), 0) + 1
    return [
        [figure_name(cls, group), db, engine, f"{n} of {len(instances[(db, cls, group)])}"]
        for (db, engine), n in sorted(counts.items())
        if n < len(instances[(db, cls, group)])
    ]


def figure(
    title: str,
    times: dict[tuple[str, str, str], Result],
    dbs: list[Database],
    timeout_s: float,
    export_limit: str,
    engines: Engines,
    background: np.ndarray | None,
    all_columns: bool = False,
    legend_right: bool = False,
) -> Figure:
    # the timeout band, which gives the timeout, and the bands of the failures that occur in this figure
    failures = [f for f in FAILURES if f == "TIMEOUT" or f in times.values()]
    scale = time_scale(list(times.values()), timeout_s, all_columns, failures)
    styles = engines.styles
    present = [e for e in styles if e in {k[2] for k in times}]
    compiled = {k[2] for k, r in times.items() if isinstance(r, Timing) and r.execution is not None}
    offset = {
        e: (i - (len(present) - 1) / 2) * engines.offset_step
        for i, e in enumerate(present)
    }
    all_queries = {
        d.name: sorted({q for db, q, _ in times if db == d.name}) for d in dbs
    }
    queries = {
        name: [[q] for q in qs] if all_columns else [qs]
        for name, qs in all_queries.items()
    }

    rows_dbs = partition_databases(dbs, {name: len(qs) for name, qs in queries.items()})
    num_rows = len(rows_dbs)
    row_gap = ROW_GAP

    fig = plt.figure(figsize=(TEXT_WIDTH, 2.5))
    legend = [] if legend_right else legend_rows(styles, present)
    top_m = 0.66 + TITLE_HEIGHT + (
        -LEGEND_ROW_HEIGHT if legend_right else (len(legend) - 1) * LEGEND_ROW_HEIGHT
    )
    right_m, legend_top, legend_bottom = RIGHT_MARGIN, 0.0, 0.0
    if legend_right:
        highest_band = scale.position(list(scale.bands)[-1])
        band_depth = PLOT_HEIGHT * math.log(scale.top / highest_band) / math.log(scale.top / scale.lo)
        legend_w, legend_top, legend_bottom = right_legend(
            fig, styles, legend_categories(engines, present), top_m + band_depth, compiled
        )
        right_m += legend_w + LEGEND_GAP
    bot_m = 0.3
    total_h = top_m + num_rows * PLOT_HEIGHT + (num_rows - 1) * row_gap + bot_m
    fig.set_figheight(total_h)

    gs = fig.add_gridspec(
        nrows=num_rows,
        ncols=1,
        height_ratios=[PLOT_HEIGHT] * num_rows,
        hspace=row_gap / PLOT_HEIGHT if num_rows > 1 else 0.0,
    )

    row_spans = []
    for r_dbs in rows_dbs:
        r_groups = by_cluster(r_dbs)
        cur_span = 0.0
        for cluster, group in r_groups.items():
            for d in group:
                cur_span += len(queries[d.name])
        row_spans.append(cur_span)
    max_row_span = max(row_spans)

    all_axes: list[Axes] = []
    for row_idx, r_dbs in enumerate(rows_dbs):
        groups = by_cluster(r_dbs)
        columns: dict[str, list[tuple[float, Database, list[str]]]] = {}
        centres: dict[str, list[tuple[float, Database]]] = {}
        graph_lines: dict[str, list[float]] = {}
        param_lines: dict[str, list[float]] = {}
        for cluster, group in groups.items():
            x, columns[cluster], centres[cluster] = 0.0, [], []
            graph_lines[cluster], param_lines[cluster] = [], []
            for d_idx, d in enumerate(group):
                xs = [x + i for i in range(len(queries[d.name]))]
                columns[cluster] += [(xi, d, q) for xi, q in zip(xs, queries[d.name])]
                centres[cluster].append(((xs[0] + xs[-1]) / 2, d))
                for j in range(len(xs) - 1):
                    param_lines[cluster].append((xs[j] + xs[j + 1]) / 2)
                x = xs[-1] + 1
                if d_idx < len(group) - 1:
                    graph_lines[cluster].append((xs[-1] + x) / 2)
        spans = {c: cols[-1][0] + 1 for c, cols in columns.items()}

        if row_spans[row_idx] < max_row_span:
            ratio = row_spans[row_idx] / max_row_span
            r_gs = gs[row_idx].subgridspec(1, 2, width_ratios=[ratio, 1 - ratio], wspace=0.0)
            sub_gs = r_gs[0, 0].subgridspec(
                1,
                len(groups),
                width_ratios=[spans[c] for c in groups],
                wspace=0.05,
            )
        else:
            sub_gs = gs[row_idx].subgridspec(
                1,
                len(groups),
                width_ratios=[spans[c] for c in groups],
                wspace=0.05,
            )

        for i, (cluster, group) in enumerate(groups.items()):
            share = all_axes[0] if all_axes else None
            ax = fig.add_subplot(sub_gs[0, i], sharey=share)
            all_axes.append(ax)

            draw_time_axis(
                ax,
                scale,
                "query time" if i == 0 else "",
                None if background is None else 0.7,
                export_limit,
            )
            if i > 0:
                ax.tick_params(axis="y", labelleft=False, length=0)

            for vl in param_lines[cluster]:
                ax.axvline(vl, color=GRID, lw=0.5, zorder=0.5, path_effects=[])
            extend = GRAPH_LINE_EXTEND / PLOT_HEIGHT if all_columns else 0.0
            for vl in graph_lines[cluster]:
                ax.axvline(
                    vl,
                    ymin=-extend,
                    ymax=1.0 + extend,
                    color=GRID,
                    lw=0.5,
                    zorder=0.5,
                    clip_on=not all_columns,
                    path_effects=[],
                )

            below = ax.get_xaxis_transform()
            for x, d, qs in columns[cluster]:
                for engine in present:
                    res_list = [
                        times[(d.name, q, engine)]
                        for q in qs
                        if (d.name, q, engine) in times
                    ]
                    if not res_list:
                        continue
                    ex = x + offset[engine]
                    style = styles[engine]
                    if all_columns:
                        for r in res_list:
                            if isinstance(r, Timing):
                                quartile_bar(ax, style, ex, r)
                    # first, so that a total close to its execution time is drawn over it
                    execution_times = [
                        r.execution for r in res_list if isinstance(r, Timing) and r.execution is not None
                    ]
                    if execution_times:
                        markers(ax, execution_style(style), ex, execution_times, scale)
                    markers(ax, style, ex, [scale.position(r) for r in res_list], scale)
            ax.set_xticks([])
            ax.set_xlim(-0.5, spans[cluster] - 0.5)
            for x, d in centres[cluster]:
                ax.annotate(
                    f"{d.label} ({'?' if d.sizes.csv_bytes is None else fmt_bytes(d.sizes.csv_bytes)})",
                    (x, 1),
                    xycoords=below,
                    xytext=(0, 3),
                    textcoords="offset points",
                    ha="center",
                    va="bottom",
                    fontsize=7,
                    color=INK2,
                )
            ax.set_title(CLUSTER_NAMES[cluster], loc="left", color=INK, pad=24)
            ax.annotate(
                describe(cluster, group),
                (0, 1),
                xycoords="axes fraction",
                xytext=(0, 15),
                textcoords="offset points",
                fontsize=6.5,
                color=MUTED,
                va="bottom",
            )

    align_time_labels(fig, all_axes, scale)
    fit(
        fig,
        gs,
        all_axes,
        left=0.6,
        right=right_m,
        top=top_m,
        bottom=bot_m,
        plot_height=PLOT_HEIGHT,
        num_rows=num_rows,
        row_gap=row_gap,
        min_height=legend_bottom + RIGHT_MARGIN if legend_right else 0.0,
    )
    if legend_right:
        x = 1 - (RIGHT_MARGIN + legend_w + LEGEND_GAP / 2) / fig.get_figwidth()
        fig.add_artist(
            Line2D(
                [x, x],
                [
                    min(
                        [ax.get_position().y0 for ax in all_axes]
                        + [1 - legend_bottom / fig.get_figheight()]
                    ),
                    1 - legend_top / fig.get_figheight(),
                ],
                transform=fig.transFigure,
                color=AXIS,
                lw=0.6,
            )
        )
    x0 = all_axes[0].get_position().x0
    fig.text(
        x0,
        1.0,
        title,
        ha="left",
        va="top",
        fontsize=10.5,
        fontfamily="Linux Libertine O SC",
        color=INK,
    )
    for i, row in enumerate(legend):
        fig.legend(
            handles=engine_handles(styles, row, compiled),
            loc="upper left",
            ncol=len(row) + len(compiled & set(row)),
            bbox_to_anchor=(x0, 1.0),
            bbox_transform=offset_copy(
                fig.transFigure, fig=fig, y=-TITLE_HEIGHT - i * LEGEND_ROW_HEIGHT, units="inches"
            ),
            borderaxespad=0.0,
            borderpad=0.0,
            columnspacing=1.6,
            handlelength=0.5,
            handletextpad=1,
        )
    if background is not None:
        draw_background(fig, background)
    return fig


ANSI_ESCAPE = re.compile(r"\x1b\[[0-9;]*m")


class Tee:
    """A text stream that also writes everything, without colours, into `log`."""

    def __init__(self, stream: TextIO, log: IO[str]) -> None:
        self.stream, self.log = stream, log

    def record(self, text: str) -> None:
        self.log.write(ANSI_ESCAPE.sub("", text))
        self.log.flush()

    def write(self, text: str) -> int:
        self.record(text)
        return self.stream.write(text)

    def flush(self) -> None:
        self.stream.flush()
        self.log.flush()

    def __getattr__(self, name: str) -> Any:
        return getattr(self.stream, name)


def open_dir(path: Path) -> None:
    """Opens `path` in the file manager, if there is one to open it."""
    if sys.platform == "darwin":
        command = ["open", str(path)]
    elif shutil.which("xdg-open") and (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        command = ["xdg-open", str(path)]
    else:
        return
    subprocess.run(command, check=False, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL)


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="plot_times.sh",
        description="Plots the query times of benchmark runs: one PDF and one PNG per query class and "
        ".params group, <class>[.<group>].pdf and .png, as wide as the paper's text.",
    )
    parser.add_argument("runs", nargs="+", type=Path, metavar="RUN_DIR")
    parser.add_argument(
        "-o",
        "--out",
        type=Path,
        metavar="OUT_DIR",
        help=f"where to write the PDFs, PNGs and plot.log (default: {RESULTS_DIR}/<UTC time>-plot)",
    )
    parser.add_argument(
        "--engines",
        type=Path,
        default=ENGINES_FILE,
        metavar="FILE",
        help="which engines to plot, and how (default: %(default)s)",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="draw each query parameter in its own column (default: compact single column per graph with merged points)",
    )
    parser.add_argument(
        "--dachshund",
        action="store_true",
        help=f"draw {DACHSHUND.name} behind the plots, and a white halo around everything on it",
    )
    parser.add_argument(
        "--legend",
        choices=["top", "right"],
        default="top",
        help="the engine legend: in rows above the plots, or on their right, one engine per line "
        "under its category's title (default: %(default)s)",
    )
    parser.add_argument("--open", action="store_true", help="open the output directory at the end")
    args = parser.parse_args()
    if args.out is None and not RESULTS_DIR.is_dir():
        parser.error(f"no results worktree at {RESULTS_DIR}: give -o OUT_DIR")
    # kept in memory until the inputs are checked, so that a failed check leaves no directory
    early = io.StringIO()
    command = shlex.join([os.environ.get(ARGV0_ENV, sys.argv[0]), *sys.argv[1:]])
    early.write(f"cd {shlex.quote(os.getcwd())} && {command}\n\n")
    tees = Tee(sys.stdout, early), Tee(sys.stderr, early)
    sys.stdout, sys.stderr = cast(TextIO, tees[0]), cast(TextIO, tees[1])
    plot_dirs = [run for run in args.runs if run.name.endswith("-plot") and not (run / "time.csv").exists()]
    if plot_dirs:
        note("Plot directories skipped", listing([str(run) for run in plot_dirs]))
    engines = read_engines(args.engines)
    runs = [run for run in args.runs if run not in plot_dirs]
    data = load(runs, engines)
    background = plt.imread(DACHSHUND) if args.dachshund else None
    setup_style(halo=args.dachshund)
    if args.out is not None:
        out = args.out
        out.mkdir(parents=True, exist_ok=True)
    else:
        stamp = time.strftime("%Y-%m-%d-%H-%M-%S-UTC", time.gmtime())
        out, n = RESULTS_DIR / f"{stamp}-plot", 1
        # a plot started in the same second gets its own directory
        while True:
            try:
                out.mkdir()
                break
            except FileExistsError:
                n += 1
                out = RESULTS_DIR / f"{stamp}-{n}-plot"
    log = (out / "plot.log").open("w")
    log.write(early.getvalue())
    for tee in tees:
        tee.log = log
    figures = []
    for cls, group in sorted({(key[2], data.groups[key]) for key in data.results}):
        keys = [k for k in data.results if k[2] == cls and data.groups[k] == group]
        times = {(db, q, e): data.results[(db, e, c, q)] for db, e, c, q in keys}
        figures.append((cls, group, keys, times))
    partial = [] if args.all else [
        row for cls, group, _, times in figures for row in partial_columns(cls, group, times, data.instances)]
    if partial:
        note(
            "Partial columns",
            f"{len(partial)} column(s) merge fewer parameter instances than their graph has:\n"
            + table(["figure", "graph", "engine", "instances"], partial)
        )
    for cls, group, keys, times in figures:
        dbs = [data.databases[name] for name in sorted({db for db, _, _ in times})]
        title = class_title(cls) + (f", {group.replace('_', ' ')}" if group else "")
        fig = figure(
            title,
            times,
            dbs,
            data.timeouts[keys[0]],
            export_limit_label({data.export_timeouts[k] for k in keys}),
            engines,
            background,
            all_columns=args.all,
            legend_right=args.legend == "right",
        )
        name = figure_name(cls, group)
        pdf, png = out / f"{name}.pdf", out / f"{name}.png"
        fig.savefig(pdf, metadata={"CreationDate": None})
        fig.savefig(png, dpi=300)
        plt.close(fig)
    database_sizes.write_tables(runs, out)
    print(f"\nPlots, database sizes and plot.log in {out}")
    if args.open:
        open_dir(out)


if __name__ == "__main__":
    main()
