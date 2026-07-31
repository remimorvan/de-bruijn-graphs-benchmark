#!/usr/bin/env python3
"""
Runs all .sql and .py queries against SQLite, DuckDB, and vizitig (twice:
disk-backed and in-memory).

Usage: benchmark.py timeout_ms [db_dir] [output_dir] [queries_dir] [--faster] [--select]
  timeout_ms:  per-query timeout in milliseconds. Mandatory. Queries
               exceeding it get the value TIMEOUT.
  db_dir:      directory holding the exported databases (default "dbs").
               Graphs are discovered from <db_dir>/*.sqlite; each graph's
               DuckDB export is <db_dir>/<graph>.duckdb.
  output_dir:  directory to write results into (default "results"; created if
               missing). No redirection needed -- see "Output" below.
  queries_dir: directory holding the query files (default "queries"), one
               subdirectory per query class, as described below.
  --faster:    optional flag (may appear anywhere in the arguments). Off by
               default. See "Skipping ahead" below.
  --select:    optional flag (may appear anywhere in the arguments). Off by
               default. Before running anything, interactively prompts (via
               a terminal checkbox menu) for which databases (graphs), which
               query classes, and which engines to run, and restricts the
               run to that subset -- e.g. to re-run just one query class on
               one engine against one graph after fixing a bug, without
               waiting on the rest. Requires a terminal (falls back to a
               plain numbered prompt if stdin/stdout isn't a TTY).

All four engines (sqlite3, duckdb, vizitig, vizitig_ram) always run, unless
narrowed down interactively with --select. SQL
queries (.sql / .sql.sh) run on sqlite3 (<db_dir>/<graph>.sqlite) and duckdb
(<db_dir>/<graph>.duckdb, opened -readonly). Python queries (.py, using
vizitig + networkx) run on both "vizitig" and "vizitig_ram", as
`venv/bin/python <query.py> <graph> <params...>` with PYTHONPATH set to the
repo root and GRAPH_BACKEND set to "disk"/"ram" respectively -- the exact
same script and args both times. Query files load their graph via
graph_backend.get_graph() (not vizitig.info.get_graph() directly), which
reads GRAPH_BACKEND to decide whether to hand back the graph vizitig gives it
as-is (backed by SQLite on disk, via networkdisk) or G.copy_to_networkx()
(the same graph copied into a plain in-memory networkx graph first) -- so
comparing the two costs nothing in code duplication: every .py query file is
written once.

Within one query class (directory), every query file is compared against
every other -- e.g. bounded_reachability_recursive.sql, bounded_reachability_joins.sql.sh
and bounded_reachability_shortestpath.py all answer "nodes reachable from
SOURCE within MAXDIST", so for a given (graph, SOURCE, MAXDIST) they form one
group: a "section". As soon as every query/engine combination for a section
has run, that section is printed to stdout -- one query class + parameter
combination at a time, not batched until the whole benchmark finishes -- with
engines ranked fastest to slowest, and flagged if they disagree on the result.
No query file needs to sort its own output or use ORDER BY: sorting is done
once, centrally, in post-processing (see "Output" below) -- a query's own
sort algorithm would otherwise become part of its measured time.

Output: <output_dir> contains
  - time.csv:  header "database,engine,query class,query,time (in ms)". The
               query class is the query's directory. A query an engine cannot
               run (lock, rejected SQL, missing db file, python error) gets
               the value ERROR; TIMEOUT if it exceeds timeout_ms; SKIPPED if
               --faster gave up on it (see below).
  - errors.log: for every ERROR row, the engine's full error message, verbatim
               (a sidecar log, keeping time.csv itself just numbers/statuses).
  - mismatches.log: for every section where the engines' outputs didn't all
               match, each engine's row count and content digest.
  - outputs/:  for every SUCCESSFUL experiment, its query output as CSV, at
               outputs/<queryclass>/<params>/<query>__<database>__<engine>.csv
               -- one directory per (query class, parameter instance), shared
               by every query variant/database/engine for that combination,
               so neither the class nor the params need repeating in the
               filename (the <params> directory level is omitted entirely for
               a non-parametric class, e.g. outputs/tips/<query>__<database>__<engine>.csv).
               Each file is one row per line, sorted for a deterministic order
               -- normalized the same way across all engines (SQL
               queries are re-run internally with `.headers off` / `.mode
               csv`; a .py query's own printed lines -- bare scalars or an
               already-printed tuple -- are parsed and re-encoded through
               Python's csv module), so the files for the same query are
               directly comparable/diffable across engines. TIMEOUT/ERROR/
               SKIPPED experiments write no file here. Capturing this doesn't
               add measurable overhead to the recorded time: the timed
               subprocess call writes its output straight to a temp file
               (OS-level redirection, like shell `>`, with no Python-side
               buffering/decoding); only after timing stops is that file read
               back, sorted/normalized, and moved into place. Sorting uses
               each column's declared type (see below): numeric columns sort
               as integers, not as text.

Every query class has exactly one shared "<queryclass>.params" file (even if
it takes no parameters -- e.g. tips/tips.params). It declares:
  - The query's output shape, via a mandatory header comment:
        # <output>      node:int       dist:int
    one "name:int" or "name:str" token per output column, in order. This is
    what drives numeric-vs-text sorting in post-processing. Missing/malformed
    declarations abort the whole run immediately (before anything executes),
    rather than misbehaving silently partway through.
  - Optionally, columns exempt from the cross-engine mismatch digest, via a
    header comment naming them (by the names declared in <output>):
        # <digest-exclude>      path
    For most columns, differing content between engines/query variants means
    a real bug -- that's the whole point of the mismatch check. But some
    columns are legitimately non-unique: a *shortest* path's length is unique
    even when the path achieving it isn't, so two equally correct answers can
    differ there. Excluded columns are still sorted and saved to outputs/
    normally; they're just left out of the digest used for mismatch
    detection. Absent for a class (the default), every column participates in
    the digest, exactly as before this existed.
  - Placeholders, if the class is parametric, via a header comment naming
    them in order:
        # <dbname>      <SOURCE>      <MAXDIST>
    and one data row per (graph, parameter instance):
        <dbname>  <VALUE_FOR_FIRST_PLACEHOLDER>  <VALUE_FOR_SECOND_PLACEHOLDER> ...
    Placeholders are substituted into `.sql` files as <PLACEHOLDER> tokens, or
    passed positionally as argv to `.py` / `.sql.sh` generator files. Every
    query file in the class is run with every row that matches the current
    graph -- they don't need matching placeholder *names*, since the file is
    now shared, but they are expected to agree on the output shape declared
    above.

A params value may be a comma-separated union of single values and/or numeric
ranges "start:stop:step" (step optional, default 1; both ends inclusive), e.g.
    1:20:1,20:30:2,30:50:5
expands to 1..20, then 22 24 26 28 30, then 35 40 45 50 (overlaps deduped).
Every field is expanded and the Cartesian product across fields is run.

Skipping ahead (--faster): only applies to classes whose params file opts in
with a header comment line containing <faster-monotonic>, asserting that
whichever placeholder is declared LAST in the <dbname> header line (e.g.
MAXDIST in "<dbname> <SOURCE> <MAXDIST>") is a genuine cost knob -- a larger
value can only make the query at least as expensive. This can't be validated
from the values themselves (e.g. a colour name or an unrelated node id has no
such ordering), so it's an explicit, opt-in claim the class's author makes,
not an inferred one -- classes that don't declare it always run every combo
under --faster exactly as if the flag were off for them, even if a combo
times out. Reordering an opted-in class's header changes which field this
claim applies to, so keep the intended field declared last.

For an opted-in class, combos are grouped by every field except the last
(e.g. by SOURCE) and, within a group, tried in ascending order of the last
field; once a (query, engine) times out, every larger value in the same
group is reported as SKIPPED for that (query, engine) instead of being run
(other engines, and other groups such as a different SOURCE, are
unaffected). Off by default (both the flag itself, and per-class opt-in), in
which case combos run in an arbitrary but deterministic order and nothing is
ever skipped.
"""

