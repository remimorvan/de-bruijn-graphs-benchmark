- Put AnnotationsName in a separate table : use an id In the table, also record the type of the annotation (id, type, name, fullname 'type(name)').
- Deploy Grid500
  - keep the graphs (dbs/ and the vizitig data dir) on the node's local disk, not the NFS home
  - check with `fincore` that the per-engine cache eviction (posix_fadvise) really empties the page cache
- Rework --max-ram-mb/--max-disk-mb enforcement, e.g. with cgroups (RSS polling sees only the process-group leader)
- Build each engine's export just before its block and delete it after, to save disk (Neo4j's are ~6× Kùzu's). Exports depend on each other: vizitig graph → .sqlite and _signed.graphdb; .sqlite → _csv/, .duckdb, _parquet/; _csv/ → .kuzu, .lbug, .neo4j.
- Move the tools installed with Homebrew (sqlite3, duckdb, kuzu, lbug, aria2c) into install/, like install/neo4j.sh.
- Give the other engines memory budgets, like Neo4j's (4 GB heap, 4 GB page cache).
- Measure Neo4j's RAM and disk usage (its server's, not the client's).
- Measure query compilation time in every engine, not only Neo4j's (25–140 ms per run there, with the plan cache cleared: .agents/benchmark.md).
- Look at SQL PGQ
- Add openCypher engines
  - Apache AGE: Cypher on top of PostgreSQL, so it could be compared with the SQL engines on the same storage model.
  - Memgraph: an in-memory counterpart to Neo4j, with almost the same syntax.
- For NetworkDisk RAM: consider only loading in RAM the parts that make sense? E.g. for tips: no need to load colours or annotations.
- Add query class in plots. 
- Plot parametric queries.
- plot_times.py:62-63
"# engine -> offset within its database's slot, wider between families"
	To Claude: I've tried same offset, it looks good.
	My change increased the space between columns. If needed we can decrease it.