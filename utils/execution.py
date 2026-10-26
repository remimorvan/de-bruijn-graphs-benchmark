"""Running the queries: each run of a query on an engine, timed and hashed,
the cache eviction that starts each query class cold, Neo4j's server, and
an engine's whole block on a graph."""

import ast
import csv
import hashlib
import io
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import traceback
from contextlib import contextmanager, nullcontext
from pathlib import Path
from typing import Iterator

from utils.console import PROGRESS_EVERY, USE_COLOR, Progress, advance_progress, bold, warn, yellow
from utils.engines import (CYPHER_ENGINES, DUCKDB_CLI, ENGINE_CMD, ENGINE_SUFFIX, KUZU_ENGINES, NEO4J_ENGINE,
                           NEO4J_TIMEOUT_MARGIN_S, PY_ENGINES, SIGNED_SQLITE_SUFFIX, QLEVER_ENGINE)
from utils.environment import append_eviction_failure
from utils.neo4j_server import CLIENT, CLIENT_PYTHON, JAVA_HOME, Neo4jError, Neo4jServer, GDS_DROP_ALL
from utils.qlever_server import QLeverServer, QLeverError

from utils.virtuoso_docker import VirtuosoContainer, VirtuosoError, VIRTUOSO_DATABASES_DIR
from utils.virtuoso_server import (ISQL, ISQL_ERROR, VIRTUOSO_T, VirtuosoError as VirtuosoServerError,
                                   VirtuosoServer, isql_env)
from utils.query_specs import QuerySpec, combo_dirname, maxdepth_value, to_int_safe
from utils.recording import Row, emit, log_error, record_py, record_query
from utils.rdf_to_from_raw_data import unmake_unitig_node
from utils.run_state import CODE_DIR as HERE, PYTHON, STATE


# How often execute()'s poll loop checks the timeout while a subprocess
# is still running. proc.wait(timeout=...) itself returns as soon as the
# process exits (its internal delay starts small and only grows up to this),
# so this doesn't add latency to the common case of a query finishing well
# under STATE.timeout_s -- it only bounds how stale a TIMEOUT detection can be.
POLL_S = 0.05
# seconds a timed-out query's process group gets to exit after SIGTERM, before SIGKILL
KILL_GRACE_S = 2
# exit status of a process killed by SIGKILL, directly or under a shell
SIGKILLED = (-signal.SIGKILL, 128 + signal.SIGKILL)

# isql's errors when the Virtuoso server goes away during a query
LOST_CONNECTION = re.compile(r"08S01|Lost connection|Connect failed")

# kind of a failure that the engine itself reports, by its error message
ENGINE_FAILURES = (
    ("diskfull", re.compile(r"No space left on device|database or disk is full")),
    ("oom", re.compile(r"Buffer manager exception: Unable to allocate memory|out of memory|\bMemoryError\b"
                       r"|MemoryPoolOutOfMemoryError|OutOfMemoryError", re.IGNORECASE)),
    ("timeout", re.compile(r"Neo\.ClientError\.Transaction\.TransactionTimedOut")),
)

# Disables the header row and switches to real CSV output, identical between
# sqlite3 and duckdb. Known gap: NULL renders as empty in sqlite3, "NULL" in
# duckdb; to_int_safe() below tolerates that without aborting the run.
SQL_CSV_PREFIX = ".headers off\n.mode csv\n"


def scratch_path(queryclass: str, combo: tuple[str, ...], queryname: str, dbname: str, engine: str) -> Path:
    """Where one experiment's raw output is captured, under STATE.scratch_dir; read
    back for its row count and hash, then deleted."""
    dirpath = STATE.scratch_dir / queryclass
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


def virtuoso_line_to_csv_row(line: str, queryclass: str) -> str:
    if queryclass == "tips":
        return unmake_unitig_node(line)
    elif queryclass == "simple_bubbles":
        elts = line.split()
        if len(elts) != 4:
            raise ValueError(f"Something's wrong. Invalid line format for {queryclass} : {line}")
        return ",".join(map(unmake_unitig_node, elts))
    elif queryclass == "reachability_between_annotations":
        return "not supported"
    raise ValueError(f"Unsupported query class {queryclass}")


def qlever_line_to_csv_row(line: str, queryclass: str) -> str:
    """Convert QLever CSV output line to standardized format."""
    if queryclass == "tips":
        return unmake_unitig_node(line)
    elif queryclass == "simple_bubbles":
        elts = line.split()
        if len(elts) != 4:
            raise ValueError(f"Something's wrong. Invalid line format for {queryclass} : {line}")
        return ",".join(map(unmake_unitig_node, elts))
    elif queryclass == "reachability_between_annotations":
        return "not supported"
    # Default: return line as-is (it's already CSV from --accept text/csv)
    return line.strip()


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
    output_types = STATE.output_types[queryclass]
    # exclude = DIGEST_EXCLUDE[queryclass]  # <digest-exclude>, disabled
    rows = [line for line in text.splitlines() if line.strip()]
    if qtype == "cypher":
        rows = rows[1:]
    elif qtype == "py":
        rows = [py_line_to_csv_row(line) for line in rows]
    elif qtype == "virtuoso.sparql":
        if STATE.virtuoso_docker:
            rows = rows[0:-1]  # Remove the Rows -- time lines
            rows = [line.strip() for line in rows]
            pattern = re.compile(r'_+')
            idx_separator_line = next((i for i, line in enumerate(rows) if pattern.fullmatch(line)), -1)
            if idx_separator_line != -1:
                rows = rows[idx_separator_line+1:]
            else:
                raise ValueError("Unexpected result format")
        else:
            # isql's options leave only the rows
            rows = [line.strip() for line in rows]
            # TODO debug
            # print("QUERY", queryclass)
            # print("ROWS\n", "\n".join(f"{i}:{r}" for i,r in enumerate(rows)), "\n")
            # raise ValueError("not implemented")

        # Now only the actual result lines are in rows
        rows = [virtuoso_line_to_csv_row(line, queryclass) for line in rows]
    elif qtype == "qlever.sparql":
        # QLever with --accept text/csv outputs clean CSV rows
        rows = [line.strip() for line in rows]
        rows = [qlever_line_to_csv_row(line, queryclass) for line in rows]

    rows.sort(key=lambda r: row_sort_key(r, output_types))

    # TODO debug code to be removed: writes the sorted CSV files for debuggining only if the debug dir exists
    from pathlib import Path
    import uuid
    debug_dir = Path("/tmp/debug/sorted")
    if debug_dir.exists():
        debug_dir.mkdir(parents=True, exist_ok=True)
        csv_path = debug_dir / f"{uuid.uuid4().hex}_{queryclass}.csv"
        if rows:
            csv_path.write_text("\n".join(rows) + "\n")
    # TODO end debug code

    sha = _sha256_rows(rows)
    # digest = _sha256_rows([digest_row(r, exclude) for r in rows]) if exclude else sha
    digest = sha
    return len(rows), sha, digest