import ast
import csv
import hashlib
import io
import itertools
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent            # repo root (this file's own dir)
PYTHON = HERE / "venv" / "bin" / "python"          # venv with vizitig + networkx
PY_ENGINE = "vizitig"                              # .py queries, on the vizitig graph as-is (disk-backed)
PY_ENGINE_RAM = "vizitig_ram"                      # same .py queries, on G.copy_to_networkx() (in RAM)
# engine label -> value of the GRAPH_BACKEND env var graph_backend.get_graph() reads
PY_ENGINES = {PY_ENGINE: "disk", PY_ENGINE_RAM: "ram"}
ENGINE_RANK = {"sqlite3": 1, "duckdb": 2, PY_ENGINE: 3, PY_ENGINE_RAM: 4}
ALL_ENGINES = ("sqlite3", "duckdb", PY_ENGINE, PY_ENGINE_RAM)

# Engines allowed to run this session -- all four unless --select narrows it
# down interactively in main(). Checked by run_sql/run_py/run_generator.
SELECTED_ENGINES: set[str] = set(ALL_ENGINES)

# Configuration resolved once in main() from the CLI (relative to the caller's
# current working directory, not this script's location) and read thereafter
# by the discovery/execution functions below.
DBDIR: Path
QUERIESDIR: Path
OUTPUTS_DIR: Path
TIMEOUT_S: float
ERRLOG = None  # file handle, open for the duration of main()

