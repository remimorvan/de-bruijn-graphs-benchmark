"""The engines a benchmark run can time, and how each one is invoked."""

import hashlib
import json
import os
import subprocess
from pathlib import Path

from utils.run_state import STATE
from utils.resource_cap import DUCKDB_SETTINGS_ENV, LBUG_BUFFER_ENV, LBUG_QUERY_THREADS, LBUG_THREADS_ENV, usable_cpus

# .py queries, on each graph's signed graph (see graph_backend.py), read
# through a plain sqlite3 reader (utils/vzgraph.py), on disk or copied into
# RAM first.
# NetworkDisk, disabled: the .py engines read <graph>_signed.sqlite, not a
# networkdisk file. Its entries are commented out below.
# PY_ENGINE = "networkdisk_signed"
# PY_ENGINE_RAM = "networkdisk_signed_ram"
NX_SQLITE_ENGINE = "nx_sqlite_signed"
NX_SQLITE_ENGINE_RAM = "nx_sqlite_signed_ram"
# values of the GRAPH_BACKEND env var graph_backend.py reads
# NETWORKDISK, NETWORKDISK_RAM = "disk", "ram"
NX_SQLITE, NX_SQLITE_RAM = "nx_sqlite", "nx_sqlite_ram"
# engine label -> its GRAPH_BACKEND
PY_ENGINES = {
    # PY_ENGINE: NETWORKDISK, PY_ENGINE_RAM: NETWORKDISK_RAM,
    NX_SQLITE_ENGINE: NX_SQLITE, NX_SQLITE_ENGINE_RAM: NX_SQLITE_RAM}
NEO4J_ENGINE = "neo4j"
QLEVER_ENGINE = "qlever"
# DuckDB 1.5.5 and 2.0.0
DUCKDB15_ENGINE = "duckdb15"
DUCKDB20_ENGINE = "duckdb20"
# DuckDB 2.0.0 with the DuckPGQ extension; runs `<q>.duckpgq.sql` files only
DUCKPGQ_ENGINE = "duckpgq"
# Soufflé, compiling then running `<q>.dl` files
SOUFFLE_ENGINE = "souffle"
# Soufflé's interpreter, running the same `<q>.dl` files
SOUFFLE_INTERPRETED_ENGINE = "souffle_interpreted"
SOUFFLE_ENGINES = (SOUFFLE_ENGINE, SOUFFLE_INTERPRETED_ENGINE)
# Kùzu, disabled: its recursive node filter is ignored under (W)SHORTEST (.agents/queries.md).
# Its entries are commented out below.
ALL_ENGINES = ("sqlite3", DUCKDB15_ENGINE, DUCKDB20_ENGINE, DUCKPGQ_ENGINE,
               # "kuzu",
               "lbug", NEO4J_ENGINE,
               # PY_ENGINE, PY_ENGINE_RAM,
               NX_SQLITE_ENGINE, NX_SQLITE_ENGINE_RAM,
               "virtuoso", QLEVER_ENGINE, SOUFFLE_ENGINE, SOUFFLE_INTERPRETED_ENGINE)
ENGINE_RANK = {e: i for i, e in enumerate(ALL_ENGINES)}
SQL_ENGINES = ("sqlite3", DUCKDB15_ENGINE, DUCKDB20_ENGINE)
CYPHER_ENGINES = (
    # "kuzu",
    "lbug", NEO4J_ENGINE)
KUZU_ENGINES = (
    # "kuzu",
    "lbug",)
RDF_VIRTUOSO_ENGINE = ("virtuoso",)
RDF_QLEVER_ENGINE = (QLEVER_ENGINE,)
# the extension of each engine's database in dbs/
ENGINE_SUFFIX = {"sqlite3": ".sqlite", DUCKDB15_ENGINE: ".duckdb", DUCKDB20_ENGINE: ".duckdb",
                 DUCKPGQ_ENGINE: ".duckpgq",
                 # "kuzu": ".kuzu",
                 "lbug": ".lbug", NEO4J_ENGINE: ".neo4j", "virtuoso": ".virtuoso",
                 QLEVER_ENGINE: ".qlever", **{engine: ".souffle" for engine in SOUFFLE_ENGINES}}
# NetworkDisk's graph (disabled), built by export_dbs/export_signed_data_graph.py
SIGNED_DATA_GRAPH_SUFFIX = "_signed_data.graphdb"
# the .py engines' graph in dbs/, built by export_dbs/export_signed_sqlite.py
SIGNED_SQLITE_SUFFIX = "_signed.sqlite"
# the engine running a `<q><suffix>.duckdb.sql` file, as query `<q>`
DUCKDB_VERSION_SUFFIX = {"_15": DUCKDB15_ENGINE, "_20": DUCKDB20_ENGINE}
# seconds past the timeout after which the server ends a transaction itself
NEO4J_TIMEOUT_MARGIN_S = 60
# seconds past the timeout after which QLever stops a query itself
QLEVER_TIMEOUT_MARGIN_S = 60
# each DuckDB engine's CLI; in agent mode (CLAUDECODE or AI_AGENT set), 2.0 prints its errors as JSON
DUCKDB_CLI = {DUCKDB15_ENGINE: ["duckdb-1.5"], DUCKDB20_ENGINE: ["duckdb-2.0", "-no-agent"]}
# the DuckPGQ build installed by install/duckpgq.sh: its version and SHA-256 per platform
DUCKPGQ_PINS = dict(line.split() for line in
                    (Path(__file__).resolve().parent.parent / "install" / "duckpgq.sha256").read_text().splitlines()
                    if line.strip() and not line.startswith("#"))
