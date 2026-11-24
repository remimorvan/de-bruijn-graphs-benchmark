"""Running the queries: each run of a query on an engine, timed and hashed,
the cache eviction that starts each query cold, Neo4j's server, and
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
import tempfile
import threading
import time
import traceback
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterator

from utils.console import PROGRESS_EVERY, USE_COLOR, Progress, advance_progress, bold, warn, yellow
from utils.engines import (CYPHER_ENGINES, DUCKDB_CLI, DUCKPGQ_ENGINE, ENGINE_CMD, ENGINE_SUFFIX, KUZU_ENGINES, NEO4J_ENGINE, NEO4J_TIMEOUT_MARGIN_S, PY_ENGINES,
                           QLEVER_ENGINE, QLEVER_TIMEOUT_MARGIN_S, SIGNED_SQLITE_SUFFIX, SOUFFLE,
                           SOUFFLE_ENGINE, SOUFFLE_ENGINES, SOUFFLE_INCLUDE_DIR, SOUFFLE_INTERPRETED_ENGINE,
                           SOUFFLE_SCHEMA,
                           cap_args, cap_prefix, duckpgq_problem, souffle_threads)
from utils.environment import append_eviction_failure
from utils.neo4j_server import CLIENT, CLIENT_PYTHON, JAVA_HOME, Neo4jError, Neo4jServer, GDS_DROP_ALL, is_gds_query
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
# curl's errors when no server answers: cannot connect, empty reply
CURL_NO_SERVER = re.compile(r"^curl: \((7|52)\)", re.M)

# kind of a failure that the engine itself reports, by its error message; "memlimit": it ran out of
# the memory it may use, as opposed to "oom", a process killed by the kernel's OOM killer
ENGINE_FAILURES = (
    ("diskfull", re.compile(r"No space left on device|database or disk is full")),
    ("memlimit", re.compile(r"Buffer manager exception: Unable to allocate memory|out of memory|\bMemoryError\b"
                            r"|MemoryPoolOutOfMemoryError|OutOfMemoryError"
                            r"|Memory required to run .* exceeds available memory"
                            r"|Exceeded \d+ bytes in transitive temp memory"
                            r"|Insufficient memory for merging"
                            r"|Tried to allocate .* but only .* available|std::bad_alloc", re.IGNORECASE)),
    ("timeout", re.compile(r"Neo\.ClientError\.Transaction\.TransactionTimedOut"
                           r'|"exception":\s*"Operation timed out')),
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


def tsv_line_to_csv_row(line: str) -> str:
    """A row of a Soufflé output file (tab-separated, unquoted) as a CSV row."""
    buf = io.StringIO()
    csv.writer(buf, lineterminator="").writerow(line.split("\t"))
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
        return line
    elif queryclass == "bicoloured_bubbles":
        elts = line.split()
        if len(elts) != 3:
            raise ValueError(f"Something's wrong. Invalid line format for {queryclass} : {line}")
        return ",".join(map(unmake_unitig_node, elts[:-1])) + "," + elts[-1]
    raise ValueError(f"Unsupported query class {queryclass}")


def qlever_line_to_csv_row(line: str, queryclass: str) -> str:
    """Convert QLever CSV output line to standardized format."""
    if queryclass == "tips":
        return unmake_unitig_node(line)
    elif queryclass == "simple_bubbles":
        elts = line.split(",")
        if len(elts) != 4:
            raise ValueError(f"Something's wrong. Invalid line format for {queryclass} : {line}")
        return ",".join(map(unmake_unitig_node, elts))
    elif queryclass == "reachability_between_annotations":
        return line
    # Default: return line as-is (it's already CSV from --accept text/csv)
    return line.strip()


def row_sort_key(row: str, output_types: list[str]) -> tuple[tuple[int, int | str] | str, ...]:
    """Declared-type prefix (numeric where declared int) plus any undeclared
    trailing fields raw -- never drops a field, or rows tying on the declared
    columns would fall back to input order, which differs between engines."""
    fields = next(csv.reader([row]))
    typed = tuple(to_int_safe(f) if t == "int" else (0, f) for f, t in zip(fields, output_types))
    return typed + tuple(fields[len(output_types):])


def _sha256_rows(rows: list[str]) -> str:
    return hashlib.sha256(("\n".join(rows) + ("\n" if rows else "")).encode()).hexdigest()


def summarize(text: str, qtype: str, queryclass: str) -> tuple[int, str]:
    """Normalizes raw query output into sorted CSV rows (see row_sort_key) and
    returns (n_rows, sha) -- sha over every column, recorded in result.csv and
    used to check engines agree. The rows themselves are not kept."""
    output_types = STATE.output_types[queryclass]
    rows = [line for line in text.splitlines() if line.strip()]
    if qtype == "cypher":
        rows = rows[1:]
    elif qtype == "py":
        rows = [py_line_to_csv_row(line) for line in rows]
    elif qtype == "dl":
        rows = [tsv_line_to_csv_row(line) for line in rows]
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
        rows = rows[1:]
        rows = [line.strip() for line in rows]
        rows = [qlever_line_to_csv_row(line, queryclass) for line in rows]      

    rows.sort(key=lambda r: row_sort_key(r, output_types))

    # TODO debug code to be removed: writes the sorted CSV files for debuggining only if the debug dir exists
    # from pathlib import Path
    # import uuid
    # debug_dir = Path("/tmp/debug/sorted")
    # if debug_dir.exists():
    #     debug_dir.mkdir(parents=True, exist_ok=True)
    #     csv_path = debug_dir / f"{uuid.uuid4().hex}_{queryclass}.csv"
    #     if rows:
    #         csv_path.write_text("\n".join(rows) + "\n")
    # TODO end debug code

    return len(rows), _sha256_rows(rows)


def save_result(kind: str, raw_path: Path, qtype: str,
                queryclass: str) -> tuple[int, str] | tuple[None, None]:
    """If the experiment succeeded, post-processes (untimed) the raw captured
    output into (n_rows, sha). Either way, removes the raw file.
    Returns (None, None) when there's nothing to read
    (TIMEOUT, ERROR, OOM, MEMLIMIT, DISKFULL)."""
    try:
        if kind == "ok":
            # TODO for debugging, to be removed. Writes the query results only if the debug dir exists
            # debug_dir = Path("/tmp/debug/raw")
            # if debug_dir.exists():
            #     debug_dir.mkdir(parents=True, exist_ok=True)
            #     debug_path = debug_dir / raw_path.name
            #     shutil.copyfile(raw_path, debug_path)
            # TODO end for debugging

            text = raw_path.read_text() if raw_path.exists() else ""
            return summarize(text, qtype, queryclass)
        return None, None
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
            env: dict[str, str] | None = None,
            timeout_s: float | None = None) -> tuple[str, float | None, str | None]:
    """Runs cmd with stdout/stderr redirected straight to temp files next to
    raw_out_path (OS-level, like shell `>`, so capturing output adds no
    overhead to the timed call), polling it instead of blocking so a query
    can be killed early on TIMEOUT rather than only on wall time.
    The timeout is `timeout_s`, by default the query's (STATE.timeout_s).
    Returns (kind, ms, stderr) where kind is 'ok'/'timeout'/'oom'/'error'."""
    limit_s = STATE.timeout_s if timeout_s is None else timeout_s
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
                    if elapsed > limit_s:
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

    if kind is None and elapsed_ms > limit_s * 1000:
        kind = "timeout"
    if kind is not None:
        err_path.unlink(missing_ok=True)
        return kind, None, None
    stderr_text = err_path.read_text() if err_path.exists() else ""
    err_path.unlink(missing_ok=True)
    if proc.returncode == 0:
        return "ok", elapsed_ms, None
    # a SIGKILL comes from the OOM killer, unless the engine said its disk was full
    if proc.returncode in SIGKILLED and engine_failure("error", stderr_text) != "diskfull":
        return "oom", None, "\n".join(filter(None, (stderr_text.rstrip("\n"),
                                                     "killed by SIGKILL: likely the OOM killer")))
    return "error", None, stderr_text


def finalize(dbname: str, engine: str, queryclass: str, queryname: str, label: str, kind: str,
             ms: float | None, err: str | None, n_rows: int | None = None,
             sha: str | None = None, repetition: int = 1,
             compile_ms: int | None = None, exec_ms: int | None = None) -> None:
    rest = (n_rows, sha, repetition, compile_ms, exec_ms)
    if kind == "timeout":
        emit(dbname, engine, queryclass, queryname, label, "TIMEOUT", *rest)
    elif kind in ("oom", "memlimit", "diskfull"):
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
    """'memlimit' or 'diskfull' for an error the engine reports as one, else kind."""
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
    exec_text = cap_prefix(engine) + exec_text
    for repetition in range(1, STATE.repeat + 1):
        if engine == NEO4J_ENGINE:
            note = prepare_server(NEO4J_SERVER, dbname)
            if note is not None:
                emit(dbname, engine, queryclass, queryname, label, "ERROR", repetition=repetition)
                log_error(dbname, engine, queryclass, label, note=note)
                advance_progress()
                break
            assert isinstance(STATE.server, Neo4jServer)
            cmd = [str(CLIENT_PYTHON), str(CLIENT), STATE.server.uri,
                   "--timeout", f"{STATE.timeout_s + NEO4J_TIMEOUT_MARGIN_S:.0f}"]
        else:
            cmd = [*ENGINE_CMD[engine], *cap_args(engine), str(dbfile)]
        kind, ms, err = execute(cmd, exec_text, raw_path)
        if qtype == "cypher" and kind == "ok":
            err = cypher_error(raw_path)
            if err is not None:
                kind, ms = "error", None
        kind = engine_failure(kind, err)
        # a dropped connection gives the dying server a moment to exit
        server = STATE.server
        if engine == NEO4J_ENGINE and kind in ("error", "timeout", "memlimit") and isinstance(server, Neo4jServer):
            death = server.died_of_oom(5 if "ServiceUnavailable" in (err or "") else 0)
            if death is not None:
                kind = death
                err = f"{err or ''}\nthe Neo4j server died; its log ended with:\n{server.log_tail()}"
        n_rows, sha = save_result(kind, raw_path, qtype=qtype, queryclass=queryclass)
        finalize(dbname, engine, queryclass, queryname, label, kind, ms, err, n_rows, sha,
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
        n_rows, sha = save_result(kind, raw_path, qtype="py", queryclass=queryclass)
        finalize(dbname, engine, queryclass, queryname, label, kind, ms, err, n_rows, sha,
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
        note = prepare_server(VIRTUOSO_SERVER, dbname)
        if note is not None:
            emit(dbname, engine, queryclass, queryname, label, "ERROR", repetition=repetition)
            log_error(dbname, engine, queryclass, label, note=note)
            advance_progress()
            break
        server = STATE.server
        assert isinstance(server, VirtuosoServer)
        kind, ms, err = execute(server.isql_cmd(), query_text, raw_path, env=isql_env())
        # isql prints its errors on stdout, exiting 0 on most of them
        if kind in ("ok", "error"):
            output_error = isql_error(raw_path)
            if output_error is not None:
                kind, ms, err = "error", None, output_error
        kind = engine_failure(kind, err)
        # the query outlives its killed client
        if kind == "timeout":
            STATE.server_stale = True
        # a dropped connection gives the dying server a moment to exit
        dropped = kind == "error" and LOST_CONNECTION.search(err or "") is not None
        if kind in ("error", "timeout", "memlimit") and server.killed(2 if dropped else 0):
            kind = "oom"
            err = f"{err or ''}\nthe Virtuoso server was killed; its log ended with:\n{server.log_tail()}"
        n_rows, sha = save_result(kind, raw_path, qtype="virtuoso.sparql", queryclass=queryclass)
        finalize(dbname, engine, queryclass, queryname, label, kind, ms, err, n_rows, sha,
                 repetition)
        advance_progress()
        if kind != "ok":
            break


def run_virtuoso_docker(dbname: str, engine: str, queryclass: str, queryname: str, label: str,
                        query_text: str, qfile: str, combo: tuple[str, ...]) -> None:
    """Runs a .virtuoso.sparql query on the Virtuoso container."""
    record_query(queryclass, combo, qfile, query_text)
    container = STATE.server
    if not isinstance(container, VirtuosoContainer):
        emit(dbname, engine, queryclass, queryname, label, "ERROR")
        log_error(dbname, engine, queryclass, label, note="no Virtuoso container")
        return
    raw_path = scratch_path(queryclass, combo, queryname, dbname, engine)
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    for repetition in range(1, STATE.repeat + 1):
        # Prepare container: ensure running, clear query caches
        note = prepare_server(VIRTUOSO_CONTAINER, dbname)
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
        n_rows, sha = save_result(kind, raw_path, qtype="virtuoso.sparql", queryclass=queryclass)
        finalize(dbname, engine, queryclass, queryname, label, kind, ms, err, n_rows, sha,
                 repetition)
        advance_progress()
        if kind != "ok":
            break


def run_qlever(dbname: str, engine: str, queryclass: str, queryname: str, label: str,
               query_text: str, qfile: str, combo: tuple[str, ...],
               view_name: str | None = None, view_text: str | None = None) -> None:
    """Runs a .qlever.sparql query with curl on the block's QLever server. With a
    `view_name`/`view_text` (the class's <qlever_view>), each repetition also writes
    the materialized view before the query and deletes it after, and the recorded
    time is the sum of the three steps."""
    record_query(queryclass, combo, qfile, query_text)
    if view_text is not None:
        assert view_name is not None
        record_query(queryclass, combo, f"{qfile}.view.sparql", view_text)
    data_dir = STATE.db_dir / f"{dbname}{ENGINE_SUFFIX[engine]}"
    if not data_dir.is_dir():
        emit(dbname, engine, queryclass, queryname, label, "ERROR")
        log_error(dbname, engine, queryclass, label, note=f"db not found: {data_dir}")
        return
    raw_path = scratch_path(queryclass, combo, queryname, dbname, engine)
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    for repetition in range(1, STATE.repeat + 1):
        note = prepare_server(QLEVER_SERVER, dbname)
        if note is not None:
            emit(dbname, engine, queryclass, queryname, label, "ERROR", repetition=repetition)
            log_error(dbname, engine, queryclass, label, note=note)
            advance_progress()
            break
        server = STATE.server
        assert isinstance(server, QLeverServer)
        # the steps of one timed run, sharing one time budget: write the view,
        # run the query, delete the view (the delete always runs, so a failed
        # query leaves no view behind for the next repetition)
        budget_s = STATE.timeout_s + QLEVER_TIMEOUT_MARGIN_S
        steps: list[tuple[str, list[str], str | None, Path]] = []
        if view_name is not None:
            steps.append(("create", server.view_write_cmd(view_name, budget_s), view_text,
                          raw_path.parent / (raw_path.name + ".view-create")))
        steps.append(("query", server.curl_cmd(budget_s), query_text, raw_path))
        if view_name is not None:
            steps.append(("drop", server.view_delete_cmd(view_name), None,
                          raw_path.parent / (raw_path.name + ".view-drop")))
        kind, ms, err = "ok", 0.0, None
        for name, cmd, text, out in steps:
            if kind != "ok" and name != "drop":
                continue
            step_kind, step_ms, step_err = execute(cmd, text, out, timeout_s=max(budget_s, 1))
            if step_kind == "ok" and step_ms is not None:
                ms += step_ms
                budget_s -= step_ms / 1000
            elif kind == "ok":
                kind, err = step_kind, step_err
                if kind == "error":
                    # curl's own message, then QLever's answer
                    body = out.read_text(errors="replace") if out.exists() else ""
                    err = "\n".join(filter(None, ((err or "").rstrip("\n"), body.rstrip("\n"))))
        kind = engine_failure(kind, err)
        # the query outlives its killed client
        if kind == "timeout":
            STATE.server_stale = True
        # a dropped connection gives the dying server a moment to exit
        dropped = kind == "error" and CURL_NO_SERVER.search(err or "") is not None
        if kind in ("error", "timeout", "memlimit") and server.killed(2 if dropped else 0):
            kind = "oom"
            err = f"{err or ''}\nthe QLever server was killed; its log ended with:\n{server.log_tail()}"
        n_rows, sha = save_result(kind, raw_path, qtype="qlever.sparql", queryclass=queryclass)
        finalize(dbname, engine, queryclass, queryname, label, kind, ms if kind == "ok" else None, err, n_rows, sha,
                 repetition)
        advance_progress()
        if kind != "ok":
            break


def souffle_value(value: str) -> str:
    """A .params value as Datalog: a single-quoted string becomes a Datalog
    string literal, anything else is kept."""
    if len(value) >= 2 and value[0] == value[-1] == "'":
        return '"' + value[1:-1].replace("\\", "\\\\").replace('"', '\\"') + '"'
    return value


def souffle_errors(stdout_path: Path, err: str | None) -> str:
    """Soufflé's stdout, where it prints some of its errors, then its stderr."""
    out = stdout_path.read_text(errors="replace") if stdout_path.exists() else ""
    return "\n".join(filter(None, (out.rstrip("\n"), (err or "").rstrip("\n"))))


def take_souffle_output(out_dir: Path, raw_path: Path) -> str | None:
    """Moves the program's single output file to `raw_path`; if it wrote
    zero or several, leaves them and says so."""
    outputs = sorted(out_dir.iterdir())
    if len(outputs) == 1:
        shutil.move(outputs[0], raw_path)
        return None
    return (f"the program wrote {len(outputs)} output files, not 1: "
            + (", ".join(p.name for p in outputs) or "no `.output` to a file"))


def run_souffle(dbname: str, engine: str, queryclass: str, queryname: str, label: str,
                query_text: str, qfile: str, combo: tuple[str, ...]) -> None:
    """Runs a .dl query on Soufflé. `souffle`: compiles it, then runs the program
    on the graph's facts, each repetition both; the time is their sum, under one
    timeout. `souffle_interpreted`: interprets it on the facts, each repetition."""
    record_query(queryclass, combo, qfile, query_text)
    schema_copy = STATE.query_dir / SOUFFLE_SCHEMA.name
    if not schema_copy.exists():
        shutil.copyfile(SOUFFLE_SCHEMA, schema_copy)
    facts_dir = STATE.db_dir / f"{dbname}{ENGINE_SUFFIX[engine]}"
    if not facts_dir.is_dir():
        emit(dbname, engine, queryclass, queryname, label, "ERROR")
        log_error(dbname, engine, queryclass, label, note=f"db not found: {facts_dir}")
        return
    if not SOUFFLE.exists():
        emit(dbname, engine, queryclass, queryname, label, "ERROR")
        log_error(dbname, engine, queryclass, label, note=f"souffle not found: {SOUFFLE} (install/souffle.sh)")
        return
    raw_path = scratch_path(queryclass, combo, queryname, dbname, engine)
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    for repetition in range(1, STATE.repeat + 1):
        # not named after the parameters: souffle-compile.py passes its paths through a shell, unquoted
        work = Path(tempfile.mkdtemp(prefix="souffle.", dir=STATE.scratch_dir))
        out_dir = work / "out"
        out_dir.mkdir(parents=True)
        program, binary = work / qfile, work / "program"
        program.write_text(query_text)
        compile_ms = exec_ms = total = None
        if engine == SOUFFLE_INTERPRETED_ENGINE:
            kind, ms, err = execute([str(SOUFFLE), "-F", str(facts_dir), "-D", str(out_dir),
                                     "-j", str(souffle_threads()), "-I", str(SOUFFLE_INCLUDE_DIR), str(program)],
                                    None, work / "run.out")
            if kind == "error":
                err = souffle_errors(work / "run.out", err)
            if kind == "ok" and ms is not None:
                total = round(ms)
                problem = take_souffle_output(out_dir, raw_path)
                if problem is not None:
                    kind, total, err = "error", None, problem
        else:
            # -j at compile time too: without it, Soufflé emits no parallel loops
            kind, ms, err = execute([str(SOUFFLE), "-j", str(souffle_threads()), "-I", str(SOUFFLE_INCLUDE_DIR),
                                     "-o", str(binary), str(program)],
                                    None, work / "compile.out")
            if kind == "error":
                err = souffle_errors(work / "compile.out", err)
            if kind == "ok" and ms is not None:
                compile_ms = round(ms)
                kind, ms, err = execute([str(binary), "-F", str(facts_dir), "-D", str(out_dir),
                                         "-j", str(souffle_threads())],
                                        None, work / "run.out", timeout_s=STATE.timeout_s - ms / 1000)
                if kind == "ok" and ms is not None:
                    exec_ms = round(ms)
                    problem = take_souffle_output(out_dir, raw_path)
                    if problem is not None:
                        kind, exec_ms, err = "error", None, problem
            total = compile_ms + exec_ms if compile_ms is not None and exec_ms is not None else None
        kind = engine_failure(kind, err)
        n_rows, sha = save_result(kind, raw_path, qtype="dl", queryclass=queryclass)
        finalize(dbname, engine, queryclass, queryname, label, kind, total, err, n_rows, sha,
                 repetition, compile_ms=compile_ms, exec_ms=exec_ms)
        shutil.rmtree(work, ignore_errors=True)
        advance_progress()
        if kind != "ok":
            break


def lost_query_value(export_status: str) -> str:
    """time.csv's value for a query whose database's export failed with `export_status`:
    OOM, MEMLIMIT, DISKFULL and TIMEOUT pass through, anything else is ERROR."""
    return export_status if export_status in ("OOM", "MEMLIMIT", "DISKFULL", "TIMEOUT") else "ERROR"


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
        elif spec.qtype in ("virtuoso.sparql", "qlever.sparql"):
            text = spec.path.read_text()
            view_text = None
            if vals:
                for ph, v in zip(STATE.placeholders[spec.queryclass], vals):
                    if spec.qtype == "virtuoso.sparql":
                        v1 = v.replace("'", "")
                        v1 = v1.replace('"', '\\"')
                        text = text.replace(ph, v1)
                    elif spec.qtype == "qlever.sparql":
                        text = text.replace(ph, v)
                        if spec.view_file is not None:
                            if view_text is None:
                                view_text = spec.view_file.read_text()
                            view_text = view_text.replace(ph, v)
            if spec.qtype == "qlever.sparql":
                if spec.view_file is not None and view_text is None:
                    view_text = spec.view_file.read_text()
                run_qlever(dbname, engine, spec.queryclass, spec.queryname, label, text, spec.path.name, combo,
                           view_name=spec.view_name, view_text=view_text)
            else:
                run = run_virtuoso_docker if STATE.virtuoso_docker else run_virtuoso
                run(dbname, engine, spec.queryclass, spec.queryname, label, text, spec.path.name, combo)
        elif spec.qtype == "dl":
            text = spec.path.read_text()
            for ph, v in zip(STATE.placeholders[spec.queryclass], vals):
                text = text.replace(ph, souffle_value(v))
            run_souffle(dbname, engine, spec.queryclass, spec.queryname, label, text, spec.path.name, combo)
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
    for reading them (from NFS, in full mode) in its first timed run; warns about any that fails.
    Stops the run if DuckPGQ is selected but not its pinned build."""
    if DUCKPGQ_ENGINE in engines:
        problem = duckpgq_problem()
        if problem is not None:
            sys.exit(f"benchmark: {problem}")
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
    warm_dir = None
    if any(engine in engines for engine in SOUFFLE_ENGINES):
        warm_dir = Path(tempfile.mkdtemp(prefix="souffle-warm-up."))
        (warm_dir / "a.dl").write_text(".decl a(x:number)\na(1).\n.output a\n")
        # a program compiled and run, so the compiler and Soufflé's headers are read too
        commands[SOUFFLE_ENGINE] = [([str(SOUFFLE), "--version"], None),
                                    ([str(SOUFFLE), "-j", str(souffle_threads()), "-o", str(warm_dir / "a"),
                                      str(warm_dir / "a.dl")], None),
                                    ([str(warm_dir / "a"), "-D", str(warm_dir)], None)]
        commands[SOUFFLE_INTERPRETED_ENGINE] = [([str(SOUFFLE), "--version"], None),
                                                ([str(SOUFFLE), "-j", str(souffle_threads()), "-D", str(warm_dir),
                                                  str(warm_dir / "a.dl")], None)]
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
    if warm_dir is not None:
        shutil.rmtree(warm_dir, ignore_errors=True)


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


# --- the servers of the neo4j and virtuoso blocks --------------------------------

Server = Neo4jServer | VirtuosoServer | VirtuosoContainer | QLeverServer


@dataclass(frozen=True)
class ServerKind:
    """A kind of server an engine's block runs its queries on: `open` gives the
    unstarted server on a graph's export (None without it), `error` what its
    methods raise, `ready` its own untimed steps before a run (None if ready, else why not)."""
    label: str
    open: Callable[[str], Server | None]
    error: type[Exception]
    ready: Callable[[Server], str | None]


def _open_neo4j(dbname: str) -> Neo4jServer | None:
    data_dir = STATE.db_dir / f"{dbname}{ENGINE_SUFFIX[NEO4J_ENGINE]}"
    if not data_dir.is_dir():
        return None
    assert STATE.neo4j_memory is not None
    return Neo4jServer(data_dir, memory=STATE.neo4j_memory,
                       transaction_timeout_s=STATE.timeouts.max_s() + NEO4J_TIMEOUT_MARGIN_S,
                       work_parent=STATE.scratch_dir)


def _neo4j_ready(server: Server) -> str | None:
    """No transaction left, no GDS projection left, query caches cleared."""
    assert isinstance(server, Neo4jServer)
    if not server.end_transactions():
        return "transactions of earlier runs were still running on the Neo4j server"
    dropped = server.query(GDS_DROP_ALL)
    if dropped.returncode != 0:
        return f"could not drop the GDS projections (install/gds.sh?): {dropped.stderr.strip()}"
    cleared = server.query("CALL db.clearQueryCaches()")
    if cleared.returncode != 0:
        return f"could not clear the Neo4j query caches: {cleared.stderr.strip()}"
    return None


def _open_virtuoso(dbname: str) -> VirtuosoServer | None:
    data_dir = STATE.db_dir / f"{dbname}{ENGINE_SUFFIX['virtuoso']}"
    if not data_dir.is_dir():
        return None
    assert STATE.virtuoso_memory is not None
    return VirtuosoServer(data_dir, memory=STATE.virtuoso_memory, checkpoint=False,
                          work_parent=STATE.scratch_dir)


def _open_container(dbname: str) -> VirtuosoContainer | None:
    """The container on dbs/virtuoso_dbs/<dbname>, made by create_virtuoso_containers.py."""
    data_dir = VIRTUOSO_DATABASES_DIR / dbname
    if not data_dir.is_dir():
        return None
    return VirtuosoContainer(data_dir, container_name=f"virtuoso_{dbname}")


def _container_ready(server: Server) -> str | None:
    """Query caches cleared, then a checkpoint."""
    assert isinstance(server, VirtuosoContainer)
    cleared = server.query("DB.DBA.SPARQL.CLEAR_CACHE();")
    if cleared.returncode != 0:
        return f"could not clear the Virtuoso query caches: {cleared.stderr.strip()}"
    checkpoint = server.query("CHECKPOINT;")
    if checkpoint.returncode != 0:
        return f"CHECKPOINT failed: {checkpoint.stderr.strip()}"
    return None


def _open_qlever(dbname: str) -> QLeverServer | None:
    data_dir = STATE.db_dir / f"{dbname}{ENGINE_SUFFIX[QLEVER_ENGINE]}"
    if not data_dir.is_dir():
        return None
    assert STATE.qlever_memory is not None
    return QLeverServer(data_dir, memory=STATE.qlever_memory, work_parent=STATE.scratch_dir)


def _qlever_ready(server: Server) -> str | None:
    """Query cache cleared."""
    assert isinstance(server, QLeverServer)
    if not server.clear_cache():
        return "could not clear the QLever query cache"
    return None


NEO4J_SERVER = ServerKind("Neo4j server", _open_neo4j, Neo4jError, _neo4j_ready)
VIRTUOSO_SERVER = ServerKind("Virtuoso server", _open_virtuoso, VirtuosoServerError, lambda server: None)
VIRTUOSO_CONTAINER = ServerKind("Virtuoso container", _open_container, VirtuosoError, _container_ready)
QLEVER_SERVER = ServerKind("QLever server", _open_qlever, QLeverError, _qlever_ready)


def server_kind(engine: str) -> ServerKind | None:
    """The kind of server `engine`'s block runs, None if it runs none."""
    if engine == NEO4J_ENGINE:
        return NEO4J_SERVER
    if engine == "virtuoso":
        return VIRTUOSO_CONTAINER if STATE.virtuoso_docker else VIRTUOSO_SERVER
    if engine == QLEVER_ENGINE:
        return QLEVER_SERVER
    return None


def server_failed(kind: ServerKind, dbname: str, what: str, detail: str) -> str:
    """Logs, once, a failure of the server on `dbname`, and returns the
    note each query it leaves without a server gets."""
    warn(f"! the {kind.label} on {dbname} {what} (see errors.log)")
    STATE.errlog.write(f"===== {kind.label.upper()} | {dbname} | {what} =====\n{detail.rstrip()}\n\n")
    STATE.errlog.flush()
    return f"no {kind.label}: it {what} (see the {kind.label.upper()} entry above)"


@contextmanager
def block_server(kind: ServerKind, dbname: str) -> Iterator[Server | None]:
    """Runs a server on `dbname`'s export for the duration of the block, if
    that export exists, and gives it (None without the export); a server that
    does not start leaves STATE.server None."""
    STATE.server_failure, STATE.server_stale = "", False
    server = kind.open(dbname)
    if server is None:
        yield None
        return
    try:
        try:
            server.start()
            STATE.server = server
        except kind.error as exc:
            STATE.server_failure = server_failed(kind, dbname, "did not start", str(exc))
        yield server
    finally:
        STATE.server = None
        server.close()


def set_neo4j_memory(server: Server | None, spec: QuerySpec) -> bool:
    """Sets the block's Neo4j `server` (running or not) to `spec`'s memory, the GDS split for
    a GDS file; whether that changed it (it then needs a restart)."""
    if not isinstance(server, Neo4jServer):
        return False
    memory = STATE.neo4j_gds_memory if is_gds_query(spec.queryname) else STATE.neo4j_memory
    assert memory is not None
    if server.memory == memory:
        return False
    server.memory = memory
    return True


def restart_server(kind: ServerKind, dbname: str, server: Server | None = None) -> None:
    """Restarts the block's server, untimed, if it runs, or `server` (the block's, with a
    new configuration) even if an earlier start failed; one that does not restart leaves
    STATE.server None."""
    if server is None:
        server = STATE.server
    if server is None:
        return
    if server is STATE.server and not server.alive():
        server_failed(kind, dbname, "died, and was restarted", f"its log ended with:\n{server.log_tail()}")
    try:
        server.restart()
        STATE.server, STATE.server_failure, STATE.server_stale = server, "", False
    except kind.error as exc:
        STATE.server = None
        STATE.server_failure = server_failed(kind, dbname, "did not restart", str(exc))


def prepare_server(kind: ServerKind, dbname: str) -> str | None:
    """Gets the block's server ready for a timed run, untimed: running, and
    restarted if it died or a query that timed out may still run on it, then
    `kind.ready`. None if ready, else why not."""
    if STATE.server is None:
        return STATE.server_failure or f"no {kind.label}"
    if not STATE.server.alive() or STATE.server_stale:
        restart_server(kind, dbname)
        if STATE.server is None:
            return STATE.server_failure
    return kind.ready(STATE.server)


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


def record_not_run(dbname: str, engine: str, class_combos: dict[str, list[tuple[str, ...]]],
                   class_groups: dict[str, dict[tuple[str, ...], str]], sections: Sections) -> None:
    """Records one row per combo of each class `engine` has no file for, valued as in STATE.not_run."""
    for queryclass, combos in class_combos.items():
        value = STATE.not_run.get(queryclass, {}).get(engine)
        if value is None:
            continue
        for combo in combos:
            STATE.group = class_groups[queryclass][combo]
            STATE.swap_of = STATE.swaps.get(queryclass, {}).get(combo)
            STATE.timeout_s = STATE.timeouts.for_query(queryclass, STATE.group)
            label = f"{queryclass}[{','.join(combo)}]" if combo else queryclass
            emit(dbname, engine, queryclass, queryclass, label, value, repetition=None)
            sections.setdefault((queryclass, combo), []).append(STATE.rows[-1])


def run_engine_block(dbname: str, engine: str, specs: list[QuerySpec],
                     class_combos: dict[str, list[tuple[str, ...]]],
                     class_groups: dict[str, dict[tuple[str, ...], str]], sections: Sections) -> None:
    """Runs every query of every class on one engine and one graph, in class
    then combo order, each under its (class, group)'s timeout, adding the rows
    to `sections`. Each query (a file with one combo) starts cold: on a
    restarted server, then with the engine's data evicted."""
    engine_specs = _engine_specs(engine, specs, class_combos)
    n_queries = _n_queries(engine_specs, class_combos)
    if n_queries == 0:
        return
    lost = (dbname, engine) in STATE.lost_exports
    if lost:
        stage, status = STATE.lost_exports[(dbname, engine)]
        log_error(dbname, engine, "(all)", "(all)", value=lost_query_value(status),
                  note=f"no database: its {stage} export failed ({status}); its {n_queries} queries are not run")
    kind = None if lost else server_kind(engine)
    with block_server(kind, dbname) if kind is not None else nullcontext() as server:
        STATE.progress = Progress(engine, dbname, n_queries * STATE.repeat, time.perf_counter())
        STATE.progress.start()
        fresh = True
        for queryclass, combos in class_combos.items():
            if not combos or not engine_specs[queryclass]:
                continue
            for combo in combos:
                STATE.group = class_groups[queryclass][combo]
                STATE.swap_of = STATE.swaps.get(queryclass, {}).get(combo)
                STATE.timeout_s = STATE.timeouts.for_query(queryclass, STATE.group)
                n_before = len(STATE.rows)
                for spec in engine_specs[queryclass]:
                    changed = kind is NEO4J_SERVER and set_neo4j_memory(server, spec)
                    if kind is not None and (not fresh or changed):
                        restart_server(kind, dbname, server if changed else None)
                    fresh = False
                    if not lost:
                        evict(engine, dbname)
                    after = STATE.progress.done + STATE.repeat
                    run_spec(dbname, engine, spec, combo)
                    STATE.progress.done = after
                    STATE.progress.draw()
                sections.setdefault((queryclass, combo), []).extend(STATE.rows[n_before:])
        STATE.progress = None
    if USE_COLOR:
        print()