def save_result(kind: str, raw_path: Path, qtype: str,
                queryclass: str) -> tuple[int, str, str] | tuple[None, None, None]:
    """If the experiment succeeded, post-processes (untimed) the raw captured
    output into (n_rows, sha, digest). Either way, removes the raw file.
    Returns (None, None, None) when there's nothing to read
    (TIMEOUT, ERROR, OOM, DISKFULL)."""
    try:
        if kind == "ok":
            # TODO for debugging, to be removed. Writes the query results only if the debug dir exists
            debug_dir = Path("/tmp/debug/raw")
            if debug_dir.exists():
                debug_dir.mkdir(parents=True, exist_ok=True)
                debug_path = debug_dir / raw_path.name
                shutil.copyfile(raw_path, debug_path)
            # TODO end for debugging

            text = raw_path.read_text() if raw_path.exists() else ""
            return summarize(text, qtype, queryclass)
        return None, None, None
    finally:
        raw_path.unlink(missing_ok=True)


def group_alive(proc: subprocess.Popen) -> bool:
    proc.poll()
    try:
        os.killpg(proc.pid, 0)
    except (ProcessLookupError, PermissionError):
        return False
    return True


def stop_group(proc: subprocess.Popen, grace_s: float) -> bool:
    """Stops proc's whole process group, leader and children alike: SIGTERM,
    then SIGKILL if any is left after `grace_s` (or on a second Ctrl-C).
    Returns whether a Ctrl-C (or a stop signal) cut the wait short."""
    interrupted = False
    try:
        os.killpg(proc.pid, signal.SIGTERM)
        deadline = time.monotonic() + grace_s
        while group_alive(proc) and time.monotonic() < deadline:
            time.sleep(POLL_S)
    except (ProcessLookupError, PermissionError):
        pass
    except KeyboardInterrupt:
        interrupted = True
    try:
        if group_alive(proc):
            os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass
    proc.wait()
    return interrupted


def execute(cmd: list[str], input_text: str | None, raw_out_path: Path,
            env: dict[str, str] | None = None) -> tuple[str, float | None, str | None]:
    """Runs cmd with stdout/stderr redirected straight to temp files next to
    raw_out_path (OS-level, like shell `>`, so capturing output adds no
    overhead to the timed call), polling it instead of blocking so a query
    can be killed early on TIMEOUT rather than only on wall time.
    Returns (kind, ms, stderr) where kind is 'ok'/'timeout'/'oom'/'error'."""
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
            start = time.perf_counter()
            tick = 0
            try:
                while True:
                    try:
                        proc.wait(timeout=POLL_S)
                        break
                    except subprocess.TimeoutExpired:
                        pass
                    elapsed = time.perf_counter() - start
                    if elapsed > STATE.timeout_s:
                        kind = "timeout"
                    if STATE.progress is not None and tick % PROGRESS_EVERY == 0:
                        STATE.progress.draw()
                    tick += 1
                    if kind is not None:
                        if stop_group(proc, KILL_GRACE_S):
                            raise KeyboardInterrupt
                        break
            except BaseException:
                stop_group(proc, KILL_GRACE_S)
                raise
            elapsed_ms = (time.perf_counter() - start) * 1000
    finally:
        if stdin_path is not None:
            stdin_path.unlink(missing_ok=True)

    if kind is None and elapsed_ms > STATE.timeout_s * 1000:
        kind = "timeout"
    if kind is not None:
        err_path.unlink(missing_ok=True)
        return kind, None, None
    stderr_text = err_path.read_text() if err_path.exists() else ""
    err_path.unlink(missing_ok=True)
    if proc.returncode == 0:
        return "ok", elapsed_ms, None
    # a SIGKILL with no message comes from the OOM killer
    if proc.returncode in SIGKILLED and engine_failure("error", stderr_text) == "error":
        return "oom", None, "\n".join(filter(None, (stderr_text.rstrip("\n"),
                                                     "killed by SIGKILL with no message: likely the OOM killer")))
    return "error", None, stderr_text


