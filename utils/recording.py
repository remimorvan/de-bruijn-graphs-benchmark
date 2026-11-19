"""What a benchmark run records: one row per run of a query, the queries as
they ran, time.csv/result.csv/databases.csv, and the per-section comparison
printed on the console and logged in mismatches.log."""

import csv
import os
import shlex
import shutil
import sqlite3
import statistics
import subprocess
import sys
import time
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple

from utils.console import bold, cyan_bold, dim, format_ms, green, magenta, red, yellow
from utils.engines import ENGINE_RANK
from utils.query_specs import combo_dirname
from utils.run_state import CODE_DIR, SCIPY_PYTHON, STATE

# fewest runs of a query whose quartiles the console shows
QUARTILES_FROM = 5
# time.csv values of an experiment that produced no output, most serious first
NO_OUTPUT_VALUES = ("ERROR", "TIMEOUT", "OOM", "MEMLIMIT", "DISKFULL")
# time.csv values of a query that has no file for the engine, not an experiment: how the console shows them
NOT_IMPLEMENTED, NOT_EXPRESSIBLE = "NOT_IMPLEMENTED", "NOT_EXPRESSIBLE"
NOT_RUN_VALUES = {NOT_IMPLEMENTED: "not implemented yet", NOT_EXPRESSIBLE: "not expressible"}
# time.csv values that are not a time
NOT_TIMED = (*NO_OUTPUT_VALUES, *NOT_RUN_VALUES)


# One row per run of a query. `queryname` is the bare query name (e.g.
# "bounded_reachability"); `label` additionally carries the parameter values
# (e.g. "bounded_reachability[0,10]") and is what appears in time.csv /
# result.csv. n_rows/sha are set only for successful ("ok")
# experiments.
# `repetition` counts from 1, and is None for a query that never ran (its export failed,
# or it has no file for the engine).
# `group` and `timeout_s` are the query's, as it ran; `swap_of` is the label of the
# instance it swaps (<symmetric>), "" for a row's own instance.
# `compile_ms` and `exec_ms` are the two parts of a compiled engine's (Soufflé's) time:
# compile_ms once its compilation succeeded, exec_ms once its execution did.
class Row(NamedTuple):
    dbname: str
    engine: str
    queryclass: str
    queryname: str
    label: str
    value: str
    n_rows: int | None
    sha: str | None
    repetition: int | None
    group: str
    timeout_s: float
    swap_of: str
    compile_ms: int | None = None
    exec_ms: int | None = None


def emit(dbname: str, engine: str, queryclass: str, queryname: str, label: str, value: str,
         n_rows: int | None = None, sha: str | None = None,
         repetition: int | None = 1, compile_ms: int | None = None, exec_ms: int | None = None) -> None:
    swap_of = "" if STATE.swap_of is None else f"{queryname}[{','.join(STATE.swap_of)}]"
    STATE.rows.append(Row(dbname, engine, queryclass, queryname, label, value, n_rows, sha,
                          repetition, STATE.group, STATE.timeout_s, swap_of, compile_ms, exec_ms))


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
    STATE.errlog.write("\n".join(lines) + "\n")
    # Regular files are block-buffered; without this, errors.log wouldn't
    # reflect a mid-run error until the process exits.
    STATE.errlog.flush()


# --- recording the queries that ran -----------------------------------------


def query_dir_for(queryclass: str, combo: tuple[str, ...]) -> Path:
    dirpath = STATE.query_dir / queryclass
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
    lines = STATE.py_cmds.setdefault(cmd_path, [])
    if line not in lines:
        lines.append(line)
        cmd_path.write_text("\n".join(lines) + "\n")


@dataclass
class QueryRuns:
    """The repetitions of one query on one engine, within a section."""
    queryname: str
    engine: str
    rows: list[Row]

    @property
    def failure(self) -> Row | None:
        return next((r for r in self.rows if r.value in NOT_TIMED), None)

    @property
    def export_timed_out(self) -> bool:
        """Whether the query never ran, its database's export having timed out."""
        failure = self.failure
        return failure is not None and failure.value == "TIMEOUT" and failure.repetition is None

    @property
    def times(self) -> list[float]:
        return [float(r.value) for r in self.rows if r.value not in NOT_TIMED]

    @property
    def varies(self) -> bool:
        return len({r.sha for r in self.rows if r.sha is not None}) > 1

    def status(self) -> str:
        failure = self.failure
        if failure is not None:
            if failure.value in NOT_RUN_VALUES:
                return NOT_RUN_VALUES[failure.value]
            if STATE.repeat > 1 and failure.repetition is not None:
                return f"{failure.value} (repetition {failure.repetition}/{STATE.repeat})"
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
            rank = 4 if self.export_timed_out else {
                "TIMEOUT": 1, "OOM": 2, "MEMLIMIT": 2, "DISKFULL": 3, NOT_IMPLEMENTED: 5, NOT_EXPRESSIBLE: 6}.get(failure.value, 4)
            return (rank, 0.0, self.queryname, self.engine)
        return (0, statistics.median(self.times), self.queryname, self.engine)


