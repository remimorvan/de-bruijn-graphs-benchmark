# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A benchmark that measures how different database technologies perform when querying **de Bruijn graphs** (DBGs). A single genomic DBG (built once with `vizitig`) is exported into several equivalent representations, and the same set of graph queries is run against each backend so their runtimes can be compared.

Backends / representations produced per graph:
- **SQLite** (`*_sqlite.db`) — the canonical relational form; all other exports derive from it.
- **DuckDB + Parquet** (`*.duckdb`, `*_parquet/`) — columnar relational.
- **CSV** (`*_csv/`) — one file per table.
- **Property graph** (`*.lbug`) — Kùzu database, queried with Cypher via the `lbug` CLI.
- **RDF** (`*_N.nt`) — N-Triples, queried with SPARQL (typically served via Qlever). Not part of `create_all.sh`; generated separately with `sqlite_to_rdf.py`.

## Prerequisites

External tools must be on `PATH` (see `README`): a Python venv with `vizitig` installed, plus `sqlite3`, `duckdb`, and `lbug` (Kùzu / "ladybugdb"). The `venv` symlink points at the sibling `vizitig` checkout. `vizitig` stores its graphs under `~/.vizitig/data`.

## Common commands

Build a de Bruijn graph from FASTA data (writes a graph into `~/.vizitig/data`):
```
./create_dbs/build_dbg_cic.sh      # CIC gene, 31-mers, no filter → graph 'cic_k31_f1'
./create_dbs/build_dbg_chr21.sh    # human chromosome 21          → graph 'chr21_k31_f1'
```

Export a built graph into all relational + property-graph representations:
```
./create_dbs/create_all.sh <graph_name> <output_dir>
# e.g. ./create_dbs/create_all.sh cic_k31_f1 dbs
```
`output_dir` must not already exist but its parent must. Graph names encode parameters: `<data>_k<kmer>_f<filter>`.

Generate the RDF exports (writes `<graph>_1.nt` and `<graph>_2.nt` in the current directory):
```
python3 create_dbs/sqlite_to_rdf.py <graph_name>
```

Run the query benchmark (times every `querying/*/*.{sql,py}` against each graph on the selected engines):
```
./querying/benchmark.sh [timeout_ms] [engines] > results.csv 2> errors.log
```

