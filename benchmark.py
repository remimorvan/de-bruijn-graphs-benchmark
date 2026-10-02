#!/usr/bin/env python3
"""
Runs every .sql/.cypher/.py query in queries/ against each graph in dbs/, on
all seven engines (sqlite3, duckdb, kuzu, lbug, neo4j, networkdisk_signed,
networkdisk_signed_ram),
and records timings, per-experiment row counts and output hashes, the queries
as they were run, and cross-engine mismatches. Each run writes to its own
../results/<YYYY-MM-DD-HH-MM-SS-UTC> directory, named after the time the run
started. dbs/ and queries/ sit next to benchmark.py in the code worktree and
results/ is the worktree beside it, so where a run is launched from doesn't
change what it reads or writes; --results-dir sends one run's output elsewhere
instead.

Usage: benchmark.py timeout_min [--repeat N] [--no-evict] [--faster] [--select] [--no-commit]
                     [--max-ram-mb N] [--max-disk-mb N] [--results-dir DIR]

Full reference (flag semantics, run directory layout, .params file format) is
in docs/benchmark.md and .agents/benchmark.md.
"""

import ast
import csv
import hashlib
import io
import itertools
import os
import re
import shlex
import shutil
import signal
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import closing, contextmanager, nullcontext
from dataclasses import dataclass
from pathlib import Path
from types import FrameType
from typing import TYPE_CHECKING, Iterator, NamedTuple, NoReturn, TextIO

from utils.environment import (Changes, append_completion, append_eviction_failure, append_interrupted,
                               write_environment_log)
from utils.neo4j_server import CLIENT, CLIENT_PYTHON, Neo4jError, Neo4jServer
from utils.signed_graph import signed_graph_filename

if TYPE_CHECKING:
    import curses

HERE = Path(__file__).resolve().parent            # code worktree root (this file's own dir)
PYTHON = HERE / "venv" / "bin" / "python"          # venv with vizitig + networkx
# The three directories a run reads and writes, fixed rather than relative to
# the caller, so where it was launched from doesn't change what ran. results/
# is the worktree beside this one, not a directory inside it.
DBDIR = HERE / "dbs"
RESULTS_DIR = HERE.parent / "results"
QUERIESDIR = HERE / "queries"
# .py queries, queried live via the networkdisk library rather than loaded
# fully into RAM first. Named after networkdisk (not vizitig) because that's
# the library actually answering the queries; most reachability/bubbles
# queries run on the signed graph (see signed_graph.py,
# graph_backend.get_signed_graph) rather than the original DBG -- that's the
# graph this disk/RAM distinction actually applies to. tips/bicolouration
# don't need it and just use graph_backend.get_graph() (the plain DBG)
# instead, under the same disk/RAM toggle.
PY_ENGINE = "networkdisk_signed"
PY_ENGINE_RAM = "networkdisk_signed_ram"          # same .py queries, on G.copy_to_networkx() (in RAM)
# engine label -> value of the GRAPH_BACKEND env var graph_backend.py reads
PY_ENGINES = {PY_ENGINE: "disk", PY_ENGINE_RAM: "ram"}
NEO4J_ENGINE = "neo4j"
ENGINE_RANK = {"sqlite3": 1, "duckdb": 2, "kuzu": 3, "lbug": 4, NEO4J_ENGINE: 5, PY_ENGINE: 6, PY_ENGINE_RAM: 7}
ALL_ENGINES = ("sqlite3", "duckdb", "kuzu", "lbug", NEO4J_ENGINE, PY_ENGINE, PY_ENGINE_RAM)
SQL_ENGINES = ("sqlite3", "duckdb")
CYPHER_ENGINES = ("kuzu", "lbug", NEO4J_ENGINE)
# the extension of each engine's database in dbs/
ENGINE_SUFFIX = {"sqlite3": ".sqlite", "duckdb": ".duckdb", "kuzu": ".kuzu", "lbug": ".lbug",
                 NEO4J_ENGINE: ".neo4j"}
# query-file suffix (before .sql/.cypher) restricting it to the engines it names
QUERY_SUFFIX = {**ENGINE_SUFFIX, "lbug": ".kuzu"}
# The Neo4j server of each graph's neo4j block: its heap, page cache, and cap
# on the memory Neo4j tracks for all running transactions (mostly heap).
NEO4J_HEAP = "4g"
NEO4J_PAGECACHE = "4g"
NEO4J_TRANSACTIONS_MAX = "3584m"
# seconds past the timeout after which the server ends a transaction itself
NEO4J_TIMEOUT_MARGIN_S = 60
ENGINE_CMD = {
    "sqlite3": ["sqlite3", "-readonly"],
    "duckdb": ["duckdb", "-readonly"],
    "kuzu": ["kuzu", "-r", "-m", "csv", "-s", "-b"],
    "lbug": ["lbug", "-r", "-m", "csv", "-s", "-b"],
}

# Engines allowed to run this session -- all seven unless --select narrows it
# down interactively in main().
SELECTED_ENGINES: set[str] = set(ALL_ENGINES)

# Configuration resolved once in main() from the CLI and read thereafter by
# the discovery/execution functions below.
QUERY_DIR: Path
SCRATCH_DIR: Path
TIMEOUT_S: float
MAX_RAM_BYTES: int | None = None
MAX_DISK_BYTES: int | None = None
REPEAT = 1  # runs of each query, --repeat
ERRLOG: TextIO  # file handle, open for the duration of main()

# How often execute()'s poll loop re-checks RSS/disk usage while a subprocess
# is still running. proc.wait(timeout=...) itself returns as soon as the
# process exits (its internal delay starts small and only grows up to this),
# so this doesn't add latency to the common case of a query finishing well
# under TIMEOUT_S -- it only bounds how stale a TIMEOUT/OOM/DISKFULL
# detection can be.
RESOURCE_POLL_S = 0.05
# RSS/disk usage are only sampled every Nth tick, to avoid spawning `ps` (see
# _rss_bytes) tens of times a second when a query runs for a while.
USAGE_CHECK_EVERY = 4
# fewest runs of a query whose quartiles the console shows
QUARTILES_FROM = 5
GIVE_UP_KINDS = {"timeout", "oom", "diskfull"}  # kinds --faster treats as "too expensive"
# time.csv values of an experiment that produced no output, most serious first
NO_OUTPUT_VALUES = ("ERROR", "TIMEOUT", "OOM", "DISKFULL", "SKIPPED")
# kind of a failure that the engine itself reports, by its error message
ENGINE_FAILURES = (
    ("diskfull", re.compile(r"No space left on device|database or disk is full")),
    ("oom", re.compile(r"Buffer manager exception: Unable to allocate memory|out of memory|\bMemoryError\b"
                       r"|MemoryPoolOutOfMemoryError|OutOfMemoryError", re.IGNORECASE)),
    ("timeout", re.compile(r"Neo\.ClientError\.Transaction\.TransactionTimedOut")),
)

# Where each experiment's raw output is captured, inside the run directory
# and deleted once the run ends.
SCRATCH_DIRNAME = ".scratch"

# Per-class metadata, populated once in main() before any graph runs (see
# "fail fast" in main()) and read thereafter -- same "resolve once" pattern.
PLACEHOLDERS: dict[str, list[str]] = {}
OUTPUT_TYPES: dict[str, list[str]] = {}
FASTER_MONOTONIC: dict[str, bool] = {}
# DIGEST_EXCLUDE: dict[str, set[int]] = {}  # <digest-exclude>, disabled


def _extract_valued_flag(argv: list[str], flag: str) -> tuple[list[str], str | None]:
    """Removes `flag value` from argv (wherever it appears) and returns
    (remaining_argv, value), or (argv, None) if `flag` isn't present."""
    if flag not in argv:
        return argv, None
    i = argv.index(flag)
    if i + 1 >= len(argv):
        print(f"benchmark.py: {flag} requires a value", file=sys.stderr)
        sys.exit(2)
    return argv[:i] + argv[i + 2:], argv[i + 1]


def _parse_positive_int(value: str, flag: str) -> int:
    try:
        n = int(value)
    except ValueError:
        print(f"benchmark.py: {flag} must be an integer, got '{value}'", file=sys.stderr)
        sys.exit(2)
    if n <= 0:
        print(f"benchmark.py: {flag} must be positive, got '{value}'", file=sys.stderr)
        sys.exit(2)
    return n


def _parse_positive_int_mb(value: str | None, flag: str) -> int | None:
    """Parses `value` (megabytes) into bytes, or None if `value` is None."""
    if value is None:
        return None
    return _parse_positive_int(value, f"{flag} (MB)") * 1024 * 1024


def parse_cli(argv: list[str]) -> tuple[float, Path, Path, Path, bool, bool, bool, bool,
                                        int | None, int | None, int, bool]:
    faster = "--faster" in argv
    select = "--select" in argv
    no_commit = "--no-commit" in argv
    evict = "--no-evict" not in argv
    argv = [a for a in argv if a not in ("--faster", "--select", "--no-commit", "--no-evict")]
    argv, max_ram_mb = _extract_valued_flag(argv, "--max-ram-mb")
    argv, max_disk_mb = _extract_valued_flag(argv, "--max-disk-mb")
    argv, results_dir_arg = _extract_valued_flag(argv, "--results-dir")
    argv, repeat_arg = _extract_valued_flag(argv, "--repeat")
    usage = (f"Usage: {argv[0]} timeout_min [--repeat N] [--no-evict] [--faster] [--select] [--no-commit] "
             "[--max-ram-mb N] [--max-disk-mb N] [--results-dir DIR]")
    if len(argv) > 2:
        print(f"benchmark.py: unexpected argument '{argv[2]}' -- the db and queries "
              f"directories are fixed at {HERE}; use --results-dir to send the "
              "results elsewhere", file=sys.stderr)
        print(usage, file=sys.stderr)
        sys.exit(2)
    if len(argv) < 2:
        print(usage, file=sys.stderr)
        sys.exit(2)
    try:
        timeout_min = float(argv[1])
    except ValueError:
        print(f"benchmark.py: timeout_min must be a number, got '{argv[1]}'", file=sys.stderr)
        sys.exit(2)
    # A run sent elsewhere never reaches the results branch, so it is never
    # committed and the worktree machinery is never pointed at that directory.
    scratch_results = results_dir_arg is not None
    results_dir = Path(results_dir_arg).resolve() if results_dir_arg is not None else RESULTS_DIR
    no_commit = no_commit or scratch_results
    # Named for when the run was launched; created only once everything has
    # been validated, so an aborted run leaves no empty directory behind.
    run_dir = results_dir / time.strftime("%Y-%m-%d-%H-%M-%S-UTC", time.gmtime())
    query_dir = run_dir / "query"
    scratch_dir = run_dir / SCRATCH_DIRNAME
    max_ram_bytes = _parse_positive_int_mb(max_ram_mb, "--max-ram-mb")
    max_disk_bytes = _parse_positive_int_mb(max_disk_mb, "--max-disk-mb")
    repeat = _parse_positive_int(repeat_arg, "--repeat") if repeat_arg is not None else 1
    return (timeout_min * 60, run_dir, query_dir, scratch_dir, faster,
            select, no_commit, scratch_results, max_ram_bytes, max_disk_bytes, repeat, evict)


# --- interactive selection (--select) ---------------------------------------

