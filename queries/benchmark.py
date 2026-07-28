#!/usr/bin/env python3
"""
Runs all .sql and .py queries against SQLite, DuckDB and vizitig.

Usage: benchmark.py timeout_ms [db_dir] [output_dir] [queries_dir]
  timeout_ms:  per-query timeout in milliseconds. Mandatory. Queries
               exceeding it get the value TIMEOUT.
  db_dir:      directory holding the exported databases (default "dbs").
               Graphs are discovered from <db_dir>/*_sqlite.db; each graph's
               DuckDB export is <db_dir>/<graph>.duckdb.
  output_dir:  directory to write results into (default "results"; created if
               missing). No redirection needed -- see "Output" below.
  queries_dir: directory holding the query files (default "queries"), one
               subdirectory per query class, as described below.

All three SQL/Python engines (sqlite3, duckdb, vizitig) always run. SQL
queries (.sql / .sql.sh) run on sqlite3 (<db_dir>/<graph>_sqlite.db) and duckdb
(<db_dir>/<graph>.duckdb, opened -readonly). Python queries (.py, using
vizitig + networkx) run on the "vizitig" engine, as
`venv/bin/python <query.py> <graph> <params...>`.

Output: <output_dir> contains
  - time.csv:  header "database,engine,query class,query,time (in ms)". The
               query class is the query's directory. A query an engine cannot
               run (lock, rejected SQL, missing db file, python error) gets
               the value ERROR; TIMEOUT if it exceeds timeout_ms.
  - errors.log: for every ERROR row, the engine's full error message, verbatim
               (a sidecar log, keeping time.csv itself just numbers/statuses).
  - outputs/:  for every SUCCESSFUL experiment, its query output as CSV, at
               outputs/<queryclass>__<query>__<database>__<engine>.csv, one
               row per line, sorted for a deterministic order -- normalized
               the same way across all three engines (SQL queries are re-run
               internally with `.headers off` / `.mode csv`; a .py query's own
               printed lines -- bare scalars or an already-printed tuple --
               are parsed and re-encoded through Python's csv module), so the
               files for the same query are directly comparable/diffable
               across engines. TIMEOUT/ERROR experiments write no file here.
               Capturing this doesn't add measurable overhead to the recorded
               time: the timed subprocess call writes its output straight to
               a temp file (OS-level redirection, like shell `>`, with no
               Python-side buffering/decoding); only after timing stops is
               that file read back, sorted/normalized, and moved into place.

A query may be parametric: if a "<queryname>.params" file sits next to
"<queryname>.sql" or "<queryname>.py", it is a template whose <PLACEHOLDER>
tokens (SQL) / positional args (.py / .sql.sh generator) are supplied by the
params file, one line per (graph, parameter instance):
    <dbname>  <VALUE_FOR_FIRST_PLACEHOLDER>  <VALUE_FOR_SECOND_PLACEHOLDER> ...
Placeholders are filled, in file order, by the header line of the params file
(the "# <dbname> <PLACEHOLDER_A> <PLACEHOLDER_B> ..." comment).

A params value may be a comma-separated union of single values and/or numeric
ranges "start:stop:step" (step optional, default 1; both ends inclusive), e.g.
    1:20:1,20:30:2,30:50:5
expands to 1..20, then 22 24 26 28 30, then 35 40 45 50 (overlaps deduped).
Every field is expanded and the Cartesian product across fields is run.
"""

import ast
import csv
import io
import itertools
import re
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent            # .../queries (this file's own dir)
PYTHON = HERE.parent / "venv" / "bin" / "python"   # venv with vizitig + networkx
PY_ENGINE = "vizitig"                              # engine label for .py queries
ENGINE_RANK = {"sqlite3": 1, "duckdb": 2, PY_ENGINE: 3}

# Configuration resolved once in main() from the CLI (relative to the caller's
# current working directory, not this script's location) and read thereafter
# by the discovery/execution functions below.
DBDIR: Path
QUERIESDIR: Path
OUTPUTS_DIR: Path
TIMEOUT_S: float
ERRLOG = None  # file handle, open for the duration of main()


def parse_cli(argv):
    if len(argv) < 2:
        print(f"Usage: {argv[0]} timeout_ms [db_dir] [output_dir] [queries_dir]", file=sys.stderr)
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
    return timeout_ms / 1000, db_dir, output_dir, outputs_dir, queries_dir


# --- .params parsing -------------------------------------------------------