def finalize(dbname: str, engine: str, queryclass: str, queryname: str, label: str, kind: str,
             ms: float | None, err: str | None, n_rows: int | None = None,
             digest: str | None = None, sha: str | None = None, repetition: int = 1) -> None:
    rest = (n_rows, digest, sha, repetition)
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
            query_text: str, qfile: str, combo: tuple[str, ...] = ()) -> None:
    """Runs a .sql/.cypher query on one engine's CLI."""
    record_query(queryclass, combo, qfile, query_text)
    dbfile = STATE.db_dir / f"{dbname}{ENGINE_SUFFIX[engine]}"
    if not dbfile.exists():
        emit(dbname, engine, queryclass, queryname, label, "ERROR")
        log_error(dbname, engine, queryclass, label, note=f"db file not found: {dbfile}")
        return
    qtype = "cypher" if engine in CYPHER_ENGINES else "sql"
    raw_path = scratch_path(queryclass, combo, queryname, dbname, engine)
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    exec_text = query_text if qtype == "cypher" else SQL_CSV_PREFIX + query_text
    maxdepth = maxdepth_value(STATE.placeholders[queryclass], combo)
    if engine in KUZU_ENGINES and maxdepth is not None:
        exec_text = f"CALL var_length_extend_max_depth={maxdepth};\n" + exec_text
    for repetition in range(1, STATE.repeat + 1):
        if engine == NEO4J_ENGINE:
            note = neo4j_prepare(dbname)
            if note is not None:
                emit(dbname, engine, queryclass, queryname, label, "ERROR", repetition=repetition)
                log_error(dbname, engine, queryclass, label, note=note)
                advance_progress()
                break
            assert STATE.neo4j_server is not None
            cmd = [str(CLIENT_PYTHON), str(CLIENT), STATE.neo4j_server.uri,
                   "--timeout", f"{STATE.timeout_s + NEO4J_TIMEOUT_MARGIN_S:.0f}"]
        else:
            cmd = [*ENGINE_CMD[engine], str(dbfile)]
        kind, ms, err = execute(cmd, exec_text, raw_path)
        if qtype == "cypher" and kind == "ok":
            err = cypher_error(raw_path)
            if err is not None:
                kind, ms = "error", None
        kind = engine_failure(kind, err)
        # a dropped connection gives the dying server a moment to exit
        if (engine == NEO4J_ENGINE and kind in ("error", "timeout") and STATE.neo4j_server is not None
                and STATE.neo4j_server.died_of_oom(5 if "ServiceUnavailable" in (err or "") else 0)):
            kind = "oom"
            err = f"{err or ''}\nthe Neo4j server died; its log ended with:\n{STATE.neo4j_server.log_tail()}"
        n_rows, sha, digest = save_result(kind, raw_path, qtype=qtype, queryclass=queryclass)
        finalize(dbname, engine, queryclass, queryname, label, kind, ms, err, n_rows, digest, sha,
                 repetition)
        advance_progress()
        if kind != "ok":
            break


def run_py(dbname: str, engine: str, queryclass: str, queryname: str, label: str, pyfile: Path,
           args: list[str], combo: tuple[str, ...] = ()) -> None:
    """Runs a .py query on one PY_ENGINES entry: the engines share the script
    and args, only GRAPH_BACKEND in the subprocess env differs (see graph_backend.py)."""
    # Only the environment differs between the engines, so one command
    # line covers them all.
    cmd = [str(PYTHON), str(pyfile), dbname, *args]
    record_py(queryclass, combo, pyfile, cmd)
    if not PYTHON.exists():
        emit(dbname, engine, queryclass, queryname, label, "ERROR")
        log_error(dbname, engine, queryclass, label, note=f"python not found: {PYTHON}")
        return
    existing_pp = os.environ.get("PYTHONPATH", "")
    pythonpath = str(HERE) + (os.pathsep + existing_pp if existing_pp else "")
    env = {**os.environ, "PYTHONPATH": pythonpath, "GRAPH_BACKEND": PY_ENGINES[engine],
           "DBG_DBS_DIR": str(STATE.db_dir)}
    raw_path = scratch_path(queryclass, combo, queryname, dbname, engine)
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    for repetition in range(1, STATE.repeat + 1):
        kind, ms, err = execute(cmd, None, raw_path, env=env)
        kind = engine_failure(kind, err)
        n_rows, sha, digest = save_result(kind, raw_path, qtype="py", queryclass=queryclass)
        finalize(dbname, engine, queryclass, queryname, label, kind, ms, err, n_rows, digest, sha,
                 repetition)
        advance_progress()
        if kind != "ok":
            break


# .sql.sh generators, disabled.
# def run_generator(dbname: str, queryclass: str, queryname: str, label: str, genfile: Path,
#                   args: list[str], combo: tuple[str, ...] = ()) -> None:
#     """Runs the .sql.sh generator itself (not the query) under STATE.timeout_s. A
#     generator hang/failure is reported as TIMEOUT/ERROR for both SQL engines
#     directly, rather than falling through to run_cli("")."""
#     active_engines = [e for e in SQL_ENGINES if e in STATE.selected_engines]
#     if not active_engines:
#         return
#     try:
#         proc = subprocess.run(
#             ["bash", str(genfile), *args],
#             capture_output=True, text=True, timeout=STATE.timeout_s,
#         )
#     except subprocess.TimeoutExpired:
#         for engine in active_engines:
#             emit(dbname, engine, queryclass, queryname, label, "TIMEOUT")
#         return
#     if proc.returncode != 0:
#         for engine in active_engines:
#             emit(dbname, engine, queryclass, queryname, label, "ERROR")
#             log_error(dbname, engine, queryclass, label, proc.stderr,
#                       note=f"generator {genfile.name} failed (exit {proc.returncode})")
#         return
#     qfile = genfile.name[: -len(".sql.sh")] + ".sql"
#     run_cli(dbname, queryclass, queryname, label, proc.stdout, qfile, combo)


def isql_error(raw_path: Path) -> str | None:
    """The query's output if isql reported an error in it, else None."""
    text = raw_path.read_text() if raw_path.exists() else ""
    return text if ISQL_ERROR.search(text) else None