`timeout_ms` is an optional per-query timeout in milliseconds (default 100000 = 100s); queries that exceed it get the value `TIMEOUT`. `engines` is a comma-separated subset of `sqlite3,duckdb,vizitig` (default all three): **SQL** queries (`.sql`/`.sql.sh`) run on `sqlite3` (`dbs/<graph>_sqlite.db`) and `duckdb -readonly` (`dbs/<graph>.duckdb`); **Python** queries (`.py`, using vizitig + networkx) run on the `vizitig` engine as `venv/bin/python <query.py> <graph> <params…>` (the graph name is the vizitig graph, same as `<dbname>`). Results are emitted as CSV on stdout (`database,engine,query class,query,time (in ms)`, where query class is the query's directory) — redirect to a file to save them. The time is wall-clock, measured with bash's `time` keyword under `TIMEFORMAT='%R'`. A query an engine cannot run — rejected SQL, a held DuckDB lock (close other `duckdb` sessions on the file), a missing db file, or a Python error — gets the value `ERROR`, and the engine's full error message is written verbatim to **stderr** (a sidecar log, keeping the CSV clean); redirect stderr (`2> errors.log`) to capture it. A killed process (e.g. DuckDB OOM on a large self-join) leaves no message and is noted as such.

There is no build system, linter, or test suite — the project is shell/SQL/Python scripts driving external CLIs.

## Export pipeline (how `create_all.sh` works)

The stages are strictly ordered because each consumes the previous stage's output:

1. **`create_sqlite.py`** — reads the vizitig graph via `vizitig.info.get_graph` and builds a fresh `<graph>_sqlite.db` (leaving the original vizitig DB untouched). It copies `nodes`/`edges`/`node_data`, then derives the benchmark's canonical tables from `node_data`:
   - `colors` — one column per color (abundance, pivoted out of `node_data`).
   - `sequences` — the unitig sequence for each node (`node_data` rows with `key = -1`).
   - `degrees` — total degree plus per-color degree, computed by joining `nodes`/`edges`/`colors`.
   - `pg_unitigs` / `pg_to` — **temporary** wide tables shaped for the property-graph import; dropped again at the end of `create_all.sh`.
   It also writes `~/.vizitig/data/.color_sequences.txt` (the color-column DDL fragment) for the Cypher stage.
2. **`create_csv.sh`** and **`create_parquet.sh`** — DuckDB reads the SQLite file (`sqlite_all_varchar=true`) and dumps CSVs / Parquet + a `.duckdb` database.
3. **`create_pg.sh`** — `lbug` runs the Cypher import to build the `.lbug` property graph, splicing the color columns from `.color_sequences.txt` into the node-table DDL.
4. Cleanup moves outputs into `output_dir`, restores the vizitig `.db`, and drops the temporary `pg_*` tables.

The `.sql`/`.cypher` files under `create_dbs/queries/` are **templates**: `<DBNAME>` (and `<COLORSEQUENCE>`) placeholders are substituted with `sed` into a temp file before execution. When editing them, preserve those placeholders.

## Relational schema (the contract every backend implements)

```
nodes(name)
edges(id, source, target)
colors(name, color_1, ..., color_n)      -- per-color abundance
sequences(name, value)                   -- value = unitig sequence
degrees(name, total, color_1, ..., color_n)
```
Node `name`s are integers (ids). Color columns are named after vizitig color/metadata ids, so column sets differ per graph — SQL that hardcodes color names is graph-specific.

## RDF formats (`sqlite_to_rdf.py`)

Emits nested formats where format _k_ is a subgraph of format _k_+1 (base IRI `http://example.org/`):
- **Format 1** (`export_format_1`, `*_1.nt`): unitig nodes, `ex:sequence`, `ex:successor` edges, and reified `ex:colour`/`ex:abundance` (reification carries per-color abundance). No degrees.
- **Format 2** (`export_format_2`, `*_2.nt`): adds `ex:total_degree` per node and `ex:degree` per color reification (from the `degrees` table).
- Format 3 is planned but not implemented.

## Queries

`querying/queries.md` defines the benchmark queries and their semantics (tips, bicolouration, bounded/one-end/two-ends/coloured reachability, bubbles, sequence containment). Each query lives under `querying/<queryclass>/` with per-language variants:
- `.sql` (SQLite/DuckDB), `.py` (vizitig + networkx), `.cypher` (property graph), `.sparql` (RDF).
- `.py` queries are standalone scripts invoked as `python <query.py> <graph> <params…>` (they load the vizitig graph with `get_graph` and run networkx algorithms); `benchmark.sh` runs them on the `vizitig` engine. A `.py` and a `.sql` in the same class share one `.params` file when they share a basename (e.g. `reachability_oneend.{sql,py,params}`).
- SPARQL files are suffixed `_1`, `_2`, … — the suffix is the **minimum RDF format** needed to express that query (e.g. `bicolouration_1` works on format 1; coloured reachability is expected to need format 3). A query with multiple SPARQL variants expresses the same question differently per format.

Some queries take parameters (e.g. bicolouration's two colours, reachability's start node). For SQL these are handled by templates: a `.sql` file uses `<PLACEHOLDER>` tokens and a sibling `<queryname>.params` file supplies concrete values, one row per (graph, parameter instance):

```text
# <dbname>      <COLOUR_A>              <COLOUR_B>
cic_k31_f1      CIC_exons              ENST00000940332.1
```

`benchmark.sh` reads the placeholder names from the header comment (the line containing `<dbname>`), and for each data row whose first field matches the current graph it substitutes the values (in file order) and runs the query, labelling results `queryname[val1,val2,…]`. Colour columns may contain dots, so quote placeholders that stand for column names in the SQL (`"<COLOUR_A>"`). A query with no `.params` file runs verbatim.

A params value may be a comma-separated union of single values and numeric ranges `start:stop:step` (step optional, default 1; both ends inclusive). E.g. `1:20:1,20:30:2,30:50:5` expands to 1–20, 22 24 26 28 30, 35 40 45 50 (overlaps deduped). Every field is expanded and the **Cartesian product** across fields is run, so a row with two ranged fields runs every combination.

When a query's **shape** (not just its values) depends on a parameter, use a generator instead of a template: a `<queryname>.sql.sh` script that prints the SQL to stdout, given the parameter values as positional arguments (in the same order as its `<queryname>.params` header). `benchmark.sh` calls the generator once per params row. Example: `bounded_reachability_joins.sql.sh <SOURCE> <MAXDIST>` emits a join-only bounded reachability whose number of self-joins grows with `MAXDIST`, as a benchmark contrast to the recursive-CTE `bounded_reachability.sql`. Both live in `querying/bounded_reachability/`, so they share the query _class_ (the directory) and are told apart by query name. Generators require a `.params` file.

## Docs

`howto/` (in French): `ExportRdfEtRequetes.md` details the RDF formats and query conventions; `Qlever.md` covers standing up a Qlever SPARQL endpoint from a `.nt` file (Qleverfile template, indexing, Docker troubleshooting).

## Notes

- The `dbs/` directory is gitignored — generated artifacts, not source.
- `create_dbs/sqlite-export.sh` is a standalone helper (hardcoded Linux `SQLITEHOME`) for dumping arbitrary SQLite tables to CSV; not part of the main pipeline.