def read_placeholders(params_path: Path) -> list[str]:
    """Header comment line containing <dbname> names the placeholders, in order."""
    for line in params_path.read_text().splitlines():
        if line.startswith("#") and "<dbname>" in line:
            tokens = line[1:].split()
            return tokens[1:]  # drop the "<dbname>" header cell
    return []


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
    params: Path


def classify(path: Path) -> QuerySpec:
    name = path.name
    if name.endswith(".sql.sh"):
        base, qtype = path.with_name(name[: -len(".sql.sh")]), "generator"
    elif name.endswith(".py"):
        base, qtype = path.with_name(name[: -len(".py")]), "py"
    else:
        base, qtype = path.with_name(name[: -len(".sql")]), "sql"
    return QuerySpec(
        path=path,
        queryclass=path.parent.name,
        queryname=base.name,
        qtype=qtype,
        params=Path(str(base) + ".params"),
    )


def discover_queries() -> list[QuerySpec]:
    files = (
        sorted(QUERIESDIR.glob("*/*.sql"))
        + sorted(QUERIESDIR.glob("*/*.sql.sh"))
        + sorted(QUERIESDIR.glob("*/*.py"))
    )
    return [classify(p) for p in files]


def discover_graphs() -> list[str]:
    return sorted(p.name[: -len("_sqlite.db")] for p in DBDIR.glob("*_sqlite.db"))


# --- execution / timing -----------------------------------------------------

ROWS: list[tuple[str, str, str, str, str]] = []


def emit(dbname, engine, queryclass, label, value):
    ROWS.append((dbname, engine, queryclass, label, value))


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


# SQL sent to sqlite3/duckdb: disables the header row and switches to real
# CSV, one row per line -- verified identical between the two engines
# (comma/quote escaping, numbers, and -- unlike ".mode quote", which SQL-quotes
# based on the column's declared type -- also identical for a VARCHAR column
# holding an integer-looking string vs. a native INT column, since CSV mode
# doesn't quote unless a value needs CSV escaping). One known gap: NULL renders
# as an empty field in sqlite3's CSV mode but as the literal text "NULL" in
# duckdb's; none of the current queries return a nullable column, so this
# isn't normalized here.
SQL_CSV_PREFIX = ".headers off\n.mode csv\n"


def result_filename(queryclass: str, label: str, dbname: str, engine: str) -> str:
    return f"{queryclass}__{label}__{dbname}__{engine}.csv".replace("/", "_")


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


def normalize_and_write(text: str, out_path: Path, py: bool):
    """One CSV row per output line, sorted for a deterministic, engine-
    independent order (SQL row order is otherwise unspecified without an
    ORDER BY, and this way no query file needs one just for comparability).
    Blank lines are dropped, so "no rows" is an empty file everywhere. SQL
    output (py=False) is already real CSV (via SQL_CSV_PREFIX) and passed
    through as-is; .py output (py=True) is converted by py_line_to_csv_row."""
    rows = [line for line in text.splitlines() if line.strip()]
    if py:
        rows = [py_line_to_csv_row(line) for line in rows]
    rows.sort()
    out_path.write_text("\n".join(rows) + ("\n" if rows else ""))


def save_result(kind: str, raw_path: Path, out_path: Path, py: bool):
    """If the experiment succeeded, post-processes (untimed) the raw captured
    output into a sorted, normalized CSV at out_path. Either way, removes the
    raw temp file."""
    try:
        if kind == "ok":
            text = raw_path.read_text() if raw_path.exists() else ""
            normalize_and_write(text, out_path, py)
    finally:
        raw_path.unlink(missing_ok=True)


def execute(cmd: list[str], input_text: str | None, raw_out_path: Path):
    """Runs cmd with its stdout redirected directly to raw_out_path -- handled
    by the OS (like shell `>`), so capturing output for later never adds
    Python-side buffering/decoding overhead to the timed call. Returns
    (kind, ms, stderr) where kind is 'ok' / 'timeout' / 'error'."""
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
            )
        except subprocess.TimeoutExpired:
            return "timeout", None, None
        elapsed_ms = (time.perf_counter() - start) * 1000
    if proc.returncode == 0:
        return "ok", elapsed_ms, None
    return "error", None, proc.stderr


def finalize(dbname, engine, queryclass, label, kind, ms, err):
    if kind == "timeout":
        emit(dbname, engine, queryclass, label, "TIMEOUT")
    elif kind == "ok":
        emit(dbname, engine, queryclass, label, f"{ms:.0f}")
    else:
        emit(dbname, engine, queryclass, label, "ERROR")
        log_error(dbname, engine, queryclass, label, err)