DUCKPGQ_VERSION = DUCKPGQ_PINS["version"]
DUCKPGQ_DIR = Path(__file__).resolve().parent.parent / "tools" / f"duckpgq-{DUCKPGQ_VERSION}"
# loads the extension by name, from its signed install, and its parser
DUCKPGQ_LOAD = (f"SET extension_directories=['{DUCKPGQ_DIR}']; LOAD duckpgq;"
                " SET active_grammar_extensions = ['duckpgq'];")
DUCKPGQ_CLI = ["duckdb-2.0", "-no-agent", "-cmd", DUCKPGQ_LOAD]
SOUFFLE_DIR = Path(__file__).resolve().parent.parent / "tools" / "souffle"
SOUFFLE = SOUFFLE_DIR / "bin" / "souffle"
# where the `.dl` queries' `#include "schema.dl"` is found
SOUFFLE_INCLUDE_DIR = Path(__file__).resolve().parent.parent / "queries"
SOUFFLE_SCHEMA = SOUFFLE_INCLUDE_DIR / "schema.dl"
ENGINE_CMD = {
    "sqlite3": ["sqlite3", "-readonly"],
    **{engine: [*cli, "-readonly"] for engine, cli in DUCKDB_CLI.items()},
    DUCKPGQ_ENGINE: [*DUCKPGQ_CLI, "-readonly"],
    # "kuzu": ["kuzu", "-r", "-m", "csv", "-s", "-b"],
    "lbug": ["lbug", "-r", "-m", "csv", "-s", "-b"],
}


def duckpgq_binary() -> tuple[Path, str] | None:
    """The installed DuckPGQ binary and its SHA-256; None unless exactly one is installed."""
    found = sorted(DUCKPGQ_DIR.glob("v*/*/duckpgq.duckdb_extension"))
    if len(found) != 1:
        return None
    return found[0], hashlib.sha256(found[0].read_bytes()).hexdigest()


def duckpgq_version() -> str | None:
    """The DuckPGQ version DuckDB 2.0 loads; None if it does not load."""
    try:
        done = subprocess.run([*DUCKPGQ_CLI, "-csv", "-noheader", ":memory:", "-c",
                               "SELECT extension_version FROM duckdb_extensions() WHERE extension_name = 'duckpgq';"],
                              capture_output=True, text=True, timeout=300)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.strip() or None if done.returncode == 0 else None


def duckpgq_problem() -> str | None:
    """Why the installed DuckPGQ is not the pinned build; None if it is."""
    binary = duckpgq_binary()
    if binary is None:
        return f"no single DuckPGQ binary under {DUCKPGQ_DIR}: run install/duckpgq.sh"
    path, sha = binary
    platform = path.parent.name
    if DUCKPGQ_PINS.get(platform) != sha:
        return f"{path}: SHA-256 {sha}, pinned {DUCKPGQ_PINS.get(platform, '(none)')} for {platform}"
    version = duckpgq_version()
    if version != DUCKPGQ_VERSION:
        return f"DuckPGQ loads as version {version or '(none: it does not load)'}, not {DUCKPGQ_VERSION}"
    return None


def cap_args(engine: str) -> list[str]:
    """`engine`'s CLI options setting its memory and threads to the resource
    cap's (utils/resource_cap.py); none without a cap."""
    if engine in (*DUCKDB_CLI, DUCKPGQ_ENGINE) and os.environ.get(DUCKDB_SETTINGS_ENV):
        return ["-cmd", os.environ[DUCKDB_SETTINGS_ENV]]
    if engine in KUZU_ENGINES and os.environ.get(LBUG_BUFFER_ENV):
        return ["-d", os.environ[LBUG_BUFFER_ENV]]
    return []


def cap_prefix(engine: str) -> str:
    """What `engine`'s script starts with: LadybugDB's thread count, which no CLI
    option sets: at most LBUG_QUERY_THREADS and the usable CPUs, capped or not."""
    threads = os.environ.get(LBUG_THREADS_ENV) or min(usable_cpus(), LBUG_QUERY_THREADS)
    return f"CALL threads={threads};\n" if engine in KUZU_ENGINES else ""


def souffle_threads() -> int:
    """The threads a compiled Soufflé program and Soufflé's interpreter run with (`-j`): the run's
    STATE.souffle_threads if set, else the usable CPUs, the resource cap's under the cap."""
    return STATE.souffle_threads or usable_cpus()


def souffle_compile_config() -> dict[str, str] | None:
    """The C++ compiler and flags Soufflé builds each program with, as written
    into its souffle-compile.py at install; None if unreadable."""
    marker = 'JSON_DATA_TEXT = """'
    try:
        text = (SOUFFLE_DIR / "bin" / "souffle-compile.py").read_text()
        start = text.index(marker) + len(marker)
        config = json.loads(text[start:text.index('"""', start)])
    except (OSError, ValueError):
        return None
    return config if isinstance(config, dict) else None