def run_virtuoso(dbname: str, engine: str, queryclass: str, queryname: str, label: str,
                 query_text: str, qfile: str, combo: tuple[str, ...]) -> None:
    """Runs a .virtuoso.sparql query with isql on the block's Virtuoso server."""
    record_query(queryclass, combo, qfile, query_text)
    data_dir = STATE.db_dir / f"{dbname}{ENGINE_SUFFIX[engine]}"
    if not data_dir.is_dir():
        emit(dbname, engine, queryclass, queryname, label, "ERROR")
        log_error(dbname, engine, queryclass, label, note=f"db not found: {data_dir}")
        return
    raw_path = scratch_path(queryclass, combo, queryname, dbname, engine)
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    for repetition in range(1, STATE.repeat + 1):
        note = virtuoso_server_prepare(dbname)
        if note is not None:
            emit(dbname, engine, queryclass, queryname, label, "ERROR", repetition=repetition)
            log_error(dbname, engine, queryclass, label, note=note)
            advance_progress()
            break
        server = STATE.virtuoso_server
        assert server is not None
        kind, ms, err = execute(server.isql_cmd(), query_text, raw_path, env=isql_env())
        # isql prints its errors on stdout, exiting 0 on most of them
        if kind in ("ok", "error"):
            output_error = isql_error(raw_path)
            if output_error is not None:
                kind, ms, err = "error", None, output_error
        kind = engine_failure(kind, err)
        # the query outlives its killed client
        if kind == "timeout":
            STATE.virtuoso_stale = True
        # a dropped connection gives the dying server a moment to exit
        dropped = kind == "error" and LOST_CONNECTION.search(err or "") is not None
        if kind in ("error", "timeout") and server.killed(2 if dropped else 0):
            kind = "oom"
            err = f"{err or ''}\nthe Virtuoso server was killed; its log ended with:\n{server.log_tail()}"
        n_rows, sha, digest = save_result(kind, raw_path, qtype="virtuoso.sparql", queryclass=queryclass)
        finalize(dbname, engine, queryclass, queryname, label, kind, ms, err, n_rows, digest, sha,
                 repetition)
        advance_progress()
        if kind != "ok":
            break


def run_virtuoso_docker(dbname: str, engine: str, queryclass: str, queryname: str, label: str,
                        query_text: str, qfile: str, combo: tuple[str, ...]) -> None:
    """Runs a .virtuoso.sparql query on the Virtuoso container."""
    record_query(queryclass, combo, qfile, query_text)
    container = STATE.virtuoso_container
    if container is None:
        emit(dbname, engine, queryclass, queryname, label, "ERROR")
        log_error(dbname, engine, queryclass, label, note="no Virtuoso container")
        return
    raw_path = scratch_path(queryclass, combo, queryname, dbname, engine)
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    for repetition in range(1, STATE.repeat + 1):
        # Prepare container: ensure running, clear query caches
        note = virtuoso_prepare(dbname)
        if note is not None:
            emit(dbname, engine, queryclass, queryname, label, "ERROR", repetition=repetition)
            log_error(dbname, engine, queryclass, label, note=note)
            advance_progress()
            break

        # Execute query through container's query method
        kind, ms, err = "ok", None, None

        start = time.perf_counter()
        result = container.query(query_text, timeout_s=STATE.timeout_s, query_name=queryname)
        elapsed_ms = (time.perf_counter() - start) * 1000

        # Virtuoso's isql tool always sends returncode 0.
        # To distinguish between error and ok we need to parse stderr
        if "no answer within" in result.stderr:
            # Timeout
            kind = "timeout"
            ms = None
        elif "*** Error" in result.stderr or result.returncode != 0:
            # Virtuoso error or problem with docker
            kind = "error"
            err = result.stderr
            ms = None
        else:
            raw_path.write_text(result.stdout)
            kind = "ok"
            ms = elapsed_ms

        # Process the result
        n_rows, sha, digest = save_result(kind, raw_path, qtype="virtuoso.sparql", queryclass=queryclass)
        finalize(dbname, engine, queryclass, queryname, label, kind, ms, err, n_rows, digest, sha,
                 repetition)
        advance_progress()
        if kind != "ok":
            break


def run_qlever(dbname: str, engine: str, queryclass: str, queryname: str, label: str,
               query_text: str, qfile: str, combo: tuple[str, ...]) -> None:
    """Runs a .qlever.sparql query on the block's QLever server.
    
    QLever commands must be run from the database directory. The workflow is:
    1. Ensure server is running (started by qlever_server context)
    2. Clear cache at start of each query class (handled by qlever_prepare)
    3. Run query with qlever query --accept text/csv
    4. Server is stopped after query class (handled by context manager)
    """
    record_query(queryclass, combo, qfile, query_text)
    data_dir = STATE.db_dir / f"{dbname}{ENGINE_SUFFIX[engine]}"
    if not data_dir.is_dir():
        emit(dbname, engine, queryclass, queryname, label, "ERROR")
        log_error(dbname, engine, queryclass, label, note=f"db not found: {data_dir}")
        return
    raw_path = scratch_path(queryclass, combo, queryname, dbname, engine)
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    
    for repetition in range(1, STATE.repeat + 1):
        note = qlever_prepare(dbname)
        if note is not None:
            emit(dbname, engine, queryclass, queryname, label, "ERROR", repetition=repetition)
            log_error(dbname, engine, queryclass, label, note=note)
            advance_progress()
            break
        
        server = STATE.qlever_server
        assert server is not None
        
        # Write query to a temporary file in the database directory
        # QLever requires the query file to be in the database directory
        import tempfile
        with tempfile.NamedTemporaryFile(mode='w', suffix='.sparql', dir=data_dir, delete=False) as f:
            f.write(query_text)
            query_file = Path(f.name)
        
        try:
            # Execute: qlever query --accept text/csv <query_file>
            # Redirect stdout to raw_path, stderr to /dev/null as requested
            cmd = ["qlever", "query", "--accept", "text/csv", str(query_file)]
            kind, ms, err = execute(cmd, None, raw_path, env=None)
            
            # QLever doesn't indicate errors via returncode in the same way
            # If there's no output and no error, check if it's a valid empty result
            if kind == "ok" and not raw_path.exists():
                # Empty result is valid
                raw_path.write_text("")
            
            n_rows, sha, digest = save_result(kind, raw_path, qtype="qlever.sparql", queryclass=queryclass)
            finalize(dbname, engine, queryclass, queryname, label, kind, ms, err, n_rows, digest, sha,
                     repetition)
        finally:
            # Clean up the temporary query file
            query_file.unlink(missing_ok=True)
        
        advance_progress()
        if kind != "ok":
            break