# Per-class metadata, populated once in main() before any graph runs (see
# "fail fast" in main()) and read thereafter -- same "resolve once" pattern.
PLACEHOLDERS: dict[str, list[str]] = {}
OUTPUT_TYPES: dict[str, list[str]] = {}
FASTER_MONOTONIC: dict[str, bool] = {}
DIGEST_EXCLUDE: dict[str, set[int]] = {}


def parse_cli(argv):
    faster = "--faster" in argv
    select = "--select" in argv
    argv = [a for a in argv if a not in ("--faster", "--select")]
    if len(argv) < 2:
        print(f"Usage: {argv[0]} timeout_ms [db_dir] [output_dir] [queries_dir] [--faster] [--select]", file=sys.stderr)
        sys.exit(2)
    try:
        timeout_ms = int(argv[1])
    except ValueError:
        print(f"benchmark.py: timeout_ms must be an integer, got '{argv[1]}'", file=sys.stderr)
        sys.exit(2)
    db_dir = Path(argv[2]) if len(argv) > 2 else Path("dbs")
    output_dir = Path(argv[3]) if len(argv) > 3 else Path("results")
    queries_dir = Path(argv[4]) if len(argv) > 4 else Path("queries")
    outputs_dir = output_dir / "outputs"
    outputs_dir.mkdir(parents=True, exist_ok=True)
    return timeout_ms / 1000, db_dir, output_dir, outputs_dir, queries_dir, faster, select


# --- interactive selection (--select) ---------------------------------------

def _curses_checkbox_menu(stdscr, title: str, items: list[str]) -> list[str]:
    """Checkbox menu, laid out as a grid (wrapping into as many columns as
    the terminal width allows): arrows/hjkl move the cursor, space toggles
    the current item, 'a' toggles all, enter confirms. Starts with
    everything selected, so hitting enter immediately is equivalent to not
    using --select at all."""
    import curses

    curses.curs_set(0)
    # curses.wrapper() enables color mode (a bare `try: start_color()` around
    # every call), which otherwise makes curses paint the whole screen with
    # an explicit black background instead of leaving the terminal's actual
    # background alone. use_default_colors() maps -1 to "whatever the
    # terminal already has", fixing that.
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
    """Whitespace-separated tokens after `marker` on the first comment line
    where `marker` is the *first* token (not just "appears somewhere in the
    line") -- so prose elsewhere in the file that happens to mention the
    marker (e.g. explaining what a class's <digest-exclude> line does) can't
    be mistaken for the declaration itself. Returns None if no such line
    exists."""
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
    """Header comment line containing <output> declares the query's result
    column types (e.g. "node:int  dist:int"), used to sort output rows
    numerically where declared int instead of as plain text. Mandatory for
    every class -- raises if missing or malformed, so a misconfigured class
    is caught immediately rather than misbehaving silently."""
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


def read_output_names(params_path: Path) -> list[str]:
    """Header comment line containing <output> also declares each column's
    name (the part before the colon) -- used only to resolve <digest-exclude>
    column references by name; sorting/typing still goes purely by position
    (see read_output_types)."""
    tokens = read_header_tokens(params_path, "<output>") or []
    return [tok.partition(":")[0] for tok in tokens]


def read_digest_exclude(params_path: Path) -> set[int]:
    """Header comment line containing <digest-exclude> names output columns
    (by name, as declared in <output>) that may legitimately differ in exact
    content across engines/query variants -- e.g. one of several equally
    valid shortest paths. Returns the set of column *indices* to exclude from
    the cross-engine digest (see normalize_and_write); absent for a class,
    returns an empty set, so every column participates -- today's behaviour,
    unchanged, for every class that doesn't use this."""
    names = read_output_names(params_path)
    excluded = read_header_tokens(params_path, "<digest-exclude>") or []
    indices = set()
    for name in excluded:
        if name not in names:
            raise ValueError(f"{params_path}: <digest-exclude> names unknown output column '{name}'")
        indices.add(names.index(name))
    return indices


