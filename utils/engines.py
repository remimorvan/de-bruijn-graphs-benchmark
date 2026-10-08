"""The engines a benchmark run can time, and how each one is invoked."""


# .py queries, queried live via the networkdisk library rather than loaded
# fully into RAM first. Named after networkdisk (not vizitig) because that's
# the library actually answering the queries; most reachability/bubbles
# queries run on the signed graph (see signed_graph.py,
# graph_backend.get_signed_graph) rather than the original DBG -- that's the
# graph this disk/RAM distinction actually applies to. tips/bicolouration
# don't need it and just use graph_backend.get_graph() (the plain DBG)
# instead, under the same disk/RAM toggle.
PY_ENGINE = "networkdisk_signed"
PY_ENGINE_RAM = "networkdisk_signed_ram"          # same .py queries, on G.copy_to_networkx() (in RAM)
# engine label -> value of the GRAPH_BACKEND env var graph_backend.py reads
PY_ENGINES = {PY_ENGINE: "disk", PY_ENGINE_RAM: "ram"}
NEO4J_ENGINE = "neo4j"
ENGINE_RANK = {"sqlite3": 1, "duckdb": 2, "kuzu": 3, "lbug": 4, NEO4J_ENGINE: 5, PY_ENGINE: 6, PY_ENGINE_RAM: 7, "virtuoso": 8}
ALL_ENGINES = ("sqlite3", "duckdb", "kuzu", "lbug", NEO4J_ENGINE, PY_ENGINE, PY_ENGINE_RAM, "virtuoso")
SQL_ENGINES = ("sqlite3", "duckdb")
CYPHER_ENGINES = ("kuzu", "lbug", NEO4J_ENGINE)
# the extension of each engine's database in dbs/
RDF_VIRTUOSO_ENGINE = ("virtuoso",)
ENGINE_SUFFIX = {"sqlite3": ".sqlite", "duckdb": ".duckdb", "kuzu": ".kuzu", "lbug": ".lbug",
                 NEO4J_ENGINE: ".neo4j", "virtuoso": ".virtuoso.sparql"}
# query-file suffix (before .sql/.cypher) restricting it to the engines it names
QUERY_SUFFIX = {**ENGINE_SUFFIX, "lbug": ".kuzu"}
# The Neo4j server of each graph's neo4j block: its heap, page cache, and cap
# on the memory Neo4j tracks for all running transactions (mostly heap).
NEO4J_HEAP = "4g"
NEO4J_PAGECACHE = "4g"
NEO4J_TRANSACTIONS_MAX = "3584m"
# seconds past the timeout after which the server ends a transaction itself
NEO4J_TIMEOUT_MARGIN_S = 60
ENGINE_CMD = {
    "sqlite3": ["sqlite3", "-readonly"],
    "duckdb": ["duckdb", "-readonly"],
    "kuzu": ["kuzu", "-r", "-m", "csv", "-s", "-b"],
    "lbug": ["lbug", "-r", "-m", "csv", "-s", "-b"],
}