def lost_query_value(export_status: str) -> str:
    """time.csv's value for a query whose database's export failed with `export_status`:
    OOM and DISKFULL pass through, anything else (a TIMEOUT of the export included) is ERROR."""
    return export_status if export_status in ("OOM", "DISKFULL") else "ERROR"


def run_spec(dbname: str, engine: str, spec: QuerySpec, combo: tuple[str, ...]) -> None:
    """Runs one query spec with one parameter combo on one of its engines,
    appending to STATE.rows (via emit, inside run_cli/run_py). An exception
    raised meanwhile makes the running repetition ERROR, its traceback in errors.log."""
    vals = list(combo)
    label = f"{spec.queryname}[{','.join(vals)}]" if vals else spec.queryname
    lost = STATE.lost_exports.get((dbname, engine))
    if lost is not None:
        emit(dbname, engine, spec.queryclass, spec.queryname, label, lost_query_value(lost[1]), repetition=None)
        return
    n_before = len(STATE.rows)
    try:
        if spec.qtype == "py":
            run_py(dbname, engine, spec.queryclass, spec.queryname, label, spec.path, vals, combo)
        # elif spec.qtype == "generator":  # .sql.sh generators, disabled
        #     run_generator(dbname, spec.queryclass, spec.queryname, label, spec.path, vals, combo)
        elif spec.qtype == "virtuoso.sparql":
            text = spec.path.read_text()
            if vals:
                for ph, v in zip(STATE.placeholders[spec.queryclass], vals):
                    v1 = v.replace("'", "")
                    v1 = v1.replace('"', '\\"')
                    text = text.replace(ph, v1)
            run = run_virtuoso_docker if STATE.virtuoso_docker else run_virtuoso
            run(dbname, engine, spec.queryclass, spec.queryname, label, text, spec.path.name, combo)
        elif spec.qtype == "qlever.sparql":
            text = spec.path.read_text()
            if vals:
                for ph, v in zip(STATE.placeholders[spec.queryclass], vals):
                    v1 = v.replace("'", "")
                    v1 = v1.replace('"', '\\"')
                    text = text.replace(ph, v1)
            run_qlever(dbname, engine, spec.queryclass, spec.queryname, label, text, spec.path.name, combo)
        else:
            text = spec.path.read_text()
            if vals:
                for ph, v in zip(STATE.placeholders[spec.queryclass], vals):
                    text = text.replace(ph, v)
            run_cli(dbname, engine, spec.queryclass, spec.queryname, label, text, spec.path.name, combo)
    except Exception:
        repetition = len(STATE.rows) - n_before + 1
        if repetition <= STATE.repeat:
            emit(dbname, engine, spec.queryclass, spec.queryname, label, "ERROR", repetition=repetition)
        log_error(dbname, engine, spec.queryclass, label, traceback.format_exc(),
                  note="an exception in the benchmark while running this query; the run went on")

# --- warm-up -------------------------------------------------------------------

def warm_up(engines: list[str], virtuoso_docker: bool = False) -> None:
    """Runs each selected engine's binaries once, untimed, so that none pays
    for reading them (from NFS, in full mode) in its first timed run; warns about any that fails."""
    commands: dict[str, list[tuple[list[str], str | None]]] = {
        "sqlite3": [(["sqlite3", ":memory:", "SELECT 1;"], None)],
        **{e: [([*cli, ":memory:", "-c", "SELECT 1"], None)] for e, cli in DUCKDB_CLI.items()},
        # "kuzu": [(["kuzu", "-m", "csv", "-s", "-b"], "RETURN 1;")],  # Kùzu, disabled
        "lbug": [(["lbug", "-m", "csv", "-s", "-b"], "RETURN 1;")],
        NEO4J_ENGINE: [([str(CLIENT_PYTHON), "-c", "import neo4j"], None),
                       ([str(JAVA_HOME / "bin" / "java"), "-version"], None)],
        # both exit nonzero when merely started, hence a plain read
        "virtuoso": [(["sh", "-c", 'cat "$0" "$1" > /dev/null', str(VIRTUOSO_T), str(ISQL)], None)],
    }
    if virtuoso_docker:
        commands["virtuoso"] = [(["docker", "--version"], None)]
    py = [([str(PYTHON), "-c", "import networkx, networkdisk, vizitig"], None)]
    for engine in engines:
        for cmd, stdin in commands.get(engine, py if engine in PY_ENGINES else []):
            try:
                done = subprocess.run(cmd, input=stdin, capture_output=True, text=True, timeout=300)
                failed = done.returncode != 0
            except (OSError, subprocess.SubprocessError):
                failed = True
            if failed:
                print(yellow(f"! warm-up of {engine} failed: {' '.join(cmd)}"))


# --- cache eviction ----------------------------------------------------------


# seconds between two renewals of sudo's credentials while `purge` needs them
SUDO_KEEPALIVE_S = 60
SIDECAR_SUFFIXES = ("-wal", "-shm", ".wal")