def print_section(dbname: str, queryclass: str, combo: tuple[str, ...], rows: list[Row]) -> bool:
    """Prints one section (everything comparable for queryclass/dbname/combo),
    engines ranked fastest to slowest, flagged in red on cross-engine sha256
    mismatch, or a note when no selected engine runs the class. Returns
    whether a mismatch was found."""
    shas = {r.sha for r in rows if r.sha is not None}
    mismatch = len(shas) > 1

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
        elif failure.value == "TIMEOUT" and not g.export_timed_out:
            status = yellow(status)
        elif failure.value in ("OOM", "MEMLIMIT", "DISKFULL"):
            status = magenta(status)
        elif failure.value in NOT_RUN_VALUES:
            status = dim(status)
        else:
            status = red(status)
        line = f"\t- {desc} : {status}"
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
            done = [r for r in g.rows if r.sha is not None]
            if not done:
                continue
            if g.varies:
                block += [f"  {g.queryname} with {g.engine}, repetition {r.repetition}: "
                          f"{r.n_rows} rows, sha256={r.sha}" for r in done]
            else:
                block.append(f"  {g.queryname} with {g.engine}: {done[0].n_rows} rows, sha256={done[0].sha}")
        STATE.mismatch_log_blocks.append("\n".join(block) + "\n")

    return mismatch


def check_orientations(dbname: str, sections: dict[tuple[str, tuple[str, ...]], list[Row]]) -> int:
    """Prints, and logs in mismatches.log, each query and engine whose row count on a swapped
    instance (<symmetric>) differs from its count on the instance it swaps, both having an
    output; returns how many."""
    rows = [r for rs in sections.values() for r in rs]
    counts: dict[tuple[str, str, str], set[int]] = {}
    for r in rows:
        if r.sha is not None and r.n_rows is not None:
            counts.setdefault((r.queryclass, r.label, r.engine), set()).add(r.n_rows)
    pairs = sorted({(r.queryclass, r.swap_of, r.label, r.engine) for r in rows if r.swap_of})
    differing = [(queryclass, original, swapped, engine, counts[(queryclass, original, engine)],
                  counts[(queryclass, swapped, engine)])
                 for queryclass, original, swapped, engine in pairs
                 if (queryclass, original, engine) in counts and (queryclass, swapped, engine) in counts
                 and counts[(queryclass, original, engine)] != counts[(queryclass, swapped, engine)]]
    if not differing:
        return 0
    block = [f"on {dbname}: row counts differ between the two orientations of an instance"]
    for queryclass, original, swapped, engine, n_original, n_swapped in differing:
        line = (f"  {engine}: {original}: {', '.join(map(str, sorted(n_original)))} rows; "
                f"{swapped}: {', '.join(map(str, sorted(n_swapped)))} rows")
        block.append(line)
        print(red(bold(f"⚠ orientations of {queryclass} on {dbname} differ:")) + line)
    print()
    sys.stdout.flush()
    STATE.mismatch_log_blocks.append("\n".join(block) + "\n")
    return len(differing)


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


def write_result_csvs(run_dir: Path) -> None:
    """time.csv and result.csv for every experiment recorded so far. Written
    on the way out whether the run finished or was stopped, so a run that
    ends early still keeps the measurements it had already taken."""
    ordered_rows = sorted(STATE.rows, key=lambda r: (r.queryclass, r.label, r.dbname,
                                               ENGINE_RANK.get(r.engine, len(ENGINE_RANK) + 1), r.repetition or 0))
    with open(run_dir / "time.csv", "w", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["database", "engine", "query class", "group", "query", "swap of", "repetition",
                         "timeout (in ms)", "time (in ms)", "compile time (in ms)", "execution time (in ms)"])
        for r in ordered_rows:
            writer.writerow([r.dbname, r.engine, r.queryclass, r.group, r.label, r.swap_of, r.repetition or "",
                             f"{r.timeout_s * 1000:.0f}", r.value,
                             "" if r.compile_ms is None else r.compile_ms, "" if r.exec_ms is None else r.exec_ms])

    # Same rows in the same order as time.csv, so the two join 1:1; rows/sha256
    # are blank for whatever produced no output (TIMEOUT/ERROR/OOM/...).
    with open(run_dir / "result.csv", "w", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["database", "engine", "query class", "group", "query", "swap of", "repetition", "rows",
                         "sha256"])
        for r in ordered_rows:
            writer.writerow([r.dbname, r.engine, r.queryclass, r.group, r.label, r.swap_of, r.repetition or "",
                             "" if r.n_rows is None else r.n_rows, r.sha or ""])


