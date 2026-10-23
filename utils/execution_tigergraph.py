import json
import sys
from contextlib import contextmanager
from typing import Iterator

from utils.console import advance_progress
from utils.environment import append_section
from utils.execution import (GIVE_UP_KINDS, engine_failure, execute, finalize,
                             save_result, scratch_path)
from utils.query_specs import QuerySpec, combo_group_key
from utils.recording import emit, log_error, record_query
from utils.run_state import STATE
from utils.tigergraph import GADMIN, IMAGE, ROOT, TigerGraphError, TigerGraphServer, docker


def start_server(dbname: str) -> None:
    server = TigerGraphServer(STATE.db_dir / f"{dbname}.tigergraph")
    try:
        server.__enter__()
    except (TigerGraphError, OSError) as exc:
        STATE.tigergraph_failure = str(exc)
        log_error(dbname, "tigergraph", "(server)", "startup", note=str(exc))
        return
    STATE.tigergraph_server = server
    STATE.tigergraph_failure = ""
    inspection = json.loads(docker("inspect", server.name))[0]
    limits = inspection["HostConfig"]
    manifest = server.manifest
    try:
        response_limit = server.exec(GADMIN, "config", "get", "GSQL.QueryResponseMaxSizeByte")
    except TigerGraphError as exc:
        response_limit = f"unavailable: {exc}"
    append_section(STATE.env_log, f"tigergraph: {dbname}", [
        f"image: {IMAGE}", f"image id: {inspection['Image']}",
        f"server version: {manifest['version']}",
        f"memory limit bytes: {limits['Memory']}; NanoCpus: {limits['NanoCpus']}",
        "server startup/graph loading and shutdown: untimed; no client RSS reported",
        "server initialized before timing; OS eviction does not clear internal caches",
        "in-memory graph residency is not measured; no cold-data guarantee",
        "compiled: installed GSQL; interpreted: source submitted on every request",
        "client startup, HTTP transfer, interpretation (when used), execution and CSV encoding: timed",
        "no extra memory cap; Neo4j uses its separately recorded dynamic heap/page-cache budget",
        f"GSQL.QueryResponseMaxSizeByte: {response_limit}",
        "response-size cap applies to HTTP output; CLI engines have no equivalent cap",
        f"persistent files: {server.path}",
    ])


def stop_server(force: bool = False) -> None:
    server, STATE.tigergraph_server = STATE.tigergraph_server, None
    if server is not None:
        server.close(force=force)


@contextmanager
def tigergraph_server(dbname: str) -> Iterator[None]:
    STATE.tigergraph_failure = ""
    try:
        start_server(dbname)
        yield
    finally:
        stop_server(force=sys.exc_info()[0] is not None)


def restart_server(dbname: str) -> None:
    stop_server()
    start_server(dbname)


def invocation(spec: QuerySpec, combo: tuple[str, ...], interpreted: bool) -> dict:
    params: dict[str, str | int] = {}
    if spec.queryclass == "reachability_between_annotations":
        values = dict(zip(STATE.placeholders[spec.queryclass], combo))
        for key, placeholder in (("left_label", ":LEFT"), ("right_label", ":RIGHT"),
                                 ("block_type", ":BLOCK")):
            value = values[placeholder]
            if len(value) >= 2 and value[0] == value[-1] == "'":
                value = value[1:-1].replace("''", "'")
            params[key] = value
        depth = int(values[":MAXDEPTH"])
        if depth < 1:
            raise ValueError("TigerGraph maxdepth must be positive")
        params["maxdepth"] = depth
    result: dict = {"query": spec.queryname, "params": params}
    if interpreted:
        result["source"] = spec.path.read_text()
    return result


def run_tigergraph(dbname: str, engine: str, spec: QuerySpec,
                  combo: tuple[str, ...], label: str,
                  gave_up: set[tuple[str, str, tuple[str, ...]]] | None) -> None:
    group_key = combo_group_key(combo)
    record_query(spec.queryclass, combo, spec.path.name, spec.path.read_text())
    if gave_up is not None and (spec.queryname, engine, group_key) in gave_up:
        emit(dbname, engine, spec.queryclass, spec.queryname, label, "SKIPPED", repetition=None)
        return
    interpreted = engine == "tigergraph_interpreted"
    try:
        payload = json.dumps(invocation(spec, combo, interpreted))
    except (KeyError, ValueError) as exc:
        emit(dbname, engine, spec.queryclass, spec.queryname, label, "ERROR")
        log_error(dbname, engine, spec.queryclass, label, note=str(exc))
        return
    record_query(spec.queryclass, combo, spec.path.name + f".{engine}.json", payload + "\n")
    raw_path = scratch_path(spec.queryclass, combo, spec.queryname, dbname, engine)
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    kind = "error"
    for repetition in range(1, STATE.repeat + 1):
        if STATE.tigergraph_server is None and not STATE.tigergraph_failure:
            start_server(dbname)
        server = STATE.tigergraph_server
        if server is None:
            emit(dbname, engine, spec.queryclass, spec.queryname, label, "ERROR", repetition=repetition)
            log_error(dbname, engine, spec.queryclass, label, note=STATE.tigergraph_failure)
            break
        uri = server.gsql_uri if interpreted else server.uri
        cmd = [sys.executable, str(ROOT / "utils/tigergraph_query.py"), uri,
               "--timeout", str(STATE.timeout_s)]
        try:
            kind, ms, err, _, _ = execute(cmd, payload, raw_path, sample=False)
        except BaseException:
            stop_server(force=True)
            raise
        kind = engine_failure(kind, err)
        if kind == "error" and err and "TigerGraph TIMEOUT" in err:
            kind = "timeout"
        cleanup_error = None
        if kind != "ok":
            try:
                stop_server(force=True)
            except (TigerGraphError, OSError) as exc:
                cleanup_error = exc
        n_rows, sha, digest = save_result(kind, raw_path, qtype="sql", queryclass=spec.queryclass)
        finalize(dbname, engine, spec.queryclass, spec.queryname, label, kind, ms, err,
                 n_rows, digest, sha, None, None, repetition)
        advance_progress()
        if cleanup_error is not None:
            log_error(dbname, engine, spec.queryclass, label,
                      note=f"server cleanup failed: {cleanup_error}", value="CLEANUP")
            raise TigerGraphError("server cleanup failed; aborting the run after recording the query failure") from cleanup_error
        if kind != "ok":
            break
    if gave_up is not None and kind in GIVE_UP_KINDS:
        gave_up.add((spec.queryname, engine, group_key))