def engine_data_files(engine: str, dbname: str) -> list[Path]:
    """The existing files and directories `engine` reads its data from for `dbname`."""
    if engine in PY_ENGINES:
        mains = [STATE.db_dir / f"{dbname}{SIGNED_SQLITE_SUFFIX}"]
    elif engine == "virtuoso" and STATE.virtuoso_docker:
        # Virtuoso uses a directory, not a file with extension
        virtuoso_dir = STATE.db_dir / VIRTUOSO_DATABASES_DIR / dbname
        return [virtuoso_dir] if virtuoso_dir.is_dir() else []
    else:
        mains = [STATE.db_dir / f"{dbname}{ENGINE_SUFFIX[engine]}"]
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
    """Sets STATE.eviction and STATE.eviction_note; on macOS, asks for the sudo password
    once and keeps the credentials alive for the rest of the run."""
    if not evict:
        STATE.eviction, STATE.eviction_note = None, "off (--no-evict)"
    elif sys.platform == "linux":
        STATE.eviction, STATE.eviction_note = "fadvise", "per file (posix_fadvise DONTNEED)"
    elif sys.platform != "darwin":
        STATE.eviction, STATE.eviction_note = None, f"unavailable (no method on {sys.platform})"
    elif shutil.which("purge") is None and not Path("/usr/sbin/purge").exists():
        STATE.eviction, STATE.eviction_note = None, "unavailable (no purge command)"
    else:
        cached = _sudo("-v")
        if cached is not None and cached.returncode == 0:
            authorized = True
        elif not sys.stdin.isatty():
            authorized, STATE.eviction_note = False, "unavailable (sudo purge needs a password, and there is no terminal)"
        else:
            print(bold("Starting each engine cold runs `sudo purge`: sudo asks for your password once."))
            try:
                authorized = subprocess.run(["sudo", "-v"]).returncode == 0
            except KeyboardInterrupt:
                print()
                sys.exit(130)
            STATE.eviction_note = "" if authorized else "unavailable (sudo -v failed)"
        if authorized:
            threading.Thread(target=_keep_sudo_alive, daemon=True).start()
            STATE.eviction, STATE.eviction_note = "purge", "sudo purge (whole cache)"
    if STATE.eviction is None and evict:
        print(yellow(f"! cache eviction {STATE.eviction_note}: engines may start warm"))


def evict(engine: str, dbname: str) -> None:
    """Drops `engine`'s data for `dbname` from the OS page cache (or, with
    purge, the whole cache); a failure is warned about and logged, never fatal."""
    if STATE.eviction is None:
        return
    reason = None
    if STATE.eviction == "purge":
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
                    # TODO Je ne sais pas si l'optimisation système marche pour virtuoso avec docker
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
        append_eviction_failure(STATE.env_log, dbname, engine, reason)


# --- Neo4j's server -------------------------------------------------------------

def neo4j_failed(dbname: str, what: str, detail: str) -> str:
    """Logs, once, a failure of the Neo4j server on `dbname`, and returns the
    note each query it leaves without a server gets."""
    warn(f"! the Neo4j server on {dbname} {what} (see errors.log)")
    STATE.errlog.write(f"===== NEO4J SERVER | {dbname} | {what} =====\n{detail.rstrip()}\n\n")
    STATE.errlog.flush()
    return f"no Neo4j server: it {what} (see the NEO4J SERVER entry above)"


@contextmanager
def neo4j_server(dbname: str) -> Iterator[None]:
    """Runs a server on dbs/<dbname>.neo4j for the duration of the block, if
    that export exists; a server that does not start leaves STATE.neo4j_server None."""
    STATE.neo4j_failure = ""
    data_dir = STATE.db_dir / f"{dbname}{ENGINE_SUFFIX[NEO4J_ENGINE]}"
    if not data_dir.is_dir():
        yield
        return
    assert STATE.neo4j_memory is not None
    server = Neo4jServer(data_dir, memory=STATE.neo4j_memory,
                         transaction_timeout_s=STATE.timeouts.max_s() + NEO4J_TIMEOUT_MARGIN_S,
                         work_parent=STATE.scratch_dir)
    try:
        try:
            server.start()
            STATE.neo4j_server = server
        except Neo4jError as exc:
            STATE.neo4j_failure = neo4j_failed(dbname, "did not start", str(exc))
        yield
    finally:
        STATE.neo4j_server = None
        server.close()


def neo4j_restart(dbname: str) -> None:
    """Restarts the block's server, untimed, if it runs; one that does not
    restart leaves STATE.neo4j_server None."""
    server = STATE.neo4j_server
    if server is None:
        return
    if not server.alive():
        neo4j_failed(dbname, "died, and was restarted", f"its log ended with:\n{server.log_tail()}")
    try:
        server.restart()
    except Neo4jError as exc:
        STATE.neo4j_server = None
        STATE.neo4j_failure = neo4j_failed(dbname, "did not restart", str(exc))


def neo4j_prepare(dbname: str) -> str | None:
    """Gets the block's server ready for a timed run, untimed: running
    (restarted if it died), no transaction left, no GDS projection left,
    query caches cleared. None if ready, else why not."""
    server = STATE.neo4j_server
    if server is None:
        return STATE.neo4j_failure or "no Neo4j server"
    if not server.alive():
        neo4j_failed(dbname, "died, and was restarted", f"its log ended with:\n{server.log_tail()}")
        try:
            server.restart()
        except Neo4jError as exc:
            STATE.neo4j_server = None
            STATE.neo4j_failure = neo4j_failed(dbname, "did not restart", str(exc))
            return STATE.neo4j_failure
    if not server.end_transactions():
        return "transactions of earlier runs were still running on the Neo4j server"
    dropped = server.query(GDS_DROP_ALL)
    if dropped.returncode != 0:
        return f"could not drop the GDS projections (install/gds.sh?): {dropped.stderr.strip()}"
    cleared = server.query("CALL db.clearQueryCaches()")
    if cleared.returncode != 0:
        return f"could not clear the Neo4j query caches: {cleared.stderr.strip()}"
    return None


# --- Virtuoso's server ----------------------------------------------------------

def virtuoso_server_failed(dbname: str, what: str, detail: str) -> str:
    """Logs, once, a failure of the Virtuoso server on `dbname`, and returns the
    note each query it leaves without a server gets."""
    warn(f"! the Virtuoso server on {dbname} {what} (see errors.log)")
    STATE.errlog.write(f"===== VIRTUOSO SERVER | {dbname} | {what} =====\n{detail.rstrip()}\n\n")
    STATE.errlog.flush()
    return f"no Virtuoso server: it {what} (see the VIRTUOSO SERVER entry above)"