def run_sql(dbname, queryclass, label, sql_text):
    exec_sql = SQL_CSV_PREFIX + sql_text
    for engine in ("sqlite3", "duckdb"):
        if engine == "sqlite3":
            dbfile = DBDIR / f"{dbname}_sqlite.db"
            cmd = ["sqlite3", str(dbfile)]
        else:
            dbfile = DBDIR / f"{dbname}.duckdb"
            cmd = ["duckdb", "-readonly", str(dbfile)]
        if not dbfile.exists():
            emit(dbname, engine, queryclass, label, "ERROR")
            log_error(dbname, engine, queryclass, label, note=f"db file not found: {dbfile}")
            continue
        out_path = OUTPUTS_DIR / result_filename(queryclass, label, dbname, engine)
        raw_path = out_path.parent / (out_path.name + ".raw")
        kind, ms, err = execute(cmd, exec_sql, raw_path)
        finalize(dbname, engine, queryclass, label, kind, ms, err)
        save_result(kind, raw_path, out_path, py=False)


def run_py(dbname, queryclass, label, pyfile, args):
    if not PYTHON.exists():
        emit(dbname, PY_ENGINE, queryclass, label, "ERROR")
        log_error(dbname, PY_ENGINE, queryclass, label, note=f"python not found: {PYTHON}")
        return
    cmd = [str(PYTHON), str(pyfile), dbname, *args]
    out_path = OUTPUTS_DIR / result_filename(queryclass, label, dbname, PY_ENGINE)
    raw_path = out_path.parent / (out_path.name + ".raw")
    kind, ms, err = execute(cmd, None, raw_path)
    finalize(dbname, PY_ENGINE, queryclass, label, kind, ms, err)
    save_result(kind, raw_path, out_path, py=True)


def run_generator(dbname, queryclass, label, genfile, args):
    try:
        proc = subprocess.run(
            ["bash", str(genfile), *args],
            capture_output=True, text=True, timeout=TIMEOUT_S,
        )
        sql_text = proc.stdout
    except subprocess.TimeoutExpired:
        sql_text = ""  # generators are just text builders; a hang here is a bug
    run_sql(dbname, queryclass, label, sql_text)


# --- main --------------------------------------------------------------------

def main():
    global DBDIR, QUERIESDIR, OUTPUTS_DIR, TIMEOUT_S, ERRLOG
    TIMEOUT_S, DBDIR, output_dir, OUTPUTS_DIR, QUERIESDIR = parse_cli(sys.argv)

    with open(output_dir / "errors.log", "w") as errlog:
        ERRLOG = errlog
        specs = discover_queries()
        for dbname in discover_graphs():
            for spec in specs:
                if spec.params.is_file():
                    placeholders = read_placeholders(spec.params)
                    for rawvals in read_matching_rows(spec.params, dbname):
                        expanded = [expand_field(f) for f in rawvals]
                        for combo in itertools.product(*expanded):
                            vals = list(combo)
                            label = f"{spec.queryname}[{','.join(vals)}]"
                            if spec.qtype == "py":
                                run_py(dbname, spec.queryclass, label, spec.path, vals)
                            elif spec.qtype == "generator":
                                run_generator(dbname, spec.queryclass, label, spec.path, vals)
                            else:
                                sql = spec.path.read_text()
                                for ph, v in zip(placeholders, vals):
                                    sql = sql.replace(ph, v)
                                run_sql(dbname, spec.queryclass, label, sql)
                elif spec.qtype == "sql":
                    run_sql(dbname, spec.queryclass, spec.queryname, spec.path.read_text())
                elif spec.qtype == "py":
                    run_py(dbname, spec.queryclass, spec.queryname, spec.path, [])
                # a generator with no .params file is skipped (it requires parameters)

    time_csv_path = output_dir / "time.csv"
    with open(time_csv_path, "w", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["database", "engine", "query class", "query", "time (in ms)"])
        for dbname, engine, queryclass, label, value in sorted(
            ROWS, key=lambda r: (r[2], r[3], r[0], ENGINE_RANK.get(r[1], 9))
        ):
            writer.writerow([dbname, engine, queryclass, label, value])

    print(f"Wrote {len(ROWS)} timing rows to {time_csv_path}; per-experiment outputs in {OUTPUTS_DIR}/")


if __name__ == "__main__":
    main()
