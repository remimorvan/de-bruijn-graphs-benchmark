# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A benchmark that measures how different database technologies perform when querying **de Bruijn graphs** (DBGs). A single genomic DBG (built once with `vizitig`) is exported into several equivalent representations, and the same set of graph queries is run against each backend so their runtimes can be compared.

Backends / representations produced per graph:
- **SQLite** (`*.sqlite`) — the canonical relational form; all other exports derive from it.
- **DuckDB + Parquet** (`*.duckdb`, `*_parquet/`) — columnar relational.
- **CSV** (`*_csv/`) — one file per table.
- **Property graph** (`*.lbug`) — Kùzu database, queried with Cypher via the `lbug` CLI.
- **RDF** (`*_N.nt`) — N-Triples, queried with SPARQL (typically served via Qlever). Not part of `export_all.sh`; generated separately with `export_rdf.py`.

## Prerequisites

External tools must be on `PATH` (see `README.md`): a Python venv with `vizitig` installed, plus `sqlite3`, `duckdb`, and `lbug` (Kùzu / "ladybugdb"). The `venv` symlink points at the sibling `vizitig` checkout. `vizitig` stores its graphs under `~/.vizitig/data`.

## Common commands

Build a de Bruijn graph from FASTA data (writes a graph into `~/.vizitig/data`):
```
./build_graphs/build_cic.sh      # CIC gene, 31-mers, no filter → graph 'cic_k31_f1'
./build_graphs/build_chr21.sh    # human chromosome 21          → graph 'chr21_k31_f1'
```

