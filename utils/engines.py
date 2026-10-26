"""The engines a benchmark run can time, and how each one is invoked."""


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
# DuckDB 1.5.5 (`duckdb` is 2.0.0); not in SQL_ENGINES, so it runs `<q>_15.duckdb.sql` files only
DUCKDB15_ENGINE = "duckdb15"
# Kùzu, disabled: its recursive node filter is ignored under (W)SHORTEST (.agents/queries.md).
# Its entries are commented out below.
ENGINE_RANK = {"sqlite3": 1, DUCKDB15_ENGINE: 2, "duckdb": 3,
               # "kuzu": 4,
               "lbug": 5, NEO4J_ENGINE: 6,
               # PY_ENGINE: 7, PY_ENGINE_RAM: 8,
               NX_SQLITE_ENGINE: 9, NX_SQLITE_ENGINE_RAM: 10,
               "virtuoso" : 11,
               QLEVER_ENGINE: 12}
ALL_ENGINES = ("sqlite3", DUCKDB15_ENGINE, "duckdb",
               # "kuzu",
               "lbug", NEO4J_ENGINE,
               # PY_ENGINE, PY_ENGINE_RAM,
               NX_SQLITE_ENGINE, NX_SQLITE_ENGINE_RAM,
               "virtuoso", QLEVER_ENGINE)
SQL_ENGINES = ("sqlite3", "duckdb")
CYPHER_ENGINES = (
    # "kuzu",
    "lbug", NEO4J_ENGINE)
KUZU_ENGINES = (
    # "kuzu",
    "lbug",)
# the extension of each engine's database in dbs/
RDF_VIRTUOSO_ENGINE = ("virtuoso",)
ENGINE_SUFFIX = {"sqlite3": ".sqlite", DUCKDB15_ENGINE: ".duckdb", "duckdb": ".duckdb",
                 # "kuzu": ".kuzu",
                 "lbug": ".lbug", NEO4J_ENGINE: ".neo4j", "virtuoso": ".virtuoso",
                 QLEVER_ENGINE: ".qlever"}
# NetworkDisk's graph (disabled), built by export_dbs/export_signed_data_graph.py
SIGNED_DATA_GRAPH_SUFFIX = "_signed_data.graphdb"
# the .py engines' graph in dbs/, built by export_dbs/export_signed_sqlite.py
SIGNED_SQLITE_SUFFIX = "_signed.sqlite"
# RDF engines
RDF_ENGINES = (QLEVER_ENGINE, "virtuoso")
RDF_VIRTUOSO_ENGINE = ("virtuoso",)
RDF_QLEVER_ENGINE = (QLEVER_ENGINE,)
# query-file suffix (before .sql/.cypher) restricting it to the engines it names
QUERY_SUFFIX = ENGINE_SUFFIX
# the engine running a `<q><suffix>.duckdb.sql` file, as query `<q>`
DUCKDB_VERSION_SUFFIX = {"_15": DUCKDB15_ENGINE, "_20": "duckdb"}
# seconds past the timeout after which the server ends a transaction itself
NEO4J_TIMEOUT_MARGIN_S = 60
# each DuckDB engine's CLI; in agent mode (CLAUDECODE or AI_AGENT set), 2.0 prints its errors as JSON
DUCKDB_CLI = {DUCKDB15_ENGINE: ["duckdb-1.5"], "duckdb": ["duckdb-2.0", "-no-agent"]}
ENGINE_CMD = {
    "sqlite3": ["sqlite3", "-readonly"],
    **{engine: [*cli, "-readonly"] for engine, cli in DUCKDB_CLI.items()},
    # "kuzu": ["kuzu", "-r", "-m", "csv", "-s", "-b"],
    "lbug": ["lbug", "-r", "-m", "csv", "-s", "-b"],
}