def _curses_checkbox_menu(stdscr: "curses.window", title: str, items: list[str]) -> list[str]:
    """Checkbox grid menu: arrows/hjkl move, space toggles, 'a' toggles all,
    enter confirms. Starts fully selected, so enter alone means "everything"."""
    import curses

    curses.curs_set(0)
    # Without this, curses paints the whole screen with an explicit black
    # background instead of the terminal's actual one.
    curses.use_default_colors()
    curses.init_pair(1, curses.COLOR_CYAN, -1)                  # checkmarks
    curses.init_pair(2, curses.COLOR_BLACK, curses.COLOR_CYAN)  # cursor row
    CHECK, CURSOR = curses.color_pair(1), curses.color_pair(2)

    selected = set(items)
    cursor = 0
    top, left, col_gap, row_gap = 3, 4, 3, 0

    while True:
        stdscr.erase()
        height, width = stdscr.getmaxyx()
        stdscr.addstr(1, left, title, curses.A_BOLD)

        item_w = max(len(it) for it in items) + 4  # "[x] " prefix
        avail_w = max(width - 2 * left, item_w)
        n_cols = max(1, min(len(items), (avail_w + col_gap) // (item_w + col_gap)))
        n_rows = -(-len(items) // n_cols)  # ceil

        for i, item in enumerate(items):
            row, col = divmod(i, n_cols)
            y = top + row * (1 + row_gap)
            x = left + col * (item_w + col_gap)
            if y >= height - 3:  # leave room for the footer
                break
            checked = item in selected
            mark = "[x]" if checked else "[ ]"
            attr = CURSOR | curses.A_BOLD if i == cursor else (CHECK if checked else curses.A_NORMAL)
            stdscr.addstr(y, x, f"{mark} {item}".ljust(item_w), attr)

        footer_y = min(top + n_rows * (1 + row_gap) + 1, height - 2)
        stdscr.addstr(footer_y, left, f"{len(selected)}/{len(items)} selected", curses.A_DIM)
        stdscr.addstr(footer_y + 1, left,
                       "↑↓←→/hjkl move   space toggle   a all/none   enter confirm",
                       curses.A_DIM)
        stdscr.refresh()

        key = stdscr.getch()
        row, col = divmod(cursor, n_cols)
        if key in (curses.KEY_UP, ord("k")):
            row = (row - 1) % n_rows
        elif key in (curses.KEY_DOWN, ord("j")):
            row = (row + 1) % n_rows
        elif key in (curses.KEY_LEFT, ord("h")):
            col = (col - 1) % n_cols
        elif key in (curses.KEY_RIGHT, ord("l")):
            col = (col + 1) % n_cols
        elif key == ord(" "):
            selected.symmetric_difference_update({items[cursor]})
        elif key == ord("a"):
            selected = set() if len(selected) == len(items) else set(items)
        elif key in (curses.KEY_ENTER, 10, 13):
            return [item for item in items if item in selected]
        cursor = min(row * n_cols + col, len(items) - 1)


def _prompt_checkbox_menu(title: str, items: list[str]) -> list[str]:
    """Plain-text fallback for when a full-screen curses menu isn't available
    (e.g. stdin/stdout isn't a real terminal)."""
    print(f"{title}:")
    for i, item in enumerate(items, 1):
        print(f"  {i}. {item}")
    raw = input("Select (comma-separated numbers, or blank/'all' for everything): ").strip()
    if not raw or raw.lower() == "all":
        return list(items)
    picked = {int(tok) for tok in raw.split(",") if tok.strip()}
    return [item for i, item in enumerate(items, 1) if i in picked]


def interactive_select(title: str, items: list[str]) -> list[str]:
    """Lets the user pick a subset of `items` interactively. Uses a curses
    checkbox menu when both stdin and stdout are real terminals, else falls
    back to a plain numbered prompt."""
    if not items:
        return []
    if sys.stdin.isatty() and sys.stdout.isatty():
        import curses

        try:
            return curses.wrapper(_curses_checkbox_menu, title, items)
        except curses.error:
            pass
    return _prompt_checkbox_menu(title, items)


# --- .params parsing -------------------------------------------------------

def read_header_tokens(params_path: Path, marker: str) -> list[str] | None:
    """Tokens after `marker` on the comment line where it's the *first*
    token -- so prose elsewhere mentioning the marker isn't mistaken for the
    declaration. None if no such line exists."""
    for line in params_path.read_text().splitlines():
        if not line.startswith("#"):
            continue
        tokens = line[1:].split()
        if tokens and tokens[0] == marker:
            return tokens[1:]
    return None


def read_placeholders(params_path: Path) -> list[str]:
    """Header comment line containing <dbname> names the placeholders, in
    order. A class with no parameters simply omits this line."""
    return read_header_tokens(params_path, "<dbname>") or []


def read_output_types(params_path: Path) -> list[str]:
    """The <output> line's declared column types (e.g. "node:int dist:int"),
    used to sort numerically where declared int. Mandatory: raises if
    missing/malformed, so a misconfigured class fails fast."""
    tokens = read_header_tokens(params_path, "<output>")
    if tokens is None:
        raise ValueError(f"{params_path}: missing required '# <output> name:type ...' line")
    types = []
    for tok in tokens:
        _, _, t = tok.partition(":")
        if t not in ("int", "str"):
            raise ValueError(f"{params_path}: invalid output type '{tok}' (want name:int or name:str)")
        types.append(t)
    return types


# <digest-exclude>, disabled: output columns left out of the cross-engine comparison.
# def read_output_names(params_path: Path) -> list[str]:
#     """Column names from <output> (part before the colon) -- used only to
#     resolve <digest-exclude> references by name."""
#     tokens = read_header_tokens(params_path, "<output>") or []
#     return [tok.partition(":")[0] for tok in tokens]
#
#
# def read_digest_exclude(params_path: Path) -> set[int]:
#     """Column indices named by <digest-exclude> -- columns that may
#     legitimately differ across engines (e.g. one of several equally valid
#     shortest paths) and so are left out of the cross-engine mismatch digest.
#     Empty if the class doesn't declare it."""
#     names = read_output_names(params_path)
#     excluded = read_header_tokens(params_path, "<digest-exclude>") or []
#     indices = set()
#     for name in excluded:
#         if name not in names:
#             raise ValueError(f"{params_path}: <digest-exclude> names unknown output column '{name}'")
#         indices.add(names.index(name))
#     return indices


def read_faster_monotonic(params_path: Path) -> bool:
    """Whether the class opts in to --faster's skip-ahead grouping via a
    "# <faster-monotonic>" header line, asserting its last placeholder is a
    genuine cost knob (larger => at least as expensive). See .agents/queries.md."""
    return read_header_tokens(params_path, "<faster-monotonic>") is not None


def split_outside_quotes(s: str, delim: str | None = None) -> list[str]:
    """Split s on delim (or whitespace if delim is None), ignoring delimiters
    inside single quotes ('...')."""
    parts = []
    current = []
    in_quote = False
    for ch in s:
        if ch == "'":
            in_quote = not in_quote
            current.append(ch)
        elif not in_quote and (ch.isspace() if delim is None else ch == delim):
            if delim is None:
                if current:
                    parts.append("".join(current))
                    current = []
            else:
                parts.append("".join(current))
                current = []
        else:
            current.append(ch)
    if current or delim is not None:
        parts.append("".join(current))
    return parts


def read_data_rows(params_path: Path) -> list[list[str]]:
    """Whitespace-separated fields of every data row -- the lines that are
    neither blank nor a comment. The one place a row is split into fields, so
    that every reader agrees on which rows exist and what they name."""
    return [split_outside_quotes(line) for line in params_path.read_text().splitlines()
            if line.strip() and not line.lstrip().startswith("#")]


def read_matching_rows(params_path: Path, dbname: str) -> list[list[str]]:
    """Raw parameter fields (unexpanded) for each row whose first field is dbname."""
    return [fields[1:] for fields in read_data_rows(params_path) if fields[0] == dbname]


def seq_expand(start: str, step: str, stop: str) -> list[str]:
    """Inclusive-both-ends range, mirroring `seq FIRST INCREMENT LAST`."""
    start_f, step_f, stop_f = float(start), float(step), float(stop)
    is_int = all(re.fullmatch(r"[+-]?\d+", s) for s in (start, step, stop))
    if step_f == 0:
        return [start]
    eps = 1e-9
    vals, i = [], 0
    while True:
        v = start_f + i * step_f
        if (step_f > 0 and v > stop_f + eps) or (step_f < 0 and v < stop_f - eps):
            break
        vals.append(v)
        i += 1
    if is_int:
        return [str(int(round(v))) for v in vals]
    return [f"{v:g}" for v in vals]


def expand_field(field: str) -> list[str]:
    """A field is a comma-separated union of single values and/or "start:stop:step"
    ranges. Colons or commas inside single quotes ('...') are treated as literal text
    rather than range or union delimiters. Returns the expanded values, deduped
    preserving first-seen order."""
    out = []
    for item in split_outside_quotes(field, ","):
        parts = split_outside_quotes(item, ":")
        if len(parts) > 1:
            start, stop = parts[0], parts[1]
            step = parts[2] if len(parts) > 2 else "1"
            out.extend(seq_expand(start, step, stop))
        else:
            out.append(item)
    if not out:
        out = [field]
    return list(dict.fromkeys(out))


# --- query discovery --------------------------------------------------------

@dataclass
class QuerySpec:
    path: Path
    queryclass: str
    queryname: str
    qtype: str  # 'sql' | 'cypher' | 'py' (| 'generator', disabled)
    params: Path  # one shared file per class: <queryclass>/<queryclass>.params
    engines: tuple[str, ...]  # <q>.<QUERY_SUFFIX>.sql / .cypher: those engines only
    specific: bool  # whether the file names its engine, overriding <q>.sql / <q>.cypher there


def classify(path: Path) -> QuerySpec:
    name = path.name
    # .sql.sh generators, disabled: a script printing the SQL to run on both
    # SQL engines, given the parameter values as arguments.
    # if name.endswith(".sql.sh"):
    #     base, qtype = path.with_name(name[: -len(".sql.sh")]), "generator"
    # elif name.endswith(".py"):
    if name.endswith(".py"):
        base, qtype = path.with_name(name[: -len(".py")]), "py"
    elif name.endswith(".cypher"):
        base, qtype = path.with_name(name[: -len(".cypher")]), "cypher"
    else:
        base, qtype = path.with_name(name[: -len(".sql")]), "sql"
    language_engines = {"sql": SQL_ENGINES, "cypher": CYPHER_ENGINES}.get(qtype, tuple(PY_ENGINES))
    engines, specific = language_engines, False
    for engine in language_engines:
        suffix = QUERY_SUFFIX.get(engine)
        if suffix is not None and base.name.endswith(suffix):
            base, specific = base.with_name(base.name[: -len(suffix)]), True
            engines = tuple(e for e in language_engines if QUERY_SUFFIX.get(e) == suffix)
            break
    queryclass = path.parent.name
    return QuerySpec(
        path=path,
        queryclass=queryclass,
        queryname=base.name,
        qtype=qtype,
        params=path.parent / f"{queryclass}.params",
        engines=engines,
        specific=specific,
    )


def discover_queries() -> list[QuerySpec]:
    files = (
        sorted(QUERIESDIR.glob("*/*.sql"))
        # + sorted(QUERIESDIR.glob("*/*.sql.sh"))  # .sql.sh generators, disabled
        + sorted(QUERIESDIR.glob("*/*.cypher"))
        + sorted(QUERIESDIR.glob("*/*.py"))
    )
    specs = [classify(p) for p in files if not p.parent.name.startswith("_")]
    overridden = {(s.queryclass, s.queryname, s.qtype, e) for s in specs if s.specific for e in s.engines}
    kept = []
    for spec in specs:
        retired = None if spec.specific else next(
            (e for e in spec.engines
             if ENGINE_SUFFIX.get(e) != QUERY_SUFFIX.get(e) and spec.queryname.endswith(ENGINE_SUFFIX[e])), None)
        if retired is not None:
            name = spec.queryname[: -len(ENGINE_SUFFIX[retired])]
            print(yellow(f"! {spec.path.relative_to(HERE)} never runs: "
                         f"{retired}'s file is {name}{QUERY_SUFFIX[retired]}.{spec.qtype}"))
            continue
        if not spec.specific:
            spec.engines = tuple(e for e in spec.engines
                                 if (spec.queryclass, spec.queryname, spec.qtype, e) not in overridden)
        if spec.engines:
            kept.append(spec)
        else:
            print(yellow(f"! {spec.path.relative_to(HERE)} never runs: each of its engines has its own file"))
    return kept


def discover_graphs() -> list[str]:
    return sorted(p.name[: -len(".sqlite")] for p in DBDIR.glob("*.sqlite"))


def combos_for_class(params_path: Path, placeholders: list[str], dbname: str) -> list[tuple[str, ...]]:
    """The parameter-value tuples every query file in this class should run
    with for this graph -- a single empty tuple if the class takes no
    parameters, else every matching row's expanded (ranges/unions) Cartesian
    product, deduped (a shared file could have overlapping rows)."""
    if not placeholders:
        return [()]
    combos: list[tuple[str, ...]] = []
    for rawvals in read_matching_rows(params_path, dbname):
        if len(rawvals) != len(placeholders):
            continue
        expanded = [expand_field(f) for f in rawvals]
        combos.extend(itertools.product(*expanded))
    return list(dict.fromkeys(combos))


def to_int_safe(field: str) -> tuple[int, int | str]:
    """(0, int) if parseable, else (1, field) -- an unparseable value sorts
    after every valid int instead of raising."""
    try:
        return (0, int(field))
    except ValueError:
        return (1, field)


def combo_group_key(combo: tuple[str, ...]) -> tuple[str, ...]:
    """All fields except the last -- the "other parameters" that must match
    for two combos to belong to the same increasing-difficulty series. "Last"
    is positional, decided purely by field order in the params file's
    <dbname> header line, not by name or any validated property -- see the
    "Skipping ahead" note in the module docstring."""
    return combo[:-1] if combo else ()


def ordered_combos_for_faster(combos: list[tuple[str, ...]]) -> list[tuple[str, ...]]:
    """Combos grouped by combo_group_key, each group sorted ascending by its
    last field (numeric if parseable, else string); groups themselves in a
    stable, deterministic order. Only used when --faster is set, so that
    "run this, and if it times out, skip everything later in its group" is
    well-defined."""
    groups: dict[tuple[str, ...], list[tuple[str, ...]]] = {}
    for combo in combos:
        groups.setdefault(combo_group_key(combo), []).append(combo)
    ordered = []
    for key in sorted(groups):
        ordered.extend(sorted(groups[key], key=lambda c: to_int_safe(c[-1]) if c else (0, "")))
    return ordered


# --- execution / timing -----------------------------------------------------

# One row per run of a query. `queryname` is the bare query name (e.g.
# "bounded_reachability"); `label` additionally carries the parameter values
# (e.g. "bounded_reachability[0,10]") and is what appears in time.csv /
# result.csv. n_rows/digest/sha are set only for successful ("ok")
# experiments; peak_rss/peak_disk (bytes) come from execute()'s polling and
# may be None (unsampled, see execute()) for any kind, ok included.
# `repetition` counts from 1, and is None for a query that never ran (SKIPPED).
class Row(NamedTuple):
    dbname: str
    engine: str
    queryclass: str
    queryname: str
    label: str
    value: str
    n_rows: int | None
    digest: str | None
    sha: str | None
    peak_rss: int | None
    peak_disk: int | None
    repetition: int | None


ROWS: list[Row] = []


def emit(dbname: str, engine: str, queryclass: str, queryname: str, label: str, value: str,
         n_rows: int | None = None, digest: str | None = None, sha: str | None = None,
         peak_rss: int | None = None, peak_disk: int | None = None,
         repetition: int | None = 1) -> None:
    ROWS.append(Row(dbname, engine, queryclass, queryname, label, value, n_rows, digest, sha,
                    peak_rss, peak_disk, repetition))


def log_error(dbname: str, engine: str, queryclass: str, label: str,
              stderr_text: str | None = None, note: str | None = None, value: str = "ERROR") -> None:
    lines = [f"===== {value} | {dbname} | {engine} | {queryclass} | {label} ====="]
    if note:
        lines.append(note)
    if stderr_text:
        lines.append(stderr_text.rstrip("\n"))
    elif not note:
        lines.append("(no stderr captured; process likely killed, e.g. OOM/OS)")
    lines.append("")
    ERRLOG.write("\n".join(lines) + "\n")
    # Regular files are block-buffered; without this, errors.log wouldn't
    # reflect a mid-run error until the process exits.
    ERRLOG.flush()


# --- recording the queries that ran -----------------------------------------

# Command lines already recorded for one .py query file, keyed by the .cmd
# path they are written to: one per database, accumulated across the run.
PY_CMDS: dict[Path, list[str]] = {}


def query_dir_for(queryclass: str, combo: tuple[str, ...]) -> Path:
    dirpath = QUERY_DIR / queryclass
    if combo:
        dirpath = dirpath / combo_dirname(combo)
    dirpath.mkdir(parents=True, exist_ok=True)
    return dirpath


def record_query(queryclass: str, combo: tuple[str, ...], qfile: str, query_text: str) -> None:
    """Saves the query as it was actually run -- placeholders substituted --
    under query/<queryclass>/<params>/. The text depends on the parameters
    only, so every database shares one file."""
    (query_dir_for(queryclass, combo) / qfile).write_text(query_text)


def record_py(queryclass: str, combo: tuple[str, ...], pyfile: Path, cmd: list[str]) -> None:
    """Saves a .py query as a copy of the script plus a .cmd file holding the
    command line it runs with, one per database (the script takes the
    database as an argument, so unlike SQL it isn't shared across them)."""
    dirpath = query_dir_for(queryclass, combo)
    shutil.copyfile(pyfile, dirpath / pyfile.name)
    cmd_path = dirpath / f"{pyfile.name}.cmd"
    line = shlex.join(cmd)
    lines = PY_CMDS.setdefault(cmd_path, [])
    if line not in lines:
        lines.append(line)
        cmd_path.write_text("\n".join(lines) + "\n")


# Disables the header row and switches to real CSV output, identical between
# sqlite3 and duckdb. Known gap: NULL renders as empty in sqlite3, "NULL" in
# duckdb; to_int_safe() below tolerates that without aborting the run.
SQL_CSV_PREFIX = ".headers off\n.mode csv\n"


def combo_dirname(combo: tuple[str, ...]) -> str:
    """The directory naming one parameter instance."""
    return ",".join(combo).replace("/", "_")


def scratch_path(queryclass: str, combo: tuple[str, ...], queryname: str, dbname: str, engine: str) -> Path:
    """Where one experiment's raw output is captured, under SCRATCH_DIR; read
    back for its row count and hash, then deleted."""
    dirpath = SCRATCH_DIR / queryclass
    if combo:
        dirpath = dirpath / combo_dirname(combo)
    return dirpath / f"{queryname}__{dbname}__{engine}.raw"


def py_line_to_csv_row(line: str) -> str:
    """A .py query prints either a bare scalar or a parenthesized tuple per
    line; re-encode through csv.writer to match the SQL side's real CSV."""
    line = line.strip()
    try:
        value = ast.literal_eval(line) if line.startswith("(") else line
    except (ValueError, SyntaxError):
        value = line
    row = value if isinstance(value, tuple) else (value,)
    buf = io.StringIO()
    csv.writer(buf, lineterminator="").writerow(row)
    return buf.getvalue()


def row_sort_key(row: str, output_types: list[str]) -> tuple[tuple[int, int | str] | str, ...]:
    """Declared-type prefix (numeric where declared int) plus any undeclared
    trailing fields raw -- never drops a field, or rows tying on the declared
    columns would fall back to input order, which differs between engines."""
    fields = next(csv.reader([row]))
    typed = tuple(to_int_safe(f) if t == "int" else (0, f) for f, t in zip(fields, output_types))
    return typed + tuple(fields[len(output_types):])


# <digest-exclude>, disabled.
# def digest_row(row: str, exclude: set[int]) -> str:
#     """`row` with any <digest-exclude>d columns dropped, for the cross-engine
#     comparison digest only -- the saved file always keeps every column."""
#     if not exclude:
#         return row
#     fields = next(csv.reader([row]))
#     kept = [f for i, f in enumerate(fields) if i not in exclude]
#     buf = io.StringIO()
#     csv.writer(buf, lineterminator="").writerow(kept)
#     return buf.getvalue()


def _sha256_rows(rows: list[str]) -> str:
    return hashlib.sha256(("\n".join(rows) + ("\n" if rows else "")).encode()).hexdigest()


def summarize(text: str, qtype: str, queryclass: str) -> tuple[int, str, str]:
    """Normalizes raw query output into sorted CSV rows (see row_sort_key) and
    returns (n_rows, sha, digest) -- sha over every column, recorded in
    result.csv; digest, equal to sha, used to check engines agree. The rows
    themselves are not kept."""
    output_types = OUTPUT_TYPES[queryclass]
    # exclude = DIGEST_EXCLUDE[queryclass]  # <digest-exclude>, disabled
    rows = [line for line in text.splitlines() if line.strip()]
    if qtype == "cypher":
        rows = rows[1:]
    elif qtype == "py":
        rows = [py_line_to_csv_row(line) for line in rows]
    rows.sort(key=lambda r: row_sort_key(r, output_types))
    sha = _sha256_rows(rows)
    # digest = _sha256_rows([digest_row(r, exclude) for r in rows]) if exclude else sha
    digest = sha
    return len(rows), sha, digest


def save_result(kind: str, raw_path: Path, qtype: str,
                queryclass: str) -> tuple[int, str, str] | tuple[None, None, None]:
    """If the experiment succeeded, post-processes (untimed) the raw captured
    output into (n_rows, sha, digest). Either way, removes the raw file.
    Returns (None, None, None) when there's nothing to read
    (TIMEOUT/ERROR/SKIPPED)."""
    try:
        if kind == "ok":
            text = raw_path.read_text() if raw_path.exists() else ""
            return summarize(text, qtype, queryclass)
        return None, None, None
    finally:
        raw_path.unlink(missing_ok=True)


def _rss_bytes(pid: int) -> int | None:
    """Current resident set size of `pid`, in bytes; None if unreadable (e.g.
    the process just exited). Tries /proc first (Linux, no subprocess spawn),
    falls back to `ps` (also works on macOS)."""
    try:
        with open(f"/proc/{pid}/status") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1]) * 1024
    except FileNotFoundError:
        pass
    except OSError:
        return None
    try:
        out = subprocess.run(["ps", "-o", "rss=", "-p", str(pid)], capture_output=True, text=True)
        return int(out.stdout.strip()) * 1024
    except (subprocess.SubprocessError, ValueError, OSError):
        return None


def _disk_usage_anchors(raw_out_path: Path) -> dict[int, Path]:
    """Filesystems worth watching for one experiment's disk usage: where its
    raw output goes, and the system temp dir (where sqlite/duckdb spill large
    intermediate results). Keyed and deduped by st_dev, in case they coincide."""
    anchors: dict[int, Path] = {}
    for p in (raw_out_path.parent, Path(tempfile.gettempdir())):
        try:
            dev = os.stat(p).st_dev
        except OSError:
            continue
        anchors.setdefault(dev, p)
    return anchors


def _disk_consumed(anchors: dict[int, Path], free_before: dict[int, int]) -> int:
    """Bytes of free space lost across every monitored filesystem since the
    experiment started (see _disk_usage_anchors); never negative, so a
    concurrent process freeing space elsewhere can't show as a decrease.
    0 if there's nothing to monitor."""
    if not anchors:
        return 0
    return max(max(free_before[dev] - shutil.disk_usage(p).free for dev, p in anchors.items()), 0)


def _kill_process_group(proc: subprocess.Popen) -> None:
    """Terminates the whole process group (in case the query spawned
    children), escalating to SIGKILL if it ignores SIGTERM."""
    try:
        os.killpg(proc.pid, signal.SIGTERM)
        proc.wait(timeout=2)
    except (ProcessLookupError, subprocess.TimeoutExpired):
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        proc.wait()


def execute(cmd: list[str], input_text: str | None, raw_out_path: Path,
            env: dict[str, str] | None = None, sample: bool = True
            ) -> tuple[str, float | None, str | None, int | None, int | None]:
    """Runs cmd with stdout/stderr redirected straight to temp files next to
    raw_out_path (OS-level, like shell `>`, so capturing output adds no
    overhead to the timed call), polling it instead of blocking so a query
    can be killed early on TIMEOUT/OOM/DISKFULL rather than only on wall
    time. Peak RSS and disk consumption are sampled throughout (regardless
    of whether MAX_RAM_BYTES/MAX_DISK_BYTES are set) for reporting; those
    globals (None means unchecked) additionally trigger an early kill when
    exceeded. Enforced via RSS/free-space polling rather than a hard
    rlimit: RLIMIT_AS would count virtual address space, which mmap-heavy
    engines like DuckDB reserve far in excess of what they actually use,
    causing false positives unrelated to real memory pressure. A query that
    finishes faster than one poll interval (RESOURCE_POLL_S) is never
    sampled, so its peak RSS/disk come back as None rather than a
    misleading 0.
    Returns (kind, ms, stderr, peak_rss_bytes, peak_disk_bytes) where kind
    is 'ok'/'timeout'/'oom'/'diskfull'/'error'."""
    anchors = _disk_usage_anchors(raw_out_path)
    free_before = {dev: shutil.disk_usage(p).free for dev, p in anchors.items()}

    stdin_path = raw_out_path.parent / (raw_out_path.name + ".stdin") if input_text is not None else None
    if stdin_path is not None and input_text is not None:
        stdin_path.write_text(input_text)
    err_path = raw_out_path.parent / (raw_out_path.name + ".stderr")

    try:
        with open(raw_out_path, "wb") as out_f, open(err_path, "wb") as err_f:
            stdin_f = open(stdin_path, "rb") if stdin_path is not None else subprocess.DEVNULL
            try:
                proc = subprocess.Popen(cmd, stdin=stdin_f, stdout=out_f, stderr=err_f,
                                         env=env, start_new_session=True)
            finally:
                if not isinstance(stdin_f, int):
                    stdin_f.close()

            kind = None
            peak_rss, peak_disk = None, None
            start = time.perf_counter()
            tick = 0
            try:
                while True:
                    try:
                        proc.wait(timeout=RESOURCE_POLL_S)
                        break
                    except subprocess.TimeoutExpired:
                        pass
                    elapsed = time.perf_counter() - start
                    if elapsed > TIMEOUT_S:
                        kind = "timeout"
                    elif sample and tick % USAGE_CHECK_EVERY == 0:
                        rss = _rss_bytes(proc.pid)
                        if rss is not None:
                            peak_rss = rss if peak_rss is None else max(peak_rss, rss)
                        consumed = _disk_consumed(anchors, free_before)
                        peak_disk = consumed if peak_disk is None else max(peak_disk, consumed)
                        if MAX_RAM_BYTES is not None and peak_rss is not None and peak_rss > MAX_RAM_BYTES:
                            kind = "oom"
                        elif MAX_DISK_BYTES is not None and peak_disk > MAX_DISK_BYTES:
                            kind = "diskfull"
                    if PROGRESS is not None and tick % PROGRESS_EVERY == 0:
                        PROGRESS.draw()
                    tick += 1
                    if kind is not None:
                        _kill_process_group(proc)
                        break
            except BaseException:
                _kill_process_group(proc)
                raise
            elapsed_ms = (time.perf_counter() - start) * 1000
    finally:
        if stdin_path is not None:
            stdin_path.unlink(missing_ok=True)

    if kind is not None:
        err_path.unlink(missing_ok=True)
        return kind, None, None, peak_rss, peak_disk
    stderr_text = err_path.read_text() if err_path.exists() else ""
    err_path.unlink(missing_ok=True)
    if proc.returncode == 0:
        return "ok", elapsed_ms, None, peak_rss, peak_disk
    return "error", None, stderr_text, peak_rss, peak_disk


def finalize(dbname: str, engine: str, queryclass: str, queryname: str, label: str, kind: str,
             ms: float | None, err: str | None, n_rows: int | None = None,
             digest: str | None = None, sha: str | None = None, peak_rss: int | None = None,
             peak_disk: int | None = None, repetition: int = 1) -> None:
    rest = (n_rows, digest, sha, peak_rss, peak_disk, repetition)
    if kind == "timeout":
        emit(dbname, engine, queryclass, queryname, label, "TIMEOUT", *rest)
    elif kind in ("oom", "diskfull"):
        value = kind.upper()
        emit(dbname, engine, queryclass, queryname, label, value, *rest)
        if err:
            log_error(dbname, engine, queryclass, label, err, value=value)
    elif kind == "ok":
        emit(dbname, engine, queryclass, queryname, label, f"{ms:.0f}", *rest)
    else:
        emit(dbname, engine, queryclass, queryname, label, "ERROR", *rest)
        log_error(dbname, engine, queryclass, label, err)


def engine_failure(kind: str, err: str | None) -> str:
    """'oom' or 'diskfull' for an error the engine reports as one, else kind."""
    if kind == "error" and err:
        for failure, pattern in ENGINE_FAILURES:
            if pattern.search(err):
                return failure
    return kind


def cypher_error(raw_path: Path) -> str | None:
    """The query's stdout if kuzu/lbug reported an error in it, a note if it
    printed no header line, else None."""
    text = raw_path.read_text() if raw_path.exists() else ""
    if any(line.startswith("Error:") for line in text.splitlines()):
        return text
    if not text.strip():
        return "no output, not even a header line: the file holds no statement"
    return None


def run_cli(dbname: str, engine: str, queryclass: str, queryname: str, label: str,
            query_text: str, qfile: str, combo: tuple[str, ...] = (),
            gave_up: set[tuple[str, str, tuple[str, ...]]] | None = None) -> None:
    """Runs a .sql/.cypher query on one engine's CLI."""
    group_key = combo_group_key(combo)
    record_query(queryclass, combo, qfile, query_text)
    if gave_up is not None and (queryname, engine, group_key) in gave_up:
        emit(dbname, engine, queryclass, queryname, label, "SKIPPED", repetition=None)
        return
    dbfile = DBDIR / f"{dbname}{ENGINE_SUFFIX[engine]}"
    if not dbfile.exists():
        emit(dbname, engine, queryclass, queryname, label, "ERROR")
        log_error(dbname, engine, queryclass, label, note=f"db file not found: {dbfile}")
        return
    qtype = "cypher" if engine in CYPHER_ENGINES else "sql"
    raw_path = scratch_path(queryclass, combo, queryname, dbname, engine)
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    exec_text = query_text if qtype == "cypher" else SQL_CSV_PREFIX + query_text
    for repetition in range(1, REPEAT + 1):
        if engine == NEO4J_ENGINE:
            note = neo4j_prepare(dbname)
            if note is not None:
                kind = "error"
                emit(dbname, engine, queryclass, queryname, label, "ERROR", repetition=repetition)
                log_error(dbname, engine, queryclass, label, note=note)
                advance_progress()
                break
            assert NEO4J_SERVER is not None
            cmd = [str(CLIENT_PYTHON), str(CLIENT), NEO4J_SERVER.uri,
                   "--timeout", f"{TIMEOUT_S + NEO4J_TIMEOUT_MARGIN_S:.0f}"]
        else:
            cmd = [*ENGINE_CMD[engine], str(dbfile)]
        kind, ms, err, peak_rss, peak_disk = execute(cmd, exec_text, raw_path,
                                                     sample=engine != NEO4J_ENGINE)
        if qtype == "cypher" and kind == "ok":
            err = cypher_error(raw_path)
            if err is not None:
                kind, ms = "error", None
        kind = engine_failure(kind, err)
        n_rows, sha, digest = save_result(kind, raw_path, qtype=qtype, queryclass=queryclass)
        finalize(dbname, engine, queryclass, queryname, label, kind, ms, err, n_rows, digest, sha,
                 peak_rss, peak_disk, repetition)
        advance_progress()
        if kind != "ok":
            break
    if gave_up is not None and kind in GIVE_UP_KINDS:
        gave_up.add((queryname, engine, group_key))


def run_py(dbname: str, engine: str, queryclass: str, queryname: str, label: str, pyfile: Path,
           args: list[str], combo: tuple[str, ...] = (),
           gave_up: set[tuple[str, str, tuple[str, ...]]] | None = None) -> None:
    """Runs a .py query on one PY_ENGINES entry: the engines share the script
    and args, only GRAPH_BACKEND in the subprocess env differs (see graph_backend.py)."""
    group_key = combo_group_key(combo)
    # Only the environment differs between the two engines, so one command
    # line covers both.
    cmd = [str(PYTHON), str(pyfile), dbname, *args]
    record_py(queryclass, combo, pyfile, cmd)
    if gave_up is not None and (queryname, engine, group_key) in gave_up:
        emit(dbname, engine, queryclass, queryname, label, "SKIPPED", repetition=None)
        return
    if not PYTHON.exists():
        emit(dbname, engine, queryclass, queryname, label, "ERROR")
        log_error(dbname, engine, queryclass, label, note=f"python not found: {PYTHON}")
        return
    existing_pp = os.environ.get("PYTHONPATH", "")
    pythonpath = str(HERE) + (os.pathsep + existing_pp if existing_pp else "")
    env = {**os.environ, "PYTHONPATH": pythonpath, "GRAPH_BACKEND": PY_ENGINES[engine]}
    raw_path = scratch_path(queryclass, combo, queryname, dbname, engine)
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    for repetition in range(1, REPEAT + 1):
        kind, ms, err, peak_rss, peak_disk = execute(cmd, None, raw_path, env=env)
        kind = engine_failure(kind, err)
        n_rows, sha, digest = save_result(kind, raw_path, qtype="py", queryclass=queryclass)
        finalize(dbname, engine, queryclass, queryname, label, kind, ms, err, n_rows, digest, sha,
                 peak_rss, peak_disk, repetition)
        advance_progress()
        if kind != "ok":
            break
    if gave_up is not None and kind in GIVE_UP_KINDS:
        gave_up.add((queryname, engine, group_key))


# .sql.sh generators, disabled.
# def run_generator(dbname: str, queryclass: str, queryname: str, label: str, genfile: Path,
#                   args: list[str], combo: tuple[str, ...] = (),
#                   gave_up: set[tuple[str, str, tuple[str, ...]]] | None = None) -> None:
#     """Runs the .sql.sh generator itself (not the query) under TIMEOUT_S. A
#     generator hang/failure is reported as TIMEOUT/ERROR for both SQL engines
#     directly, rather than falling through to run_cli("")."""
#     active_engines = [e for e in SQL_ENGINES if e in SELECTED_ENGINES]
#     if not active_engines:
#         return
#     group_key = combo_group_key(combo)
#     try:
#         proc = subprocess.run(
#             ["bash", str(genfile), *args],
#             capture_output=True, text=True, timeout=TIMEOUT_S,
#         )
#     except subprocess.TimeoutExpired:
#         for engine in active_engines:
#             emit(dbname, engine, queryclass, queryname, label, "TIMEOUT")
#             if gave_up is not None:
#                 gave_up.add((queryname, engine, group_key))
#         return
#     if proc.returncode != 0:
#         for engine in active_engines:
#             emit(dbname, engine, queryclass, queryname, label, "ERROR")
#             log_error(dbname, engine, queryclass, label, proc.stderr,
#                       note=f"generator {genfile.name} failed (exit {proc.returncode})")
#         return
#     qfile = genfile.name[: -len(".sql.sh")] + ".sql"
#     run_cli(dbname, queryclass, queryname, label, proc.stdout, qfile, combo, gave_up)


def run_spec(dbname: str, engine: str, spec: QuerySpec, combo: tuple[str, ...],
             gave_up: set[tuple[str, str, tuple[str, ...]]] | None) -> None:
    """Runs one query spec with one parameter combo on one of its engines,
    appending to ROWS (via emit, inside run_cli/run_py)."""
    vals = list(combo)
    label = f"{spec.queryname}[{','.join(vals)}]" if vals else spec.queryname
    if spec.qtype == "py":
        run_py(dbname, engine, spec.queryclass, spec.queryname, label, spec.path, vals, combo, gave_up)
    # elif spec.qtype == "generator":  # .sql.sh generators, disabled
    #     run_generator(dbname, spec.queryclass, spec.queryname, label, spec.path, vals, combo, gave_up)
    else:
        text = spec.path.read_text()
        if vals:
            for ph, v in zip(PLACEHOLDERS[spec.queryclass], vals):
                text = text.replace(ph, v)
        run_cli(dbname, engine, spec.queryclass, spec.queryname, label, text, spec.path.name,
                combo, gave_up)


# --- cache eviction ----------------------------------------------------------

# How each engine block starts cold, chosen once in main(): "fadvise", "purge",
# or None (off, or no method), with EVICTION_NOTE saying which for environment.log.
EVICTION: str | None = None
EVICTION_NOTE = ""
ENV_LOG: Path
EVICTION_FAILURES = 0
# seconds between two renewals of sudo's credentials while `purge` needs them
SUDO_KEEPALIVE_S = 60
SIDECAR_SUFFIXES = ("-wal", "-shm", ".wal")


def vizitig_data_dir() -> Path:
    return Path(os.environ.get("VIZITIG_DIR", "~/.vizitig")).expanduser() / "data"


def engine_data_files(engine: str, dbname: str) -> list[Path]:
    """The existing files and directories `engine` reads its data from for `dbname`."""
    if engine in PY_ENGINES:
        mains = [vizitig_data_dir() / f"{dbname}.db", vizitig_data_dir() / signed_graph_filename(dbname)]
    else:
        mains = [DBDIR / f"{dbname}{ENGINE_SUFFIX[engine]}"]
    paths = [p.with_name(p.name + s) for p in mains for s in ("", *SIDECAR_SUFFIXES)]
    return [p for p in paths if p.exists()]


def _sudo(*args: str, timeout: float | None = None) -> subprocess.CompletedProcess[str] | None:
    """Runs sudo non-interactively; None if it could not be run at all."""
    try:
        return subprocess.run(["sudo", "-n", *args], capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None


def _keep_sudo_alive() -> None:
    while True:
        time.sleep(SUDO_KEEPALIVE_S)
        _sudo("-v")


def choose_eviction(evict: bool) -> None:
    """Sets EVICTION and EVICTION_NOTE; on macOS, asks for the sudo password
    once and keeps the credentials alive for the rest of the run."""
    global EVICTION, EVICTION_NOTE
    if not evict:
        EVICTION, EVICTION_NOTE = None, "off (--no-evict)"
    elif sys.platform == "linux":
        EVICTION, EVICTION_NOTE = "fadvise", "per file (posix_fadvise DONTNEED)"
    elif sys.platform != "darwin":
        EVICTION, EVICTION_NOTE = None, f"unavailable (no method on {sys.platform})"
    elif shutil.which("purge") is None and not Path("/usr/sbin/purge").exists():
        EVICTION, EVICTION_NOTE = None, "unavailable (no purge command)"
    else:
        cached = _sudo("-v")
        if cached is not None and cached.returncode == 0:
            authorized = True
        elif not sys.stdin.isatty():
            authorized, EVICTION_NOTE = False, "unavailable (sudo purge needs a password, and there is no terminal)"
        else:
            print(bold("Starting each engine cold runs `sudo purge`: sudo asks for your password once."))
            try:
                authorized = subprocess.run(["sudo", "-v"]).returncode == 0
            except KeyboardInterrupt:
                print()
                sys.exit(130)
            EVICTION_NOTE = "" if authorized else "unavailable (sudo -v failed)"
        if authorized:
            threading.Thread(target=_keep_sudo_alive, daemon=True).start()
            EVICTION, EVICTION_NOTE = "purge", "sudo purge (whole cache)"
    if EVICTION is None and evict:
        print(yellow(f"! cache eviction {EVICTION_NOTE}: engines may start warm"))


def evict(engine: str, dbname: str) -> None:
    """Drops `engine`'s data for `dbname` from the OS page cache (or, with
    purge, the whole cache); a failure is warned about and logged, never fatal."""
    global EVICTION_FAILURES
    if EVICTION is None:
        return
    reason = None
    if EVICTION == "purge":
        done = _sudo("purge", timeout=600)
        if done is None or done.returncode != 0:
            reason = "sudo purge failed" + (f": {(done.stderr or done.stdout).strip()}" if done else "")
    elif sys.platform == "linux":
        failed = [] if engine_data_files(engine, dbname) else ["no data file found"]
        for path in engine_data_files(engine, dbname):
            files = ([Path(d) / f for d, _, fs in os.walk(path) for f in fs] if path.is_dir() else [path])
            for f in files:
                try:
                    fd = os.open(f, os.O_RDONLY)
                    try:
                        os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)
                    finally:
                        os.close(fd)
                except OSError as exc:
                    failed.append(f"{f}: {exc.strerror}")
        if failed:
            reason = "; ".join(failed)
    if reason is not None:
        warn(f"! {engine} on {dbname} may start warm: {reason}")
        append_eviction_failure(ENV_LOG, EVICTION_FAILURES == 0, dbname, engine, reason)
        EVICTION_FAILURES += 1


# --- Neo4j's server -------------------------------------------------------------

def neo4j_failed(dbname: str, what: str, detail: str) -> str:
    """Logs, once, a failure of the Neo4j server on `dbname`, and returns the
    note each query it leaves without a server gets."""
    warn(f"! the Neo4j server on {dbname} {what} (see errors.log)")
    ERRLOG.write(f"===== NEO4J SERVER | {dbname} | {what} =====\n{detail.rstrip()}\n\n")
    ERRLOG.flush()
    return f"no Neo4j server: it {what} (see the NEO4J SERVER entry above)"


# The server of the running neo4j block, None outside it or if it did not
# start (NEO4J_FAILURE then says why).
NEO4J_SERVER: Neo4jServer | None = None
NEO4J_FAILURE = ""


@contextmanager
def neo4j_server(dbname: str) -> Iterator[None]:
    """Runs a server on dbs/<dbname>.neo4j for the duration of the block, if
    that export exists; a server that does not start leaves NEO4J_SERVER None."""
    global NEO4J_SERVER, NEO4J_FAILURE
    NEO4J_FAILURE = ""
    data_dir = DBDIR / f"{dbname}{ENGINE_SUFFIX[NEO4J_ENGINE]}"
    if not data_dir.is_dir():
        yield
        return
    server = Neo4jServer(data_dir, heap=NEO4J_HEAP, pagecache=NEO4J_PAGECACHE,
                         transactions_max=NEO4J_TRANSACTIONS_MAX,
                         transaction_timeout_s=TIMEOUT_S + NEO4J_TIMEOUT_MARGIN_S, work_parent=SCRATCH_DIR)
    try:
        try:
            server.start()
            NEO4J_SERVER = server
        except Neo4jError as exc:
            NEO4J_FAILURE = neo4j_failed(dbname, "did not start", str(exc))
        yield
    finally:
        NEO4J_SERVER = None
        server.close()


def neo4j_restart(dbname: str) -> None:
    """Restarts the block's server, untimed, if it runs; one that does not
    restart leaves NEO4J_SERVER None."""
    global NEO4J_SERVER, NEO4J_FAILURE
    server = NEO4J_SERVER
    if server is None:
        return
    if not server.alive():
        neo4j_failed(dbname, "died, and was restarted", f"its log ended with:\n{server.log_tail()}")
    try:
        server.restart()
    except Neo4jError as exc:
        NEO4J_SERVER = None
        NEO4J_FAILURE = neo4j_failed(dbname, "did not restart", str(exc))


def neo4j_prepare(dbname: str) -> str | None:
    """Gets the block's server ready for a timed run, untimed: running
    (restarted if it died), no transaction left, query caches cleared. None
    if ready, else why not."""
    global NEO4J_SERVER, NEO4J_FAILURE
    server = NEO4J_SERVER
    if server is None:
        return NEO4J_FAILURE or "no Neo4j server"
    if not server.alive():
        neo4j_failed(dbname, "died, and was restarted", f"its log ended with:\n{server.log_tail()}")
        try:
            server.restart()
        except Neo4jError as exc:
            NEO4J_SERVER = None
            NEO4J_FAILURE = neo4j_failed(dbname, "did not restart", str(exc))
            return NEO4J_FAILURE
    if not server.end_transactions():
        return "transactions of earlier runs were still running on the Neo4j server"
    cleared = server.query("CALL db.clearQueryCaches()")
    if cleared.returncode != 0:
        return f"could not clear the Neo4j query caches: {cleared.stderr.strip()}"
    return None


# Rows of one graph, by (query class, combo): what print_section compares.
Sections = dict[tuple[str, tuple[str, ...]], list[Row]]


def run_engine_block(dbname: str, engine: str, specs: list[QuerySpec],
                     class_combos: dict[str, list[tuple[str, ...]]], faster: bool,
                     sections: Sections) -> None:
    """Runs every query of every class on one engine and one graph, in class
    then combo order, adding the rows to `sections`. Each class starts cold:
    on a restarted Neo4j server, then with the engine's data evicted."""
    global PROGRESS
    engine_specs = {queryclass: [s for s in specs if s.queryclass == queryclass and engine in s.engines]
                    for queryclass in class_combos}
    n_queries = sum(len(combos) * len(engine_specs[qc]) for qc, combos in class_combos.items())
    if n_queries == 0:
        return
    with neo4j_server(dbname) if engine == NEO4J_ENGINE else nullcontext():
        PROGRESS = Progress(engine, dbname, n_queries * REPEAT, time.perf_counter())
        PROGRESS.start()
        fresh = True
        for queryclass, combos in class_combos.items():
            if not combos or not engine_specs[queryclass]:
                continue
            if engine == NEO4J_ENGINE and not fresh:
                neo4j_restart(dbname)
            fresh = False
            evict(engine, dbname)
            gave_up: set[tuple[str, str, tuple[str, ...]]] | None = (
                set() if faster and FASTER_MONOTONIC[queryclass] else None)
            for combo in combos:
                n_before = len(ROWS)
                for spec in engine_specs[queryclass]:
                    after = PROGRESS.done + REPEAT
                    run_spec(dbname, engine, spec, combo, gave_up)
                    PROGRESS.done = after
                    PROGRESS.draw()
                sections.setdefault((queryclass, combo), []).extend(ROWS[n_before:])
        PROGRESS = None
    if USE_COLOR:
        print()


PROGRESS_BAR_WIDTH = 30
PROGRESS_BAR_MIN_WIDTH = 5


@dataclass
class Progress:
    """One line per engine block: redrawn in place as a progress bar,
    right-aligned, on a terminal (on a second line when the first is too
    narrow); printed once otherwise."""
    engine: str
    dbname: str
    total: int
    started: float
    done: int = 0
    two_lines: bool = False

    def start(self) -> None:
        if not USE_COLOR:
            print(f"{self.engine} on {self.dbname}: {self.total} run{'s' if self.total != 1 else ''}")
            sys.stdout.flush()
            return
        name, count, clock = self.texts()
        room = shutil.get_terminal_size().columns - 1 - len(f"{name}   {count}  {clock}")
        if room < PROGRESS_BAR_MIN_WIDTH:
            self.two_lines = True
            print(f"{bold(self.engine)} on {self.dbname}")
        self.draw()

    def texts(self) -> tuple[str, str, str]:
        minutes, seconds = divmod(int(time.perf_counter() - self.started), 60)
        hours, minutes = divmod(minutes, 60)
        return (f"{self.engine} on {self.dbname}", f"{self.done:>{len(str(self.total))}}/{self.total}",
                f"{hours}:{minutes:02d}:{seconds:02d}")

    def bar(self, width: int) -> str:
        filled = width * self.done // self.total if self.total else width
        return "█" * filled + "·" * (width - filled)

    def draw(self) -> None:
        if not USE_COLOR:
            return
        name, count, clock = self.texts()
        columns = shutil.get_terminal_size().columns - 1
        if self.two_lines:
            width = min(PROGRESS_BAR_WIDTH, columns - len(f" {count}  {clock}"))
            if width < 1:
                line = f"{count}  {clock}"[:columns]
            else:
                pad = " " * (columns - width - len(f" {count}  {clock}"))
                line = f"{pad}{dim(self.bar(width))} {count}  {dim(clock)}"
        else:
            width = min(PROGRESS_BAR_WIDTH, columns - len(f"{name}   {count}  {clock}"))
            if width < PROGRESS_BAR_MIN_WIDTH:
                line = f"{name}  {count}  {clock}"[:columns]
            else:
                pad = " " * (columns - len(f"{name}  ") - width - len(f" {count}  {clock}"))
                line = f"{bold(self.engine)} on {self.dbname}  {pad}{dim(self.bar(width))} {count}  {dim(clock)}"
        print(f"\r\033[K{line}", end="")
        sys.stdout.flush()


def warn(message: str) -> None:
    """Prints `message` in yellow on a line of its own, then redraws the
    progress line it interrupted, if any."""
    interrupting = PROGRESS is not None and USE_COLOR
    print(("\n" if interrupting else "") + yellow(message))
    if interrupting and PROGRESS is not None:
        if PROGRESS.two_lines:
            print(f"{bold(PROGRESS.engine)} on {PROGRESS.dbname}")
        PROGRESS.draw()


def advance_progress() -> None:
    """Counts one run of a query on the engine block's progress line."""
    if PROGRESS is not None:
        PROGRESS.done += 1
        PROGRESS.draw()


# The engine block running, redrawn by execute() while a query runs.
PROGRESS: Progress | None = None
# execute() poll ticks between two redraws of PROGRESS: about a second.
PROGRESS_EVERY = 20


# --- reporting ---------------------------------------------------------------

# ANSI colors, disabled automatically when stdout isn't a terminal (e.g. piped
# to a file or `less`) so no stray escape codes leak into saved output.
USE_COLOR = sys.stdout.isatty()


def _c(sgr: str, s: str) -> str:
    return f"\033[{sgr}m{s}\033[0m" if USE_COLOR else s


def bold(s: str) -> str:      return _c("1", s)
def dim(s: str) -> str:       return _c("2", s)
def green(s: str) -> str:     return _c("32", s)
def red(s: str) -> str:       return _c("31", s)
def yellow(s: str) -> str:    return _c("33", s)
def magenta(s: str) -> str:   return _c("35", s)
def cyan_bold(s: str) -> str: return _c("1;36", s)

MISMATCH_LOG_BLOCKS: list[str] = []


def format_ms(ms: float) -> str:
    """Human-friendly duration for the console; time.csv keeps raw milliseconds."""
    if ms < 1000:
        return f"{ms:.0f}ms"
    seconds = ms / 1000
    if seconds < 60:
        return f"{seconds:.1f}s"
    minutes, seconds = divmod(seconds, 60)
    return f"{int(minutes)}m {seconds:.0f}s"


def format_bytes(n: int) -> str:
    """Human-friendly byte count for the console; time.csv keeps raw MB."""
    if n >= 1024 ** 3:
        return f"{n / 1024 ** 3:.1f}GB"
    if n >= 1024 ** 2:
        return f"{n / 1024 ** 2:.0f}MB"
    if n >= 1024:
        return f"{n / 1024:.0f}KB"
    return f"{n}B"


def format_dirty(dirty: list[tuple[str, Changes]]) -> str:
    """The checkouts not known to be clean, as one phrase -- what each one
    carries where git could say, and why not where it couldn't. Tracked and
    untracked are counted apart: a commit identifies only the first."""
    parts = []
    for name, changes in dirty:
        if changes is None:
            parts.append(f"{name} (could not be checked)")
            continue
        tracked, untracked = changes
        counts = ([f"{len(tracked)} tracked modified"] if tracked else []
                  ) + ([f"{len(untracked)} untracked"] if untracked else [])
        parts.append(f"{name} ({', '.join(counts)})")
    return ", ".join(parts)


DIRTY_FILES_SHOWN = 20


def dirty_file_lines(dirty: list[tuple[str, Changes]]) -> list[str]:
    """The uncommitted paths behind the warning, grouped by checkout and
    capped -- printed once, where the run starts and they can still be acted
    on; environment.log carries the full list."""
    lines = []
    for name, changes in dirty:
        if changes is None:
            continue
        tracked, untracked = changes
        files = [("modified", f) for f in tracked] + [("untracked", f) for f in untracked]
        if not files:
            continue
        lines.append(f"    {name}")
        lines += [f"      {kind:<10} {f}" for kind, f in files[:DIRTY_FILES_SHOWN]]
        if len(files) > DIRTY_FILES_SHOWN:
            lines.append(f"      ... and {len(files) - DIRTY_FILES_SHOWN} more"
                          " (full list in environment.log)")
    return lines


@dataclass
class QueryRuns:
    """The repetitions of one query on one engine, within a section."""
    queryname: str
    engine: str
    rows: list[Row]

    @property
    def failure(self) -> Row | None:
        return next((r for r in self.rows if r.value in NO_OUTPUT_VALUES), None)

    @property
    def times(self) -> list[float]:
        return [float(r.value) for r in self.rows if r.value not in NO_OUTPUT_VALUES]

    @property
    def varies(self) -> bool:
        return len({r.digest for r in self.rows if r.digest is not None}) > 1

    def status(self) -> str:
        failure = self.failure
        if failure is not None:
            if REPEAT > 1 and failure.repetition is not None:
                return f"{failure.value} (repetition {failure.repetition}/{REPEAT})"
            return failure.value
        times = self.times
        if len(times) == 1:
            return format_ms(times[0])
        median = f"median {format_ms(statistics.median(times))}"
        if len(times) < QUARTILES_FROM:
            return median
        q1, _, q3 = statistics.quantiles(times, n=4, method="inclusive")
        return f"{median} (Q1 {format_ms(q1)}, Q3 {format_ms(q3)})"

    def sort_key(self) -> tuple[int, float, str, str]:
        failure = self.failure
        if failure is not None:
            rank = {"TIMEOUT": 1, "OOM": 2, "DISKFULL": 3, "SKIPPED": 4}.get(failure.value, 5)
            return (rank, 0.0, self.queryname, self.engine)
        return (0, statistics.median(self.times), self.queryname, self.engine)


def print_section(dbname: str, queryclass: str, combo: tuple[str, ...], rows: list[Row]) -> bool:
    """Prints one section (everything comparable for queryclass/dbname/combo),
    engines ranked fastest to slowest, flagged in red on cross-engine digest
    mismatch, or a note when no selected engine runs the class. Returns
    whether a mismatch was found."""
    digests = {r.digest for r in rows if r.digest is not None}
    mismatch = len(digests) > 1

    header = f"{cyan_bold(queryclass)} on {bold(dbname)}"
    if combo:
        header += f" {dim('[' + ','.join(combo) + ']')}"
    print(header + ":")

    if not rows:
        print("\t" + dim("(no selected engine runs this)"))
        print()
        sys.stdout.flush()
        return False

    groups: dict[tuple[str, str], list[Row]] = {}
    for r in rows:
        groups.setdefault((r.queryname, r.engine), []).append(r)
    ordered = sorted((QueryRuns(q, e, rs) for (q, e), rs in groups.items()), key=QueryRuns.sort_key)
    width = max(len(f"{g.queryname} with {g.engine}") for g in ordered)
    for g in ordered:
        desc = f"{g.queryname} with {g.engine}".ljust(width)
        failure = g.failure
        status = g.status()
        if failure is None:
            status = dim(status) if mismatch else green(status)
        elif failure.value == "TIMEOUT":
            status = yellow(status)
        elif failure.value in ("OOM", "DISKFULL"):
            status = magenta(status)
        elif failure.value == "SKIPPED":
            status = dim(status)
        else:
            status = red(status)
        line = f"\t- {desc} : {status}"
        peaks_rss = [r.peak_rss for r in g.rows if r.peak_rss is not None]
        peaks_disk = [r.peak_disk for r in g.rows if r.peak_disk is not None]
        usage = ([f"ram {format_bytes(max(peaks_rss))}"] if peaks_rss else []
                 ) + ([f"disk {format_bytes(max(peaks_disk))}"] if peaks_disk else [])
        if usage:
            line += "  " + dim(f"({', '.join(usage)})")
        if g.varies:
            line += "  " + red(bold("⚠ VARIES"))
        if mismatch:
            line += "  " + red(bold("⚠ MISMATCH"))
        print(line)
    print()
    # stdout is block-buffered when not attached to a terminal; without this,
    # sections wouldn't appear until the whole run ends.
    sys.stdout.flush()

    if mismatch:
        params = ",".join(combo)
        block = [f"{queryclass}[{params}] on {dbname}: outputs differ across engines or repetitions"]
        for g in ordered:
            done = [r for r in g.rows if r.digest is not None]
            if not done:
                continue
            if g.varies:
                block += [f"  {g.queryname} with {g.engine}, repetition {r.repetition}: "
                          f"{r.n_rows} rows, sha256={r.digest}" for r in done]
            else:
                block.append(f"  {g.queryname} with {g.engine}: {done[0].n_rows} rows, sha256={done[0].digest}")
        MISMATCH_LOG_BLOCKS.append("\n".join(block) + "\n")

    return mismatch


def print_run_dir(run_dir: Path) -> None:
    """The run directory, then what it holds, one file per line."""
    entries = [("time.csv", "times"),
               ("result.csv", "rows, hashes"),
               ("mismatches.log", "mismatches"),
               ("errors.log", "errors"),
               ("query/", "queries"),
               ("environment.log", "environment"),
               ("databases.csv", "graph sizes"),
               ("pip.log", "packages")]
    present = [(name, note) for name, note in entries if (run_dir / name.rstrip("/")).exists()]
    if not present:
        return
    print(f"\n{bold(str(run_dir) + os.sep)}")
    width = max(len(name) for name, _ in present)
    for name, note in present:
        print(f"    {name.ljust(width)}  {dim(note)}")


# --- committing the run ------------------------------------------------------

# Results live on their own orphan branch: run directories at its root, no
# shared history with the code branches, so publishing results never
# publishes code (and the reverse).
RESULTS_BRANCH = "results"
# A push that outlives this is treated as failed rather than left to hang a
# finished run.
PUSH_TIMEOUT_S = 120


def _git_failure(proc: subprocess.CompletedProcess[str]) -> str:
    """The line of git's output that says what went wrong."""
    lines = [line.strip() for line in (proc.stderr + proc.stdout).splitlines() if line.strip()]
    for line in lines:
        if line.startswith(("error:", "fatal:")) or "rejected" in line:
            return line
    return lines[0] if lines else "git failed"


def _git(*args: str, timeout: int | None = None) -> subprocess.CompletedProcess[str] | None:
    """Runs git, never interactively. None if git could not be run at all."""
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    env.setdefault("GIT_SSH_COMMAND", "ssh -oBatchMode=yes")
    try:
        return subprocess.run(["git", *args], capture_output=True, text=True, env=env,
                              timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None


def _checked_out_branch(path: Path) -> str | None:
    """The branch the worktree containing `path` has checked out -- named
    even when the branch has no commits yet -- or None if `path` isn't in a
    worktree."""
    probe = _git("-C", str(path), "symbolic-ref", "--short", "HEAD")
    if probe is None or probe.returncode != 0:
        return None
    return probe.stdout.strip()


def _is_results_worktree(path: Path) -> bool:
    """Whether `path` is itself a worktree with RESULTS_BRANCH checked out. A
    plain directory inside the repository is not, even though git answers for
    it from the enclosing checkout."""
    return (path / ".git").exists() and _checked_out_branch(path) == RESULTS_BRANCH


def ensure_results_worktree(results_dir: Path) -> None:
    """Checks RESULTS_BRANCH out as a worktree at results_dir, creating the
    orphan branch on first use, so that a run writes its results straight
    into the branch that keeps them. Only done for a directory that is
    absent or empty: git will not adopt one that already holds files."""
    # Absolute: git resolves a relative path against -C's directory, not ours.
    results_dir = results_dir.resolve()
    if _is_results_worktree(results_dir):
        return
    anchor = results_dir.parent
    if not anchor.exists():
        return
    in_repo = _git("-C", str(anchor), "rev-parse", "--absolute-git-dir")
    if in_repo is None or in_repo.returncode != 0:
        return
    known = _git("-C", str(anchor), "rev-parse", "--verify", "--quiet",
                 f"refs/heads/{RESULTS_BRANCH}")
    branch_exists = known is not None and known.returncode == 0
    add_args = ([str(results_dir), RESULTS_BRANCH] if branch_exists
                else ["--orphan", "-b", RESULTS_BRANCH, str(results_dir)])
    if results_dir.exists() and any(results_dir.iterdir()):
        name = results_dir.name
        add = (f"git worktree add {name} {RESULTS_BRANCH}" if branch_exists
               else f"git worktree add --orphan -b {RESULTS_BRANCH} {name}")
        print(yellow(f"! {name}{os.sep} holds files but is not a {RESULTS_BRANCH} "
                      "worktree, so runs written there cannot be committed."))
        print(yellow("  To adopt it, keeping the runs already in it:"))
        print(dim(f"      cd {anchor}"))
        print(dim(f"      mv {name} {name}.bak"))
        print(dim(f"      {add}"))
        print(dim(f"      mv {name}.bak/* {name}/ && rmdir {name}.bak"))
        print()
        return
    added = _git("-C", str(anchor), "worktree", "add", *add_args)
    if added is None or added.returncode != 0:
        detail = _git_failure(added) if added is not None else "git could not be run"
        print(yellow(f"! results worktree not created: {detail}"))
        return
    print(green(f"✓ {RESULTS_BRANCH} checked out as a worktree at {results_dir}{os.sep}"))


def write_result_csvs(run_dir: Path) -> None:
    """time.csv and result.csv for every experiment recorded so far. Written
    on the way out whether the run finished or was stopped, so a run that
    ends early still keeps the measurements it had already taken."""
    ordered_rows = sorted(ROWS, key=lambda r: (r.queryclass, r.label, r.dbname,
                                               ENGINE_RANK.get(r.engine, 9), r.repetition or 0))
    with open(run_dir / "time.csv", "w", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["database", "engine", "query class", "query", "repetition", "time (in ms)",
                          "max ram (MB)", "max disk (MB)"])
        for r in ordered_rows:
            ram_mb = f"{r.peak_rss / (1024 * 1024):.0f}" if r.peak_rss is not None else ""
            disk_mb = f"{r.peak_disk / (1024 * 1024):.0f}" if r.peak_disk is not None else ""
            writer.writerow([r.dbname, r.engine, r.queryclass, r.label, r.repetition or "", r.value,
                             ram_mb, disk_mb])

    # Same rows in the same order as time.csv, so the two join 1:1; rows/sha256
    # are blank for whatever produced no output (TIMEOUT/ERROR/OOM/...).
    with open(run_dir / "result.csv", "w", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["database", "engine", "query class", "query", "repetition", "rows", "sha256"])
        for r in ordered_rows:
            writer.writerow([r.dbname, r.engine, r.queryclass, r.label, r.repetition or "",
                             "" if r.n_rows is None else r.n_rows, r.sha or ""])


def query_outcomes() -> list[str]:
    """Per query run so far (graph, engine, class, label): the value of its
    failed repetition, or "" if every repetition produced output."""
    outcomes: dict[tuple[str, str, str, str], str] = {}
    for r in ROWS:
        key = (r.dbname, r.engine, r.queryclass, r.label)
        failed = r.value if r.value in NO_OUTPUT_VALUES else ""
        outcomes[key] = outcomes.get(key, "") or failed
    return list(outcomes.values())


# databases.csv columns after "database", and the SQL counting each in dbs/<graph>.sqlite
DATABASE_COUNTS = {
    "nodes": "SELECT count(*) FROM nodes",
    "genomes": "SELECT count(*) FROM color_names",
    "colourings": "SELECT count(*) FROM colors_by_line",
    "annotations": "SELECT count(*) FROM annotations",
    "sequences (bp)": "SELECT coalesce(sum(length(sequence)), 0) FROM sequences",
}


def database_sizes(dbname: str) -> list[str]:
    """The DATABASE_COUNTS of dbs/<graph>.sqlite, then the bytes of dbs/<graph>_csv/
    but colors.csv; blank if unreadable."""
    path = DBDIR / f"{dbname}.sqlite"
    try:
        with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as con:
            counts = [str(con.execute(sql).fetchone()[0]) for sql in DATABASE_COUNTS.values()]
    except sqlite3.Error as exc:
        print(yellow(f"! databases.csv: could not count the contents of {dbname}: {exc}"))
        counts = [""] * len(DATABASE_COUNTS)
    csv_files = [p for p in (DBDIR / f"{dbname}_csv").glob("*.csv") if p.name != "colors.csv"]
    if not csv_files:
        print(yellow(f"! databases.csv: no CSV export of {dbname} in {DBDIR}{os.sep}"))
    return counts + [str(sum(p.stat().st_size for p in csv_files)) if csv_files else ""]


def write_databases_csv(run_dir: Path, graphs: list[str]) -> None:
    """databases.csv: the contents and CSV size of each selected graph."""
    with open(run_dir / "databases.csv", "w", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["database", *DATABASE_COUNTS, "csv size (bytes)"])
        for dbname in graphs:
            writer.writerow([dbname, *database_sizes(dbname)])


def commit_run_dir(run_dir: Path, interrupted: bool = False) -> bool:
    """Commits the run directory in the results worktree, naming it as the
    commit's only pathspec so that nothing else there is swept in. Results
    already on disk are never lost to a git failure, only reported."""
    worktree = run_dir.parent
    if not _is_results_worktree(worktree):
        print(yellow(f"! results not committed: {worktree}{os.sep} is not a "
                      f"{RESULTS_BRANCH} worktree"))
        return False
    added = _git("-C", str(worktree), "add", "-f", "--", run_dir.name)
    if added is None or added.returncode != 0:
        detail = _git_failure(added) if added is not None else "git could not be run"
        print(yellow(f"! results not committed: {detail}"))
        return False
    message = (f"benchmark results {run_dir.name} (autocommit"
               + (", interrupted)" if interrupted else ")"))
    committed = _git("-C", str(worktree), "commit", "-m", message, "--", run_dir.name)
    if committed is None or committed.returncode != 0:
        detail = _git_failure(committed) if committed is not None else "git could not be run"
        print(yellow(f"! results not committed: {detail}"))
        return False
    revision = _git("-C", str(worktree), "rev-parse", "--short", "HEAD")
    commit = revision.stdout.strip() if revision is not None else ""
    print(green(bold(f"✓ Results committed as {commit or '(unknown)'} on {RESULTS_BRANCH}")))
    return True


def push_run_dir(run_dir: Path) -> None:
    """Publishes RESULTS_BRANCH. Being an orphan branch, it carries only
    results commits -- no code commit is published with them. Never forced,
    and never interactive: a credential git would have to ask for fails here
    instead of hanging a finished run."""
    worktree = run_dir.parent
    origin = _git("-C", str(worktree), "remote", "get-url", "origin")
    if origin is None or origin.returncode != 0:
        print(dim("! results not pushed: no 'origin' remote"))
        return
    pushed = _git("-C", str(worktree), "push", "-u", "origin", RESULTS_BRANCH,
                  timeout=PUSH_TIMEOUT_S)
    if pushed is None:
        print(yellow(f"! results not pushed: git push failed or exceeded {PUSH_TIMEOUT_S}s"))
        return
    if pushed.returncode != 0:
        print(yellow(f"! results not pushed: {_git_failure(pushed)}"))
        return
    created = " (branch created)" if "new branch" in pushed.stderr else ""
    print(green(bold(f"✓ Results pushed to origin/{RESULTS_BRANCH}{created}")))


INTERRUPTED_SUFFIX = "_interrupted"
CRASHED_SUFFIX = "_crash"


def mark_run_dir(run_dir: Path, suffix: str) -> Path:
    """Renames a run directory to record that it ended early, so a partial
    run is recognisable in the results branch without opening its
    environment.log. Returns where it now is."""
    marked = run_dir.with_name(run_dir.name + suffix)
    try:
        run_dir.rename(marked)
    except OSError as exc:
        print(yellow(f"! could not rename {run_dir.name}: {exc}"))
        return run_dir
    return marked


def ask_interrupted(can_commit: bool) -> str:
    """What to do with a run that was stopped: "commit", "keep" or "delete".
    Keeping, and committing where the run could have committed at all, is the
    default: the experiments that did finish are already in the CSVs. Never
    blocks -- with no terminal to answer (a batch job, nohup, a scheduler
    killing the run at its walltime) it takes the default rather than waiting
    for input that cannot come."""
    default = "commit" if can_commit else "keep"
    choices = ([("1", "commit", "keep and commit"), ("2", "keep", "keep, don't commit"),
                ("3", "delete", "delete")] if can_commit
               else [("1", "keep", "keep"), ("2", "delete", "delete")])
    if not sys.stdin.isatty():
        print(dim(f"  no terminal to ask on, so: {dict((v, l) for _, v, l in choices)[default]}"))
        return default
    print()
    for token, value, label in choices:
        print(f"  {token}) {label}" + (dim("   [default]") if value == default else ""))
    for _ in range(3):
        try:
            answer = input(bold("What should happen to this run? [1] ")).strip()
        except (KeyboardInterrupt, EOFError):
            print()
            return default
        if not answer:
            return default
        for token, value, _label in choices:
            if answer == token:
                return value
        print(yellow(f"! not one of {', '.join(t for t, _, _ in choices)}"))
    return default


def finish_interrupted(run_dir: Path, can_commit: bool) -> None:
    """Marks a stopped run's directory with INTERRUPTED_SUFFIX, then keeps,
    commits or deletes it as chosen. The suffix is on the directory name so
    that a partial run is recognisable in the results branch without opening
    its environment.log."""
    marked = mark_run_dir(run_dir, INTERRUPTED_SUFFIX)
    choice = ask_interrupted(can_commit)
    if choice == "delete":
        shutil.rmtree(marked, ignore_errors=True)
        print(dim(f"  deleted {marked.name}{os.sep}"))
        return
    print_run_dir(marked)
    if choice == "commit" and commit_run_dir(marked, interrupted=True):
        push_run_dir(marked)


# --- main --------------------------------------------------------------------

def _sigterm_as_interrupt(signum: int, frame: FrameType | None) -> NoReturn:
    """Makes `kill` unwind like Ctrl-C, so a terminated run still records
    that it was killed and still clears its scratch directory."""
    raise KeyboardInterrupt


def main() -> None:
    global QUERY_DIR, SCRATCH_DIR, TIMEOUT_S, ERRLOG, SELECTED_ENGINES, MAX_RAM_BYTES, MAX_DISK_BYTES, REPEAT
    global EVICTION, ENV_LOG
    (TIMEOUT_S, run_dir, QUERY_DIR, SCRATCH_DIR, faster, select,
     no_commit, scratch_results, MAX_RAM_BYTES, MAX_DISK_BYTES, REPEAT, evict) = parse_cli(sys.argv)

    specs = discover_queries()
    classes = sorted({s.queryclass for s in specs})
    all_graphs = discover_graphs()
    graphs = all_graphs

    if select:
        graphs = interactive_select("Select databases (graphs) to run", all_graphs)
        classes = interactive_select("Select query classes to run", classes)
        SELECTED_ENGINES = set(interactive_select("Select engines to run", list(ALL_ENGINES)))
        specs = [s for s in specs if s.queryclass in classes]

    # Fail fast: read every class's shared params file once, up front, before
    # touching any graph -- a missing/malformed <output> declaration aborts
    # immediately rather than after hours of a partial run.
    class_params: dict[str, Path] = {}
    for queryclass in classes:
        params_path = next(s.params for s in specs if s.queryclass == queryclass)
        class_params[queryclass] = params_path
        PLACEHOLDERS[queryclass] = read_placeholders(params_path)
        OUTPUT_TYPES[queryclass] = read_output_types(params_path)
        FASTER_MONOTONIC[queryclass] = read_faster_monotonic(params_path)
        # DIGEST_EXCLUDE[queryclass] = read_digest_exclude(params_path)  # <digest-exclude>, disabled

    for queryclass in classes:
        if not PLACEHOLDERS[queryclass]:
            continue
        params_path = class_params[queryclass]
        rows = read_data_rows(params_path)
        unusable = [name for name in dict.fromkeys(f[0] for f in rows)
                    if name not in all_graphs]
        want = len(PLACEHOLDERS[queryclass]) + 1
        misshapen = [(i, len(f)) for i, f in enumerate(rows, 1) if len(f) != want]
        if unusable:
            print(yellow(f"! {params_path.name} names graphs not in {DBDIR}{os.sep}: "
                          f"{', '.join(unusable)}"))
        for i, n in misshapen:
            print(yellow(f"! {params_path.name} row {i} carries {n} "
                          f"field{'s' if n != 1 else ''}, expected {want} "
                          f"(graph, {', '.join(PLACEHOLDERS[queryclass])})"))
        if unusable or misshapen:
            print(dim("  (those rows will not run)"))
            print()

    choose_eviction(evict)
    n_mismatches = 0
    started = time.time()
    if not scratch_results:
        ensure_results_worktree(run_dir.parent)
    try:
        run_dir.mkdir(parents=True)
    except FileExistsError:
        sys.exit(f"benchmark.py: {run_dir} already exists -- another run started in "
                 "the same second; its scratch files and CSVs would be overwritten")
    SCRATCH_DIR.mkdir(parents=True, exist_ok=True)
    env_log = ENV_LOG = run_dir / "environment.log"
    engines = [e for e in ALL_ENGINES if e in SELECTED_ENGINES]
    dirty = write_environment_log(
        env_log,
        [("started", time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(started))),
         ("command", shlex.join(sys.argv)),
         ("cwd", str(Path.cwd())),
         ("timeout", f"{TIMEOUT_S * 1000:.0f} ms"),
         ("--repeat", str(REPEAT)),
         ("cache eviction", EVICTION_NOTE),
         ("db dir", str(DBDIR.resolve())),
         ("queries dir", str(QUERIESDIR.resolve())),
         ("run dir", str(run_dir.resolve())),
         ("--faster", "on" if faster else "off"),
         ("--select", "on (sets below are what it chose)" if select else "off"),
         ("--no-commit", "on" if no_commit else "off"),
         ("--results-dir", str(run_dir.parent) if scratch_results else "off"),
         ("--max-ram-mb", f"{MAX_RAM_BYTES // (1024 * 1024)}" if MAX_RAM_BYTES else "unlimited"),
         ("--max-disk-mb", f"{MAX_DISK_BYTES // (1024 * 1024)}" if MAX_DISK_BYTES else "unlimited"),
         ("graphs", ", ".join(graphs) or "(none)"),
         ("classes", ", ".join(classes) or "(none)"),
         ("engines", ", ".join(engines) or "(none)")],
        python=PYTHON, repo=HERE, db_dir=DBDIR, graphs=graphs, pip_path=run_dir / "pip.log",
        neo4j_settings=(f"heap={NEO4J_HEAP}   pagecache={NEO4J_PAGECACHE}   "
                        f"dbms.memory.transaction.total.max={NEO4J_TRANSACTIONS_MAX}   "
                        f"db.transaction.timeout={TIMEOUT_S + NEO4J_TIMEOUT_MARGIN_S:.0f}s   read-only   "
                        "(one server per graph, restarted before each query class, untimed;"
                        " query caches cleared before each run)"))
    if dirty:
        print(yellow(bold(f"⚠ Not known to be reproducible: {format_dirty(dirty)}.")))
        for line in dirty_file_lines(dirty):
            print(dim(line))
        print()
    signal.signal(signal.SIGTERM, _sigterm_as_interrupt)
    try:
        with open(run_dir / "errors.log", "w") as errlog:
            ERRLOG = errlog
            for dbname in graphs:
                class_combos: dict[str, list[tuple[str, ...]]] = {}
                for queryclass in classes:
                    combos = combos_for_class(class_params[queryclass], PLACEHOLDERS[queryclass], dbname)
                    class_combos[queryclass] = (ordered_combos_for_faster(combos)
                                                if faster and FASTER_MONOTONIC[queryclass]
                                                else sorted(combos))
                sections: Sections = {}
                for engine in engines:
                    run_engine_block(dbname, engine, specs, class_combos, faster, sections)
                print()
                for queryclass, combos in class_combos.items():
                    for combo in combos:
                        if print_section(dbname, queryclass, combo, sections.get((queryclass, combo), [])):
                            n_mismatches += 1
    except KeyboardInterrupt:
        shutil.rmtree(SCRATCH_DIR, ignore_errors=True)
        append_interrupted(env_log, started, len(query_outcomes()), "interrupted (Ctrl-C or SIGTERM)")
        write_result_csvs(run_dir)
        write_databases_csv(run_dir, graphs)
        print(yellow(bold(f"\n⚠ Interrupted after {len(query_outcomes())} experiments; "
                           "their timings are recorded.")))
        finish_interrupted(run_dir, can_commit=not scratch_results and not no_commit)
        sys.exit(130)
    except Exception as exc:
        shutil.rmtree(SCRATCH_DIR, ignore_errors=True)
        append_interrupted(env_log, started, len(query_outcomes()), f"{type(exc).__name__}: {exc}")
        write_result_csvs(run_dir)
        write_databases_csv(run_dir, graphs)
        # No question asked: a crash is a bug to look at, not a decision, so
        # the directory stays put, uncommitted, with what it had recorded.
        marked = mark_run_dir(run_dir, CRASHED_SUFFIX)
        print(yellow(bold(f"\n⚠ Crashed after {len(query_outcomes())} experiments; their timings "
                           f"are in {marked}{os.sep}")))
        raise
    finally:
        shutil.rmtree(SCRATCH_DIR, ignore_errors=True)

    write_result_csvs(run_dir)
    write_databases_csv(run_dir, graphs)

    if MISMATCH_LOG_BLOCKS:
        with open(run_dir / "mismatches.log", "w") as f:
            f.write("\n".join(MISMATCH_LOG_BLOCKS))

    if n_mismatches:
        verb, noun = ("has", "section") if n_mismatches == 1 else ("have", "sections")
        print(red(bold(f"⚠ {n_mismatches} {noun} {verb} mismatched output across engines "
                        f"(see {run_dir / 'mismatches.log'}).")))
    else:
        print(green(bold("✓ All comparable outputs matched across engines.")))

    # Whether the engines agreed and whether they all ran are different facts:
    # a run where an engine never produced a number would otherwise read like
    # a clean pass.
    outcomes = query_outcomes()
    no_output = {v: outcomes.count(v) for v in NO_OUTPUT_VALUES}
    n_missing = sum(no_output.values())
    if n_missing:
        detail = ", ".join(f"{n} {v}" for v, n in no_output.items() if n)
        print(yellow(bold(f"⚠ {len(outcomes) - n_missing} of {len(outcomes)} experiments produced "
                           f"output ({detail}).")))
    else:
        print(green(bold(f"✓ All {len(outcomes)} experiments produced output.")))
    if dirty:
        print(yellow(bold(f"⚠ Not known to be reproducible: {format_dirty(dirty)}.")))
    append_completion(env_log, started, len(outcomes), n_mismatches, no_output)
    print_run_dir(run_dir)
    if scratch_results:
        print(dim("(not committed: --results-dir is a throwaway run)"))
    elif not no_commit and commit_run_dir(run_dir):
        push_run_dir(run_dir)


if __name__ == "__main__":
    main()