Restrict an existing graph to the nodes reachable from a source node within a
bounded number of edges, writing a smaller derived graph (useful for queries
that don't scale to the full genome, e.g. path enumeration, bubble detection):
```
./build_graphs/restrict_reachability.sh <base_graph> <SOURCE> <MAXDIST>
# e.g. ./build_graphs/restrict_reachability.sh chr21_k31_f1 0 20 → graph 'chr21_k31_f1_reach0d20'
```

Export a built graph into all relational + property-graph representations:
```
./export_dbs/export_all.sh <graph_name> <output_dir>
# e.g. ./export_dbs/export_all.sh cic_k31_f1 dbs
```
`output_dir` must not already exist but its parent must. Graph names encode parameters: `<data>_k<kmer>_f<filter>`.

Generate the RDF exports (writes `<graph>_1.nt`, `<graph>_2.nt`, and `<graph>_3.nt` in the current directory):
```
python3 export_dbs/export_rdf.py <graph_name>
```

Run the query benchmark (times every `queries/*/*.{sql,py}` against each graph, on all four engines — no redirection needed, everything is written directly to `output_dir`):
```
./benchmark.py timeout_ms [db_dir] [output_dir] [queries_dir] [--faster] [--select]
# e.g. ./benchmark.py 5000 dbs results queries
```
`timeout_ms` is mandatory (queries that exceed it get the value `TIMEOUT`); the rest are optional and positional, in that order: `db_dir` (default `dbs`), `output_dir` (default `results`, created if missing), `queries_dir` (default `queries`). Paths are resolved relative to the current working directory, not the script's own location — run it from the repo root for the defaults to line up. All four engines (`sqlite3`, `duckdb`, `vizitig`, `vizitig_ram`) always run, unless narrowed down interactively with `--select`. `vizitig` and `vizitig_ram` run the exact same `.py` query file, once against the vizitig graph as vizitig hands it back (disk-backed, via networkdisk/SQLite) and once against `G.copy_to_networkx()` (the same graph copied into a plain in-memory networkx graph first) — every query file loads its graph via `graph_backend.get_graph()` (not `vizitig.info.get_graph()` directly), which reads the `GRAPH_BACKEND` env var (`disk`/`ram`) that `benchmark.py` sets per subprocess, so no query is duplicated to get both timings. `--faster` (a real flag, may appear anywhere in the arguments; off by default) makes the benchmark give up early, but only for classes whose `.params` file opts in with a header line that is exactly `# <faster-monotonic>` — an explicit assertion that whichever placeholder is declared last in the class's params header (e.g. `MAXDIST` in `<dbname> <SOURCE> <MAXDIST>`) is a genuine cost knob, where a larger value can only make the query at least as expensive. This can't be inferred from field position alone (a colour name or an unrelated node id has no such ordering), so classes that don't opt in always run every combo under `--faster` exactly as if the flag were off for them. For an opted-in class, combos are grouped by every field except the last and, within a group, tried in ascending order of that last field; once a `(query, engine)` times out, every larger value in the same group is reported `SKIPPED` for that `(query, engine)` instead of being run (other engines, and other groups such as a different `SOURCE`, are unaffected). Reordering an opted-in class's header changes which field this claim applies to, so keep the intended field declared last. `--select` (also real, also off by default) interactively prompts — via a terminal checkbox menu, falling back to a plain numbered prompt if stdin/stdout isn't a TTY — for which graphs, query classes, and engines to run, restricting the run to that subset (e.g. to re-run one query class on one engine after fixing a bug, without waiting on the rest).

`output_dir` contains everything the run produces:
- `time.csv` — header `database,engine,query class,query,time (in ms)` (query class is the query's directory). The time is wall-clock, measured around each `subprocess.run` call. A query an engine cannot run gets `ERROR`; `TIMEOUT` if it exceeds `timeout_ms`; `SKIPPED` if `--faster` gave up on it.
- `errors.log` — for every `ERROR` row, the engine's full error message verbatim (a sidecar log, keeping `time.csv` itself just numbers/statuses). A query an engine cannot run — rejected SQL, a held DuckDB lock (close other `duckdb` sessions on the file), a missing db file, or a Python error — gets the value `ERROR` in `time.csv` and a matching block here; a killed process (e.g. DuckDB OOM on a large self-join) leaves no message and is noted as such.
- `outputs/` — for every **successful** experiment, its query output as CSV, at `outputs/<queryclass>/<params>/<query>__<database>__<engine>.csv` — one directory per (query class, parameter instance), shared by every query variant/database/engine for that combination, so neither the class nor the params need repeating in the filename (a non-parametric class like `tips` has no `<params>` directory level at all: `outputs/tips/<query>__<database>__<engine>.csv`). Each file is one row per line, **sorted** for a deterministic order — normalized the same way across all three engines (SQL queries are re-run internally with `.headers off`/`.mode csv`; a `.py` query's printed lines — bare scalars or an already-printed tuple — are parsed and re-encoded through Python's `csv` module), so the files for the same query are directly diffable across engines. `.mode csv` (unlike `.mode quote`) doesn't add SQL-type-based quoting, so a VARCHAR column holding an integer-looking string (as in DuckDB's `sqlite_all_varchar=true` export) renders identically to a native `INT` column. `TIMEOUT`/`ERROR`/`SKIPPED` experiments write no file here; a successful-but-empty result still writes a 0-byte file.

Saving `outputs/` doesn't add measurable overhead to the recorded time: the timed `subprocess.run` call writes its stdout straight to a temp file (OS-level redirection, exactly like shell `>`, with no Python-side buffering/decoding of potentially large output) — only *after* timing stops is that file read back, sorted/normalized, and moved into place; this was verified empirically (a 300k-row query: ~101–110ms discarding output vs ~105–107ms redirecting to a file vs ~114ms with Python-side `PIPE` capture — the old, since-removed opt-in design). Sorting happens in this same post-processing step using each column's declared type (see below), so numeric columns sort as integers, not text, and it never affects the recorded timing — no query file needs its own `ORDER BY`/`.sort()` just to be comparable across engines (or measured; a query's own sort algorithm would otherwise become part of its timing). One known gap: NULL renders as an empty CSV field in sqlite3 but as the literal text `NULL` in duckdb; declared-`int` columns tolerate this (an unparseable field just sorts after every valid int, rather than aborting the run) but it isn't otherwise normalized.

**Console report.** Every query file within one query class (directory) is considered comparable — e.g. `bounded_reachability_recursive.sql`, `bounded_reachability_joins.sql.sh` and `bounded_reachability_shortestpath.py` all answer "nodes reachable from SOURCE within MAXDIST" — so for a given (graph, SOURCE, MAXDIST) they form one **section**. As soon as every query/engine combination for a section has finished, that section prints to stdout immediately (flushed explicitly, since stdout is fully block-buffered rather than line-buffered whenever it isn't a terminal — e.g. piped, redirected, or `tail -f`'d — so without an explicit flush a "printed" section can sit unseen in Python's buffer well after it's done): engines ranked fastest to slowest (`TIMEOUT`, then `SKIPPED`, then `ERROR` last, since none of those produced a valid timing), colored (auto-disabled when stdout isn't a TTY), and flagged if the section's successful engines don't all produce identical output (content digest mismatch) — this is the same identical-output check backing `outputs/`, just compared across every query sharing that class+parameters. Any mismatched section is also written to `mismatches.log` (each engine's row count and digest). A final tally (`✓ all matched` / `⚠ N sections mismatched`) prints after the run.

There is no build system, linter, or test suite — the project is shell/SQL/Python scripts driving external CLIs.

## Export pipeline (how `export_all.sh` works)

The stages are strictly ordered because each consumes the previous stage's output:

1. **`export_sqlite.py`** — reads the vizitig graph via `vizitig.info.get_graph` and builds a fresh `<graph>.sqlite` (leaving the original vizitig DB untouched). It copies `nodes`/`edges`/`node_data`, then derives the benchmark's canonical tables from `node_data`. `edges` additionally gets a `sign` column (the strand orientation `--`/`-+`/`+-`/`++`), LEFT JOINed from vizitig's `edge_data1`: that table stores both key and value JSON-encoded (`"sign"`, `"++"`), so the quotes are stripped with `TRIM(value, '"')`. A graph built without `vizitig create --edge-annotation` has no such rows, and the LEFT JOIN leaves `sign` NULL rather than dropping every edge.
   - `colors` — one column per color (abundance, pivoted out of `node_data`).
   - `sequences` — the unitig sequence for each node (`node_data` rows with `key = -1`).
   - `degrees` — total degree plus per-color degree, computed by joining `nodes`/`edges`/`colors`.
   - `pg_unitigs` / `pg_to` — **temporary** wide tables shaped for the property-graph import; dropped again at the end of `export_all.sh`.
   It also writes the color-column DDL fragment to a path given as its 2nd argument, for the Cypher stage.
2. **`export_csv.sh`** and **`export_parquet.sh`** — DuckDB reads the SQLite file (`sqlite_all_varchar=true`) and dumps CSVs / Parquet + a `.duckdb` database.
3. **`export_pg.sh`** — `lbug` runs the Cypher import to build the `.lbug` property graph, splicing the color columns from the path given as its 2nd argument into the node-table DDL. `export_all.sh` creates this path with `mktemp` and passes the same one to both `export_sqlite.py` and `export_pg.sh`, so two exports running at once never share a file (the old design used a fixed `~/.vizitig/data/.color_sequences.txt`, which could be deleted by one export's cleanup while another was still reading it).
4. Cleanup moves outputs into `output_dir`, restores the vizitig `.db`, and drops the temporary `pg_*` tables.

The `.sql`/`.cypher` files under `export_dbs/templates/` (and `build_graphs/templates/`) are **templates**: `<DBNAME>`, `<COLORSEQUENCE>`, `<SOURCE>`, `<MAXDIST>`, `<OUTNAME>` placeholders are substituted with `sed` into a temp file before execution. When editing them, preserve those placeholders.

## Repository layout

Graph creation and graph export are two separate stages, in two directories:
- **`build_graphs/`** — builds vizitig graphs into `~/.vizitig/data` (`build_cic.sh`, `build_chr21.sh`, `restrict_reachability.sh`, plus `templates/restrict_reachable.sql`). Nothing here touches `dbs/`.
- **`export_dbs/`** — exports an existing vizitig graph into the benchmark backends (`export_all.sh` and the per-format `create_*.sh`/`export_sqlite.py`, `export_rdf.py`, plus `templates/`). Nothing here builds a graph.

## Relational schema (the contract every backend implements)

```
nodes(name)
edges(id, source, target, sign)          -- sign = strand orientation, NULL if unannotated
colors(name, color_1, ..., color_n)      -- per-color abundance
sequences(name, value)                   -- value = unitig sequence
degrees(name, total, color_1, ..., color_n)
```
Node `name`s are integers (ids). Color columns are named after vizitig color/metadata ids, so column sets differ per graph — SQL that hardcodes color names is graph-specific. `edges.sign` is one of `--`, `-+`, `+-`, `++` as a string, and is NULL for any graph built without `vizitig create --edge-annotation`, so SQL that filters on it should tolerate NULL.

## RDF formats (`export_rdf.py`)

Emits nested formats where format _k_ is a subgraph of format _k_+1 (base IRI `http://example.org/`):
- **Format 1** (`export_format_1`, `*_1.nt`): unitig nodes, `ex:sequence`, `ex:successor` edges, and reified `ex:colour`/`ex:abundance` (reification carries per-color abundance). No degrees.
- **Format 2** (`export_format_2`, `*_2.nt`): adds `ex:total_degree` per node and `ex:degree` per color reification (from the `degrees` table).
- **Format 3** (`export_format_3`, `*_3.nt`): adds, per color, direct edges between successors that both have that color (`iter_colour_triples_format_3`) — needed for coloured reachability. See `howto/ExportRdfEtRequetes.md` for details.

## Queries

`queries/queries.md` defines the benchmark queries and their semantics (tips, bicolouration, bounded/one-end/two-ends/coloured reachability, bubbles, sequence containment). Each query lives under `queries/<queryclass>/` with per-language variants:
- `.sql` (SQLite/DuckDB), `.py` (vizitig + networkx), `.cypher` (property graph), `.sparql` (RDF).
- `.py` queries are standalone scripts invoked as `python <query.py> <graph> <params…>` (they load the vizitig graph with `get_graph` and run networkx algorithms); `benchmark.py` runs them on the `vizitig` engine. Every query file in a class shares the class's one params file — see below.
- SPARQL files are suffixed `_1`, `_2`, … — the suffix is the **minimum RDF format** needed to express that query (e.g. `bicolouration_1` works on format 1; coloured reachability is expected to need format 3). A query with multiple SPARQL variants expresses the same question differently per format.

Every query class has exactly **one** shared `<queryclass>/<queryclass>.params` file — even a non-parametric class like `tips/` has one (e.g. `tips/tips.params`), purely to declare the output shape (see below). It has up to three jobs:

**Output-type declaration** (mandatory, every class): a header comment naming each output column and its type (`int` or `str`), which drives numeric-vs-text sorting in post-processing (see the `outputs/` entry above):
```text
# <output>      node:int       dist:int
```
Missing or malformed, this aborts the whole run immediately (before any query runs), rather than misbehaving silently.

**Digest exclusion** (optional): a header comment naming output columns (by the names just declared) that are exempt from the cross-engine mismatch digest:
```text
# <digest-exclude>      path
```
For most columns, differing content across engines/query variants means a real bug. But some are legitimately non-unique — a *shortest* path's length is unique even when the path achieving it isn't, so two equally correct answers can differ there. Excluded columns are still sorted and saved to `outputs/` normally, just left out of the mismatch comparison. Absent for a class, every column participates (the default, unchanged from before this existed).

**Placeholders** (only if the class is parametric): a header comment naming them, and one data row per (graph, parameter instance):
```text
# <dbname>      <COLOUR_A>              <COLOUR_B>
cic_k31_f1      CIC_exons              ENST00000940332.1
```
`benchmark.py` reads the placeholder names from the header comment (the line containing `<dbname>`), and for each data row whose first field matches the current graph it substitutes the values (in file order) into every `.sql` file's `<PLACEHOLDER>` tokens (or passes them positionally as argv to `.py`/generator files), labelling results `queryname[val1,val2,…]`. Colour columns may contain dots, so quote placeholders that stand for column names in the SQL (`"<COLOUR_A>"`). A class with no parameters has no `<dbname>` line at all (just the `<output>` line) and every query file in it runs once per graph, verbatim.

A params value may be a comma-separated union of single values and numeric ranges `start:stop:step` (step optional, default 1; both ends inclusive). E.g. `1:20:1,20:30:2,30:50:5` expands to 1–20, 22 24 26 28 30, 35 40 45 50 (overlaps deduped). Every field is expanded and the **Cartesian product** across fields is run, so a row with two ranged fields runs every combination.

When a query's **shape** (not just its values) depends on a parameter, use a generator instead of a template: a `<queryname>.sql.sh` script that prints the SQL to stdout, given the parameter values as positional arguments (in the same order as the class's params header). `benchmark.py` calls the generator once per params row. Example: `bounded_reachability_joins.sql.sh <SOURCE> <MAXDIST>` emits a join-only bounded reachability whose number of self-joins grows with `MAXDIST`, as a benchmark contrast to the recursive-CTE `bounded_reachability_recursive.sql`. Both live in `queries/bounded_reachability/`, so they share the query _class_ (the directory) and are told apart by query name.

## Docs

`howto/` (in French): `ExportRdfEtRequetes.md` details the RDF formats and query conventions; `Qlever.md` covers standing up a Qlever SPARQL endpoint from a `.nt` file (Qleverfile template, indexing, Docker troubleshooting).

## Notes

- The `dbs/` directory is gitignored — generated artifacts, not source.
- `export_dbs/sqlite_export.sh` is a standalone helper (hardcoded Linux `SQLITEHOME`) for dumping arbitrary SQLite tables to CSV; not part of the main pipeline.