@contextmanager
def virtuoso_server(dbname: str) -> Iterator[None]:
    """Runs a server on dbs/<dbname>.virtuoso for the duration of the block, if
    that export exists; a server that does not start leaves STATE.virtuoso_server None."""
    STATE.virtuoso_failure, STATE.virtuoso_stale = "", False
    data_dir = STATE.db_dir / f"{dbname}{ENGINE_SUFFIX['virtuoso']}"
    if not data_dir.is_dir():
        yield
        return
    assert STATE.virtuoso_memory is not None
    server = VirtuosoServer(data_dir, memory=STATE.virtuoso_memory, checkpoint=False,
                            work_parent=STATE.scratch_dir)
    try:
        try:
            server.start()
            STATE.virtuoso_server = server
        except VirtuosoServerError as exc:
            STATE.virtuoso_failure = virtuoso_server_failed(dbname, "did not start", str(exc))
        yield
    finally:
        STATE.virtuoso_server = None
        server.close()


def virtuoso_server_restart(dbname: str) -> None:
    """Restarts the block's server, untimed, if it runs; one that does not
    restart leaves STATE.virtuoso_server None."""
    server = STATE.virtuoso_server
    if server is None:
        return
    if not server.alive():
        virtuoso_server_failed(dbname, "died, and was restarted", f"its log ended with:\n{server.log_tail()}")
    try:
        server.restart()
        STATE.virtuoso_stale = False
    except VirtuosoServerError as exc:
        STATE.virtuoso_server = None
        STATE.virtuoso_failure = virtuoso_server_failed(dbname, "did not restart", str(exc))


def virtuoso_server_prepare(dbname: str) -> str | None:
    """Gets the block's server ready for a timed run, untimed: running, and
    restarted if it died or a query that timed out may still run on it.
    None if ready, else why not."""
    server = STATE.virtuoso_server
    if server is None:
        return STATE.virtuoso_failure or "no Virtuoso server"
    if not server.alive() or STATE.virtuoso_stale:
        virtuoso_server_restart(dbname)
        if STATE.virtuoso_server is None:
            return STATE.virtuoso_failure
    return None


# --- Virtuoso server management (Docker, benchmark_test.py --docker) ------------

def virtuoso_failed(dbname: str, what: str, detail: str) -> str:
    """Logs, once, a failure of the Virtuoso container on `dbname`, and returns the
    note each query it leaves without a container gets."""
    warn(f"! the Virtuoso container on {dbname} {what} (see errors.log)")
    STATE.errlog.write(f"===== VIRTUOSO CONTAINER | {dbname} | {what} =====\n{detail.rstrip()}\n\n")
    STATE.errlog.flush()
    return f"no Virtuoso container: it {what} (see the VIRTUOSO CONTAINER entry above)"


@contextmanager
def virtuoso_container(dbname: str) -> Iterator[None]:
    """Runs a container on dbs/virtuoso_dbs/<dbname> for the duration of the block, if
    that database exists; a container that does not start leaves STATE.virtuoso_container None.

    Containers should be created beforehand using create_virtuoso_containers.py.
    """
    STATE.virtuoso_failure = ""
    # Check for database directory (created by create_virtuoso_containers.py)
    data_dir = VIRTUOSO_DATABASES_DIR / dbname
    if not data_dir.is_dir():
        yield
        return
    container_name = f"virtuoso_{dbname}"
    container = VirtuosoContainer(data_dir, container_name=container_name)
    try:
        try:
            container.start()
            STATE.virtuoso_container = container
        except VirtuosoError as exc:
            STATE.virtuoso_failure = virtuoso_failed(dbname, "did not start", str(exc))
        yield
    finally:
        STATE.virtuoso_container = None
        container.close()


def virtuoso_restart(dbname: str) -> None:
    """Restarts the block's container, untimed, if it runs; one that does not
    restart leaves STATE.virtuoso_container None."""
    container = STATE.virtuoso_container
    if container is None:
        return
    if not container.alive():
        virtuoso_failed(dbname, "died, and was restarted", f"its log ended with:\n{container.log_tail()}")
    try:
        container.restart()
    except VirtuosoError as exc:
        STATE.virtuoso_container = None
        STATE.virtuoso_failure = virtuoso_failed(dbname, "did not restart", str(exc))


def virtuoso_prepare(dbname: str) -> str | None:
    """Gets the block's container ready for a timed run, untimed: running
    (restarted if it died), query caches cleared. None if ready, else the reason why not ready."""
    container = STATE.virtuoso_container
    if container is None:
        return STATE.virtuoso_failure or "no Virtuoso container"
    if not container.alive():
        virtuoso_failed(dbname, "died, and was restarted", f"its log ended with:\n{container.log_tail()}")
        try:
            container.restart()
        except VirtuosoError as exc:
            STATE.virtuoso_container = None
            STATE.virtuoso_failure = virtuoso_failed(dbname, "did not restart", str(exc))
            return STATE.virtuoso_failure
    # Clear Virtuoso query caches
    cleared = container.query("DB.DBA.SPARQL.CLEAR_CACHE();")
    if cleared.returncode != 0:
        return f"could not clear the Virtuoso query caches: {cleared.stderr.strip()}"
    # Force checkpoint to ensure caches are persisted as cleared
    checkpoint = container.query("CHECKPOINT;")
    if checkpoint.returncode != 0:
        return f"CHECKPOINT failed: {checkpoint.stderr.strip()}"
    return None


# --- QLever's server -------------------------------------------------------------

def qlever_server_failed(dbname: str, what: str, detail: str) -> str:
    """Logs, once, a failure of the QLever server on `dbname`, and returns the
    note each query it leaves without a server gets."""
    warn(f"! the QLever server on {dbname} {what} (see errors.log)")
    STATE.errlog.write(f"===== QLEVER SERVER | {dbname} | {what} =====\n{detail.rstrip()}\n\n")
    STATE.errlog.flush()
    return f"no QLever server: it {what} (see the QLEVER SERVER entry above)"


