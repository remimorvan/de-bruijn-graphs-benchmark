#!/usr/bin/env python3
"""
Runs all .sql and .py queries against SQLite, DuckDB and/or vizitig.

Usage: benchmark.py [timeout_ms] [engines]  (redirect stdout to save results)
  timeout_ms: per-query timeout in milliseconds (default 100000 = 100s).
              Queries exceeding it get the value TIMEOUT.
  engines:    comma-separated subset of "sqlite3,duckdb,vizitig" (default all).
              SQL queries (.sql / .sql.sh) run on sqlite3 (dbs/<graph>_sqlite.db)
              and duckdb (dbs/<graph>.duckdb, opened -readonly). Python queries
              (.py, using vizitig + networkx) run on the "vizitig" engine, as
              `venv/bin/python <query.py> <graph> <params...>`.

Output: CSV on stdout, header "database,engine,query class,query,time (in ms)".
        The query class is the query's directory. A query an engine cannot run
        (lock, rejected SQL, missing db file, python error) gets the value
        ERROR; the engine's full error message is written verbatim to stderr (a
        sidecar log). Keep the CSV and the messages apart with, e.g.:
            ./benchmark.py 5000 > results.csv 2> errors.log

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

import csv
import itertools
import re
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent          # .../querying
DBDIR = HERE.parent / "dbs"
PYTHON = HERE.parent / "venv" / "bin" / "python"  # venv with vizitig + networkx
PY_ENGINE = "vizitig"                             # engine label for .py queries
ENGINE_RANK = {"sqlite3": 1, "duckdb": 2, PY_ENGINE: 3}
VALID_ENGINES = {"sqlite3", "duckdb", PY_ENGINE}


def parse_cli(argv):
    timeout_ms = int(argv[1]) if len(argv) > 1 else 100000
    engines_arg = argv[2] if len(argv) > 2 else f"sqlite3,duckdb,{PY_ENGINE}"
    engine_list = engines_arg.split(",")
    for e in engine_list:
        if e not in VALID_ENGINES:
            print(
                f"benchmark.py: unknown engine '{e}' (want sqlite3, duckdb and/or {PY_ENGINE})",
                file=sys.stderr,
            )
            sys.exit(2)
    return timeout_ms / 1000, set(engine_list)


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
    files = sorted(HERE.glob("*/*.sql")) + sorted(HERE.glob("*/*.sql.sh")) + sorted(HERE.glob("*/*.py"))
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
    sys.stderr.write("\n".join(lines) + "\n")


def execute(cmd: list[str], input_text: str | None, timeout_s: float):
    """Runs cmd, discarding its stdout. Returns (kind, ms, stderr) where kind is
    'ok' / 'timeout' / 'error'. Wall-clock timing via time.perf_counter()."""
    start = time.perf_counter()
    try:
        proc = subprocess.run(
            cmd,
            input=input_text,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            timeout=timeout_s,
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


def run_sql(dbname, queryclass, label, sql_text, timeout_s, engine_set):
    for engine in ("sqlite3", "duckdb"):
        if engine not in engine_set:
            continue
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
        kind, ms, err = execute(cmd, sql_text, timeout_s)
        finalize(dbname, engine, queryclass, label, kind, ms, err)


def run_py(dbname, queryclass, label, pyfile, args, timeout_s, engine_set):
    if PY_ENGINE not in engine_set:
        return
    if not PYTHON.exists():
        emit(dbname, PY_ENGINE, queryclass, label, "ERROR")
        log_error(dbname, PY_ENGINE, queryclass, label, note=f"python not found: {PYTHON}")
        return
    cmd = [str(PYTHON), str(pyfile), dbname, *args]
    kind, ms, err = execute(cmd, None, timeout_s)
    finalize(dbname, PY_ENGINE, queryclass, label, kind, ms, err)


def run_generator(dbname, queryclass, label, genfile, args, timeout_s, engine_set):
    try:
        proc = subprocess.run(
            ["bash", str(genfile), *args],
            capture_output=True, text=True, timeout=timeout_s,
        )
        sql_text = proc.stdout
    except subprocess.TimeoutExpired:
        sql_text = ""  # generators are just text builders; a hang here is a bug
    run_sql(dbname, queryclass, label, sql_text, timeout_s, engine_set)


# --- main --------------------------------------------------------------------

def main():
    timeout_s, engine_set = parse_cli(sys.argv)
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
                            run_py(dbname, spec.queryclass, label, spec.path, vals, timeout_s, engine_set)
                        elif spec.qtype == "generator":
                            run_generator(dbname, spec.queryclass, label, spec.path, vals, timeout_s, engine_set)
                        else:
                            sql = spec.path.read_text()
                            for ph, v in zip(placeholders, vals):
                                sql = sql.replace(ph, v)
                            run_sql(dbname, spec.queryclass, label, sql, timeout_s, engine_set)
            elif spec.qtype == "sql":
                run_sql(dbname, spec.queryclass, spec.queryname, spec.path.read_text(), timeout_s, engine_set)
            elif spec.qtype == "py":
                run_py(dbname, spec.queryclass, spec.queryname, spec.path, [], timeout_s, engine_set)
            # a generator with no .params file is skipped (it requires parameters)

    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["database", "engine", "query class", "query", "time (in ms)"])
    for dbname, engine, queryclass, label, value in sorted(
        ROWS, key=lambda r: (r[2], r[3], r[0], ENGINE_RANK.get(r[1], 9))
    ):
        writer.writerow([dbname, engine, queryclass, label, value])


if __name__ == "__main__":
    main()