def read_faster_monotonic(params_path: Path) -> bool:
    """Whether this class opts in to --faster's skip-ahead grouping: a header
    line starting with "# <faster-monotonic>" asserts that the class's last
    declared placeholder is a genuine cost knob (larger => at least as
    expensive). Without it, --faster runs every combo for this class exactly
    as if the flag were off -- see the "Skipping ahead" section above. Uses
    read_header_tokens (marker-must-be-first-token) rather than a bare
    substring search, so prose elsewhere in the file explaining *why* a class
    doesn't opt in (which necessarily mentions "<faster-monotonic>") can't
    accidentally opt it in."""
    return read_header_tokens(params_path, "<faster-monotonic>") is not None


def read_matching_rows(params_path: Path, dbname: str) -> list[list[str]]:
    """Raw parameter fields (unexpanded) for each row whose first field is dbname."""
    pattern = re.compile(r"^" + re.escape(dbname) + r"\s")
    rows = []
    for line in params_path.read_text().splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if pattern.match(line):
            rows.append(line.split()[1:])
    return rows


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
    ranges. Returns the expanded values, deduped preserving first-seen order."""
    out = []
    for item in field.split(","):
        if ":" in item:
            parts = item.split(":")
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
    qtype: str  # 'sql' | 'generator' | 'py'
    params: Path  # one shared file per class: <queryclass>/<queryclass>.params


def classify(path: Path) -> QuerySpec:
    name = path.name
    if name.endswith(".sql.sh"):
        base, qtype = path.with_name(name[: -len(".sql.sh")]), "generator"
    elif name.endswith(".py"):
        base, qtype = path.with_name(name[: -len(".py")]), "py"
    else:
        base, qtype = path.with_name(name[: -len(".sql")]), "sql"
    queryclass = path.parent.name
    return QuerySpec(
        path=path,
        queryclass=queryclass,
        queryname=base.name,
        qtype=qtype,
        params=path.parent / f"{queryclass}.params",
    )


def discover_queries() -> list[QuerySpec]:
    files = (
        sorted(QUERIESDIR.glob("*/*.sql"))
        + sorted(QUERIESDIR.glob("*/*.sql.sh"))
        + sorted(QUERIESDIR.glob("*/*.py"))
    )
    return [classify(p) for p in files]


def discover_graphs() -> list[str]:
    return sorted(p.name[: -len(".sqlite")] for p in DBDIR.glob("*.sqlite"))


def combos_for_class(params_path: Path, placeholders: list[str], dbname: str) -> list[tuple[str, ...]]:
    """The parameter-value tuples every query file in this class should run
    with for this graph -- a single empty tuple if the class takes no
    parameters, else every matching row's expanded (ranges/unions) Cartesian
    product, deduped (a shared file could have overlapping rows)."""
    if not placeholders:
        return [()]
    combos = []
    for rawvals in read_matching_rows(params_path, dbname):
        expanded = [expand_field(f) for f in rawvals]
        combos.extend(itertools.product(*expanded))
    return list(dict.fromkeys(combos))


def to_int_safe(field: str):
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

# One row per (database, engine, query class, queryname, label, value, n_rows,
# digest). `queryname` is the bare query name (e.g. "bounded_reachability");
# `label` additionally carries the parameter values (e.g.
# "bounded_reachability[0,10]") and is what appears in time.csv / output
# filenames. n_rows/digest are set only for successful ("ok") experiments.
ROWS: list[tuple] = []


def emit(dbname, engine, queryclass, queryname, label, value, n_rows=None, digest=None):
    ROWS.append((dbname, engine, queryclass, queryname, label, value, n_rows, digest))


def log_error(dbname, engine, queryclass, label, stderr_text=None, note=None):
    lines = [f"===== ERROR | {dbname} | {engine} | {queryclass} | {label} ====="]
    if note:
        lines.append(note)
    if stderr_text:
        lines.append(stderr_text.rstrip("\n"))
    elif not note:
        lines.append("(no stderr captured; process likely killed, e.g. OOM/OS)")
    lines.append("")
    ERRLOG.write("\n".join(lines) + "\n")
    # Explicit flush: regular files are block-buffered, so without this an
    # error logged mid-run would sit in Python's buffer -- invisible to
    # anyone reading errors.log while the benchmark is still running --
    # until the file is closed at process exit. Same reasoning as stdout's
    # explicit flush in print_section.
    ERRLOG.flush()


# SQL sent to sqlite3/duckdb: disables the header row and switches to real
# CSV, one row per line -- verified identical between the two engines
# (comma/quote escaping, numbers, and -- unlike ".mode quote", which SQL-quotes
# based on the column's declared type -- also identical for a VARCHAR column
# holding an integer-looking string vs. a native INT column, since CSV mode
# doesn't quote unless a value needs CSV escaping). One known gap: NULL renders
# as an empty field in sqlite3's CSV mode but as the literal text "NULL" in
# duckdb's; to_int_safe() below tolerates this without aborting the run.
SQL_CSV_PREFIX = ".headers off\n.mode csv\n"


def result_path(queryclass: str, combo: tuple[str, ...], queryname: str, dbname: str, engine: str) -> Path:
    """One directory per (query class, parameter instance) under OUTPUTS_DIR
    -- e.g. outputs/bounded_reachability/0,10/ -- shared by every query
    variant, database and engine run for that (class, params) combination;
    the class and params therefore don't need to be repeated in the filename,
    which only has to disambiguate those three."""
    dirpath = OUTPUTS_DIR / queryclass
    if combo:
        dirpath = dirpath / ",".join(combo).replace("/", "_")
    return dirpath / f"{queryname}__{dbname}__{engine}.csv"


def py_line_to_csv_row(line: str) -> str:
    """A .py query prints either a bare scalar per line (most scripts) or an
    already-parenthesized tuple (reachability_twoends.py's `print((s, t))`).
    ast.literal_eval parses either safely; re-encoding through csv.writer gives
    proper CSV escaping/quoting, matching the SQL side's real CSV output."""
    line = line.strip()
    try:
        value = ast.literal_eval(line) if line.startswith("(") else line
    except (ValueError, SyntaxError):
        value = line
    row = value if isinstance(value, tuple) else (value,)
    buf = io.StringIO()
    csv.writer(buf, lineterminator="").writerow(row)
    return buf.getvalue()


def row_sort_key(row: str, output_types: list[str]):
    """A strict refinement of "sort by everything" -- the declared-type
    prefix (numeric where declared int, via to_int_safe) followed by any
    undeclared trailing fields raw. Never drops information from the key:
    if it did, rows tying on the declared columns would fall back to input
    order, which differs between engines and would reintroduce false
    mismatches (two engines producing the same rows in a different order)."""
    fields = next(csv.reader([row]))
    typed = tuple(to_int_safe(f) if t == "int" else (0, f) for f, t in zip(fields, output_types))
    return typed + tuple(fields[len(output_types):])


def digest_row(row: str, exclude: set[int]) -> str:
    """`row` with any <digest-exclude>d columns dropped, re-encoded through
    csv.writer for consistent quoting -- used only to build the cross-engine
    comparison digest below, never the saved file (which always keeps every
    column). A no-op (returns row unchanged) when nothing is excluded, which
    is every class that doesn't declare <digest-exclude>."""
    if not exclude:
        return row
    fields = next(csv.reader([row]))
    kept = [f for i, f in enumerate(fields) if i not in exclude]
    buf = io.StringIO()
    csv.writer(buf, lineterminator="").writerow(kept)
    return buf.getvalue()


def normalize_and_write(text: str, out_path: Path, py: bool, queryclass: str):
    """One CSV row per output line, sorted for a deterministic, engine-
    independent order using the class's declared <output> column types
    (numeric where declared int) -- queries themselves need not sort or use
    ORDER BY just to be comparable across engines. Blank lines are dropped, so
    "no rows" is an empty file everywhere. SQL output (py=False) is already
    real CSV (via SQL_CSV_PREFIX) and passed through as-is; .py output
    (py=True) is converted by py_line_to_csv_row. Returns (n_rows, digest) --
    digest is a sha256 used to check that different engines produced
    equivalent output for the same query, computed over every column *except*
    any named in <digest-exclude> (see the module docstring) -- the saved
    file itself always keeps every column, regardless. Computed here
    (untimed, alongside the sort) so it costs nothing against the recorded
    time."""
    output_types = OUTPUT_TYPES[queryclass]
    exclude = DIGEST_EXCLUDE[queryclass]
    rows = [line for line in text.splitlines() if line.strip()]
    if py:
        rows = [py_line_to_csv_row(line) for line in rows]
    rows.sort(key=lambda r: row_sort_key(r, output_types))
    content = "\n".join(rows) + ("\n" if rows else "")
    out_path.write_text(content)
    digest_rows = [digest_row(r, exclude) for r in rows] if exclude else rows
    digest_content = "\n".join(digest_rows) + ("\n" if digest_rows else "")
    return len(rows), hashlib.sha256(digest_content.encode()).hexdigest()


def save_result(kind: str, raw_path: Path, out_path: Path, py: bool, queryclass: str):
    """If the experiment succeeded, post-processes (untimed) the raw captured
    output into a sorted, normalized CSV at out_path, returning (n_rows,
    digest). Either way, removes the raw temp file. Returns (None, None) when
    there's nothing to save (TIMEOUT/ERROR/SKIPPED)."""
    try:
        if kind == "ok":
            text = raw_path.read_text() if raw_path.exists() else ""
            return normalize_and_write(text, out_path, py, queryclass)
        return None, None
    finally:
        raw_path.unlink(missing_ok=True)


def execute(cmd: list[str], input_text: str | None, raw_out_path: Path, env: dict | None = None):
    """Runs cmd with its stdout redirected directly to raw_out_path -- handled
    by the OS (like shell `>`), so capturing output for later never adds
    Python-side buffering/decoding overhead to the timed call. Returns
    (kind, ms, stderr) where kind is 'ok' / 'timeout' / 'error'. env, if given,
    replaces the subprocess's environment entirely (None inherits ours, same
    as subprocess.run's own default)."""
    with open(raw_out_path, "wb") as f:
        start = time.perf_counter()
        try:
            proc = subprocess.run(
                cmd,
                input=input_text,
                stdout=f,
                stderr=subprocess.PIPE,
                timeout=TIMEOUT_S,
                text=True,
                env=env,
            )
        except subprocess.TimeoutExpired:
            return "timeout", None, None
        elapsed_ms = (time.perf_counter() - start) * 1000
    if proc.returncode == 0:
        return "ok", elapsed_ms, None
    return "error", None, proc.stderr


def finalize(dbname, engine, queryclass, queryname, label, kind, ms, err, n_rows=None, digest=None):
    if kind == "timeout":
        emit(dbname, engine, queryclass, queryname, label, "TIMEOUT", n_rows, digest)
    elif kind == "ok":
        emit(dbname, engine, queryclass, queryname, label, f"{ms:.0f}", n_rows, digest)
    else:
        emit(dbname, engine, queryclass, queryname, label, "ERROR", n_rows, digest)
        log_error(dbname, engine, queryclass, label, err)


def run_sql(dbname, queryclass, queryname, label, sql_text, combo=(), gave_up=None):
    exec_sql = SQL_CSV_PREFIX + sql_text
    group_key = combo_group_key(combo)
    for engine in ("sqlite3", "duckdb"):
        if engine not in SELECTED_ENGINES:
            continue
        if gave_up is not None and (queryname, engine, group_key) in gave_up:
            emit(dbname, engine, queryclass, queryname, label, "SKIPPED")
            continue
        if engine == "sqlite3":
            dbfile = DBDIR / f"{dbname}.sqlite"
            cmd = ["sqlite3", str(dbfile)]
        else:
            dbfile = DBDIR / f"{dbname}.duckdb"
            cmd = ["duckdb", "-readonly", str(dbfile)]
        if not dbfile.exists():
            emit(dbname, engine, queryclass, queryname, label, "ERROR")
            log_error(dbname, engine, queryclass, label, note=f"db file not found: {dbfile}")
            continue
        out_path = result_path(queryclass, combo, queryname, dbname, engine)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        raw_path = out_path.parent / (out_path.name + ".raw")
        kind, ms, err = execute(cmd, exec_sql, raw_path)
        n_rows, digest = save_result(kind, raw_path, out_path, py=False, queryclass=queryclass)
        finalize(dbname, engine, queryclass, queryname, label, kind, ms, err, n_rows, digest)
        if gave_up is not None and kind == "timeout":
            gave_up.add((queryname, engine, group_key))


def run_py(dbname, queryclass, queryname, label, pyfile, args, combo=(), gave_up=None):
    """Runs a .py query once per PY_ENGINES entry: same script, same args,
    only GRAPH_BACKEND in the subprocess env differs -- so it loads either the
    disk-backed vizitig graph as-is, or G.copy_to_networkx() in RAM (see
    graph_backend.py). Lets the benchmark compare the two without a second
    copy of each query's actual logic."""
    group_key = combo_group_key(combo)
    for engine, backend in PY_ENGINES.items():
        if engine not in SELECTED_ENGINES:
            continue
        if gave_up is not None and (queryname, engine, group_key) in gave_up:
            emit(dbname, engine, queryclass, queryname, label, "SKIPPED")
            continue
        if not PYTHON.exists():
            emit(dbname, engine, queryclass, queryname, label, "ERROR")
            log_error(dbname, engine, queryclass, label, note=f"python not found: {PYTHON}")
            continue
        cmd = [str(PYTHON), str(pyfile), dbname, *args]
        existing_pp = os.environ.get("PYTHONPATH", "")
        pythonpath = str(HERE) + (os.pathsep + existing_pp if existing_pp else "")
        env = {**os.environ, "PYTHONPATH": pythonpath, "GRAPH_BACKEND": backend}
        out_path = result_path(queryclass, combo, queryname, dbname, engine)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        raw_path = out_path.parent / (out_path.name + ".raw")
        kind, ms, err = execute(cmd, None, raw_path, env=env)
        n_rows, digest = save_result(kind, raw_path, out_path, py=True, queryclass=queryclass)
        finalize(dbname, engine, queryclass, queryname, label, kind, ms, err, n_rows, digest)
        if gave_up is not None and kind == "timeout":
            gave_up.add((queryname, engine, group_key))


def run_generator(dbname, queryclass, queryname, label, genfile, args, combo=(), gave_up=None):
    """Runs the .sql.sh generator itself (not the query) under TIMEOUT_S. A
    generator hang or failure means neither SQL engine ever got a query to
    run, so both are reported directly with a matching TIMEOUT/ERROR status
    -- rather than falling through to run_sql("") (which executes
    successfully and would report a false, misleadingly fast "ok, 0 rows")."""
    active_engines = [e for e in ("sqlite3", "duckdb") if e in SELECTED_ENGINES]
    if not active_engines:
        return
    group_key = combo_group_key(combo)
    try:
        proc = subprocess.run(
            ["bash", str(genfile), *args],
            capture_output=True, text=True, timeout=TIMEOUT_S,
        )
    except subprocess.TimeoutExpired:
        for engine in active_engines:
            emit(dbname, engine, queryclass, queryname, label, "TIMEOUT")
            if gave_up is not None:
                gave_up.add((queryname, engine, group_key))
        return
    if proc.returncode != 0:
        for engine in active_engines:
            emit(dbname, engine, queryclass, queryname, label, "ERROR")
            log_error(dbname, engine, queryclass, label, proc.stderr,
                      note=f"generator {genfile.name} failed (exit {proc.returncode})")
        return
    run_sql(dbname, queryclass, queryname, label, proc.stdout, combo, gave_up)


def run_spec(dbname: str, spec: QuerySpec, combo: tuple[str, ...], gave_up):
    """Runs one query spec with one parameter combo, appending to ROWS (via
    emit, inside run_sql/run_py/run_generator)."""
    vals = list(combo)
    label = f"{spec.queryname}[{','.join(vals)}]" if vals else spec.queryname
    if spec.qtype == "py":
        run_py(dbname, spec.queryclass, spec.queryname, label, spec.path, vals, combo, gave_up)
    elif spec.qtype == "generator":
        run_generator(dbname, spec.queryclass, spec.queryname, label, spec.path, vals, combo, gave_up)
    else:
        sql = spec.path.read_text()
        if vals:
            for ph, v in zip(PLACEHOLDERS[spec.queryclass], vals):
                sql = sql.replace(ph, v)
        run_sql(dbname, spec.queryclass, spec.queryname, label, sql, combo, gave_up)


# --- reporting ---------------------------------------------------------------

# ANSI colors, disabled automatically when stdout isn't a terminal (e.g. piped
# to a file or `less`) so no stray escape codes leak into saved output.
USE_COLOR = sys.stdout.isatty()


def _c(sgr: str, s: str) -> str:
    return f"\033[{sgr}m{s}\033[0m" if USE_COLOR else s


def bold(s):      return _c("1", s)
def dim(s):       return _c("2", s)
def green(s):     return _c("32", s)
def red(s):       return _c("31", s)
def yellow(s):    return _c("33", s)
def cyan_bold(s): return _c("1;36", s)

MISMATCH_LOG_BLOCKS: list[str] = []


def print_section(dbname: str, queryclass: str, combo: tuple[str, ...], rows: list[tuple]) -> bool:
    """Prints one section -- everything comparable for (queryclass, dbname,
    combo) -- as soon as it's done running:
        [query class] on [db] [params]:
            - [query] with [engine] : [time] ms
    engines ranked fastest to slowest (TIMEOUT, then SKIPPED, then ERROR,
    since none of those produced a valid timing). Flags in red if the
    section's successful engines don't all agree (differing content digests).
    Returns whether a mismatch was found."""
    digests = {r[7] for r in rows if r[7] is not None}
    mismatch = len(digests) > 1

    header = f"{cyan_bold(queryclass)} on {bold(dbname)}"
    if combo:
        header += f" {dim('[' + ','.join(combo) + ']')}"
    print(header + ":")

    def sort_key(r):
        _, engine, _, queryname, _, value, *_ = r
        if value == "TIMEOUT":
            return (1, 0.0, queryname, engine)
        if value == "SKIPPED":
            return (2, 0.0, queryname, engine)
        if value == "ERROR":
            return (3, 0.0, queryname, engine)
        return (0, float(value), queryname, engine)

    ordered = sorted(rows, key=sort_key)
    width = max(len(f"{r[3]} with {r[1]}") for r in ordered)
    for _, engine, _, queryname, _, value, _n_rows, _digest in ordered:
        desc = f"{queryname} with {engine}".ljust(width)
        if value == "TIMEOUT":
            status = yellow("TIMEOUT")
        elif value == "SKIPPED":
            status = dim("SKIPPED")
        elif value == "ERROR":
            status = red("ERROR")
        else:
            status = f"{value} ms"
            status = dim(status) if mismatch else green(status)
        line = f"\t- {desc} : {status}"
        if mismatch:
            line += "  " + red(bold("⚠ MISMATCH"))
        print(line)
    print()
    # Explicit flush: stdout is fully block-buffered (not line-buffered) when
    # not attached to a terminal (piped, redirected, `tee`d, `tail -f`'d), so
    # without this a section can sit in Python's internal buffer well after
    # it's "printed" -- defeating the whole point of reporting per section as
    # it completes rather than batching everything until the run ends.
    sys.stdout.flush()

    if mismatch:
        params = ",".join(combo)
        block = [f"{queryclass}[{params}] on {dbname}: outputs differ across engines"]
        for _, engine, _, queryname, _, value, n_rows, digest in ordered:
            if digest is not None:
                block.append(f"  {queryname} with {engine}: {n_rows} rows, sha256={digest}")
        MISMATCH_LOG_BLOCKS.append("\n".join(block) + "\n")

    return mismatch


# --- main --------------------------------------------------------------------

def main():
    global DBDIR, QUERIESDIR, OUTPUTS_DIR, TIMEOUT_S, ERRLOG, SELECTED_ENGINES
    TIMEOUT_S, DBDIR, output_dir, OUTPUTS_DIR, QUERIESDIR, faster, select = parse_cli(sys.argv)

    specs = discover_queries()
    classes = sorted({s.queryclass for s in specs})
    graphs = discover_graphs()

    if select:
        graphs = interactive_select("Select databases (graphs) to run", graphs)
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
        DIGEST_EXCLUDE[queryclass] = read_digest_exclude(params_path)

    n_mismatches = 0
    with open(output_dir / "errors.log", "w") as errlog:
        ERRLOG = errlog
        for dbname in graphs:
            for queryclass in classes:
                class_specs = [s for s in specs if s.queryclass == queryclass]
                combos = combos_for_class(class_params[queryclass], PLACEHOLDERS[queryclass], dbname)
                if faster and FASTER_MONOTONIC[queryclass]:
                    combos = ordered_combos_for_faster(combos)
                    gave_up = set()
                else:
                    combos = sorted(combos)
                    gave_up = None
                for combo in combos:
                    n_before = len(ROWS)
                    for spec in class_specs:
                        run_spec(dbname, spec, combo, gave_up)
                    if print_section(dbname, queryclass, combo, ROWS[n_before:]):
                        n_mismatches += 1

    time_csv_path = output_dir / "time.csv"
    with open(time_csv_path, "w", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["database", "engine", "query class", "query", "time (in ms)"])
        for dbname, engine, queryclass, _queryname, label, value, _n_rows, _digest in sorted(
            ROWS, key=lambda r: (r[2], r[4], r[0], ENGINE_RANK.get(r[1], 9))
        ):
            writer.writerow([dbname, engine, queryclass, label, value])

    if MISMATCH_LOG_BLOCKS:
        with open(output_dir / "mismatches.log", "w") as f:
            f.write("\n".join(MISMATCH_LOG_BLOCKS))

    if n_mismatches:
        verb, noun = ("has", "section") if n_mismatches == 1 else ("have", "sections")
        print(red(bold(f"⚠ {n_mismatches} {noun} {verb} mismatched output across engines "
                        f"(see {output_dir / 'mismatches.log'}).")))
    else:
        print(green(bold("✓ All comparable outputs matched across engines.")))
    print(f"Wrote {len(ROWS)} timing rows to {time_csv_path}; per-experiment outputs in {OUTPUTS_DIR}/")


if __name__ == "__main__":
    main()