@contextmanager
def qlever_server(dbname: str) -> Iterator[None]:
    """Runs a server on dbs/<dbname>.qlever/ for the duration of the block, if
    that export exists; a server that does not start leaves STATE.qlever_server None."""
    STATE.qlever_failure = ""
    data_dir = STATE.db_dir / f"{dbname}{ENGINE_SUFFIX[QLEVER_ENGINE]}"
    if not data_dir.is_dir():
        yield
        return
    server = QLeverServer(data_dir)
    try:
        try:
            server.start()
            STATE.qlever_server = server
        except QLeverError as exc:
            STATE.qlever_failure = qlever_server_failed(dbname, "did not start", str(exc))
        yield
    finally:
        STATE.qlever_server = None
        server.close()


def qlever_server_restart(dbname: str) -> None:
    """Restarts the block's server, untimed, if it runs; one that does not
    restart leaves STATE.qlever_server None."""
    server = STATE.qlever_server
    if server is None:
        return
    if not server.alive():
        qlever_server_failed(dbname, "died, and was restarted", f"its log ended with:\n{server.log_tail()}")
    try:
        server.restart()
    except QLeverError as exc:
        STATE.qlever_server = None
        STATE.qlever_failure = qlever_server_failed(dbname, "did not restart", str(exc))


def qlever_prepare(dbname: str) -> str | None:
    """Gets the block's server ready for a timed run, untimed: running,
    restarted if it died, and query caches cleared. None if ready, else why not."""
    server = STATE.qlever_server
    if server is None:
        return STATE.qlever_failure or "no QLever server"
    if not server.alive():
        qlever_server_restart(dbname)
        if STATE.qlever_server is None:
            return STATE.qlever_failure
    # Clear QLever query cache
    if not server.clear_cache():
        return "could not clear the QLever query cache"
    return None


# Rows of one graph, by (query class, combo): what print_section compares.
Sections = dict[tuple[str, tuple[str, ...]], list[Row]]


def _engine_specs(engine: str, specs: list[QuerySpec],
                  class_combos: dict[str, list[tuple[str, ...]]]) -> dict[str, list[QuerySpec]]:
    return {queryclass: [s for s in specs if s.queryclass == queryclass and engine in s.engines]
            for queryclass in class_combos}


def _n_queries(engine_specs: dict[str, list[QuerySpec]], class_combos: dict[str, list[tuple[str, ...]]]) -> int:
    return sum(len(combos) * len(engine_specs[qc]) for qc, combos in class_combos.items())


def engine_has_queries(engine: str, specs: list[QuerySpec], class_combos: dict[str, list[tuple[str, ...]]]) -> bool:
    """Whether `engine` has a query to run on a graph whose combos are `class_combos`."""
    return _n_queries(_engine_specs(engine, specs, class_combos), class_combos) > 0


def run_engine_block(dbname: str, engine: str, specs: list[QuerySpec],
                     class_combos: dict[str, list[tuple[str, ...]]],
                     class_groups: dict[str, dict[tuple[str, ...], str]], sections: Sections) -> None:
    """Runs every query of every class on one engine and one graph, in class
    then combo order, each under its (class, group)'s timeout, adding the rows
    to `sections`. Each class starts cold: on a restarted Neo4j/Virtuoso
    server, then with the engine's data evicted."""
    engine_specs = _engine_specs(engine, specs, class_combos)
    n_queries = _n_queries(engine_specs, class_combos)
    if n_queries == 0:
        return
    lost = (dbname, engine) in STATE.lost_exports
    if lost:
        stage, status = STATE.lost_exports[(dbname, engine)]
        log_error(dbname, engine, "(all)", "(all)", value=lost_query_value(status),
                  note=f"no database: its {stage} export failed ({status}); its {n_queries} queries are not run")
    # TODO: @Rémi below, the 'and not lost' condition was added after adding the virtuoso container case
    #      Maybe that condition applies also to virtuoso
    with neo4j_server(dbname) if engine == NEO4J_ENGINE and not lost else \
            virtuoso_container(dbname) if engine == "virtuoso" and STATE.virtuoso_docker else \
            virtuoso_server(dbname) if engine == "virtuoso" and not lost else \
            qlever_server(dbname) if engine == QLEVER_ENGINE and not lost else nullcontext():
        STATE.progress = Progress(engine, dbname, n_queries * STATE.repeat, time.perf_counter())
        STATE.progress.start()
        fresh = True
        for queryclass, combos in class_combos.items():
            if not combos or not engine_specs[queryclass]:
                continue
            if engine == NEO4J_ENGINE and not fresh and not lost:
                neo4j_restart(dbname)
            # TODO @Rémi 'and not lost' needed as well ?
            elif engine == "virtuoso" and STATE.virtuoso_docker and not fresh:
                virtuoso_restart(dbname)
            elif engine == "virtuoso" and not fresh and not lost:
                virtuoso_server_restart(dbname)
            elif engine == QLEVER_ENGINE and not fresh and not lost:
                qlever_server_restart(dbname)
            fresh = False
            if not lost:
                evict(engine, dbname)
            for combo in combos:
                STATE.group = class_groups[queryclass][combo]
                STATE.timeout_s = STATE.timeouts.for_query(queryclass, STATE.group)
                n_before = len(STATE.rows)
                for spec in engine_specs[queryclass]:
                    after = STATE.progress.done + STATE.repeat
                    run_spec(dbname, engine, spec, combo)
                    STATE.progress.done = after
                    STATE.progress.draw()
                sections.setdefault((queryclass, combo), []).extend(STATE.rows[n_before:])
        STATE.progress = None
    if USE_COLOR:
        print()