def query_outcomes() -> list[str]:
    """Per query run so far (graph, engine, class, label): the value of its
    failed repetition, or "" if every repetition produced output."""
    outcomes: dict[tuple[str, str, str, str], str] = {}
    for r in STATE.rows:
        if r.value in NOT_RUN_VALUES:
            continue
        key = (r.dbname, r.engine, r.queryclass, r.label)
        failed = r.value if r.value in NO_OUTPUT_VALUES else ""
        outcomes[key] = outcomes.get(key, "") or failed
    return list(outcomes.values())


# databases.csv columns after "database", and the SQL counting each in dbs/<graph>.sqlite
DATABASE_COUNTS = {
    "nodes": "SELECT count(*) FROM nodes",
    "edges": "SELECT count(*) FROM edges",
    "genomes": "SELECT count(*) FROM color_names",
    "colourings": "SELECT count(*) FROM colors",
    "annotations": "SELECT count(*) FROM annotations",
    "sequences (bp)": "SELECT coalesce(sum(length(sequence)), 0) FROM nodes",
}


def database_sizes(dbname: str, diameter: bool = True) -> list[str]:
    """The DATABASE_COUNTS of dbs/<graph>.sqlite, the bytes of dbs/<graph>_csv/, then the
    estimated diameter of its signed graph (if `diameter`); blank if unreadable."""
    path = STATE.db_dir / f"{dbname}.sqlite"
    try:
        with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as con:
            counts = [str(con.execute(sql).fetchone()[0]) for sql in DATABASE_COUNTS.values()]
    except sqlite3.Error as exc:
        print(yellow(f"! databases.csv: could not count the contents of {dbname}: {exc}"))
        counts = [""] * len(DATABASE_COUNTS)
    csv_files = list((STATE.db_dir / f"{dbname}_csv").glob("*.csv"))
    if not csv_files:
        print(yellow(f"! databases.csv: no CSV export of {dbname} in {STATE.db_dir}{os.sep}"))
    csv_size = str(sum(p.stat().st_size for p in csv_files)) if csv_files else ""
    if not diameter:
        print(dim(f"{dbname}: signed graph diameter not estimated, the run is stopping"))
    return [*counts, csv_size, signed_diameter(dbname, path) if diameter else ""]


# longest an estimate of utils/diameter.py may take before it is killed
DIAMETER_TIMEOUT_S = 3600


def signed_diameter(dbname: str, path: Path) -> str:
    """utils/diameter.py's estimate for dbs/<graph>.sqlite, run by tools/scipy-venv; blank if it failed."""
    start = time.monotonic()
    try:
        done = subprocess.run([str(SCIPY_PYTHON), "-I", str(CODE_DIR / "utils" / "diameter.py"), str(path)],
                              capture_output=True, text=True, check=True, timeout=DIAMETER_TIMEOUT_S)
        diameter = str(int(done.stdout))
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        stderr = getattr(exc, "stderr", None)
        detail = stderr.strip().splitlines()[-1] if isinstance(stderr, str) and stderr.strip() else str(exc)
        print(yellow(f"! databases.csv: could not estimate the diameter of {dbname}: {detail}"))
        return ""
    print(dim(f"{dbname}: signed graph diameter {diameter}, estimated in {format_ms((time.monotonic() - start) * 1000)}"))
    return diameter


def write_databases_csv(run_dir: Path, graphs: list[tuple[str, list[str]]]) -> None:
    """databases.csv: the contents, CSV size and diameter of each graph, from database_sizes()."""
    with open(run_dir / "databases.csv", "w", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["database", *DATABASE_COUNTS, "csv size (bytes)", "diameter (signed graph)"])
        for dbname, sizes in graphs:
            writer.writerow([dbname, *sizes])
