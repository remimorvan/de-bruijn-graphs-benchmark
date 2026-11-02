"""The engines a benchmark run can time, and how each one is invoked."""

import os

from utils.resource_cap import DUCKDB_SETTINGS_ENV, LBUG_BUFFER_ENV, LBUG_THREADS_ENV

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
# installed GSQL queries, and the same source interpreted on each call
TIGERGRAPH_ENGINES = ("tigergraph", "tigergraph_interpreted")
# DuckDB 1.5.5 and 2.0.0
DUCKDB15_ENGINE = "duckdb15"
DUCKDB20_ENGINE = "duckdb20"
# Kùzu, disabled: its recursive node filter is ignored under (W)SHORTEST (.agents/queries.md).
# Its entries are commented out below.
ALL_ENGINES = ("sqlite3", DUCKDB15_ENGINE, DUCKDB20_ENGINE,
               # "kuzu",
               "lbug", NEO4J_ENGINE,
               # PY_ENGINE, PY_ENGINE_RAM,
               NX_SQLITE_ENGINE, NX_SQLITE_ENGINE_RAM,
               "virtuoso", QLEVER_ENGINE, *TIGERGRAPH_ENGINES)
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
                 # "kuzu": ".kuzu",
                 "lbug": ".lbug", NEO4J_ENGINE: ".neo4j", "virtuoso": ".virtuoso",
                 QLEVER_ENGINE: ".qlever", **{engine: ".tigergraph" for engine in TIGERGRAPH_ENGINES}}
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
ENGINE_CMD = {
    "sqlite3": ["sqlite3", "-readonly"],
    **{engine: [*cli, "-readonly"] for engine, cli in DUCKDB_CLI.items()},
    # "kuzu": ["kuzu", "-r", "-m", "csv", "-s", "-b"],
    "lbug": ["lbug", "-r", "-m", "csv", "-s", "-b"],
}


def cap_args(engine: str) -> list[str]:
    """`engine`'s CLI options setting its memory and threads to the resource
    cap's (utils/resource_cap.py); none without a cap."""
    if engine in DUCKDB_CLI and os.environ.get(DUCKDB_SETTINGS_ENV):
        return ["-cmd", os.environ[DUCKDB_SETTINGS_ENV]]
    if engine in KUZU_ENGINES and os.environ.get(LBUG_BUFFER_ENV):
        return ["-d", os.environ[LBUG_BUFFER_ENV]]
    return []


def cap_prefix(engine: str) -> str:
    """What `engine`'s script starts with under the resource cap: LadybugDB's
    thread count, which no CLI option sets."""
    threads = os.environ.get(LBUG_THREADS_ENV)
    return f"CALL threads={threads};\n" if engine in KUZU_ENGINES and threads else ""
