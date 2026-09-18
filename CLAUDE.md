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
./benchmark.py timeout_ms [db_dir] [output_dir] [queries_dir] [--faster] [--select] [--max-ram-mb N] [--max-disk-mb N]
# e.g. ./benchmark.py 5000 dbs results queries
```
`timeout_ms` is mandatory; `db_dir`/`output_dir`/`queries_dir` are optional and positional (defaults `dbs`/`results`/`queries`), resolved relative to the current working directory. All four engines (`sqlite3`, `duckdb`, `networkdisk_3port`, `networkdisk_3port_ram`) always run unless narrowed with `--select`. `networkdisk_3port`/`networkdisk_3port_ram` run the same `.py` query file twice — disk-backed vs. `G.copy_to_networkx()` in RAM, chosen via the `GRAPH_BACKEND` env var that every query reads through `graph_backend.py` — so no query is duplicated to get both timings. Most reachability/bubbles queries run against the "3-port" state-expansion of the graph (`graph_backend.get_port_graph()`, see "Directed-path semantics" below) rather than the plain DBG; tips/bicolouration don't need that and use `graph_backend.get_graph()` instead, under the same disk/RAM toggle. `--faster` lets a class opt in (via a `# <faster-monotonic>` header in its `.params` file) to skipping larger values of its last parameter once a smaller one times out. `--select` interactively restricts which graphs/classes/engines run. Every experiment's peak RSS/disk consumption is recorded in `time.csv` regardless of limits; `--max-ram-mb`/`--max-disk-mb` additionally cap them, reporting a clean `OOM`/`DISKFULL` status instead of letting a runaway query (e.g. `bounded_reachability_joins.sql.sh`'s deliberately-exponential walk enumeration) crash the whole run or fill the disk. **Full flag semantics, `output_dir` layout (`time.csv`/`errors.log`/`outputs/`/`mismatches.log`), and the console report format are in [DEVELOPMENT.md](DEVELOPMENT.md).**

There is no build system, linter, or test suite — the project is shell/SQL/Python scripts driving external CLIs.

## Export pipeline (how `export_all.sh` works)

The stages are strictly ordered because each consumes the previous stage's output:

1. **`export_sqlite.py`** — reads the vizitig graph via `vizitig.info.get_graph` and builds a fresh `<graph>.sqlite` (leaving the original vizitig DB untouched). It copies `nodes`/`edges`/`node_data`, then derives the benchmark's canonical tables from `node_data`. `edges` additionally gets `leftsign`/`rightsign` columns (the strand orientation `--`/`-+`/`+-`/`++`, split into two `1`/`-1`-valued columns — see "Relational schema" below), LEFT JOINed from vizitig's `edge_data1`: that table stores both key and value JSON-encoded (`"sign"`, `"++"`), so the quotes are stripped with `TRIM(value, '"')` before splitting. A graph built without `vizitig create --edge-annotation` has no such rows, and the LEFT JOIN leaves `leftsign`/`rightsign` NULL rather than dropping every edge.
   - `colors` — one column per color (abundance, pivoted out of `node_data`).
   - `sequences` — the unitig sequence for each node (`node_data` rows with `key = -1`).
   - `annotations` — one `(node, "Type(id)")` row per annotation of a node, for every metadata type but `Color` (`Exon`, `Gene`, `Transcript`, `CDS`, …, as listed in the graph's `types_list`). vizitig stores these in `node_data` exactly like colors, keyed by the metadata's encoded key, so the export joins `node_data` against a key→label table built from `graph.metadata.get_all_by_type(...)`. A graph built without `vizitig annotate` (e.g. `cic_k31_f1`) has no such metadata and gets an empty table.
   - `degrees` — total degree plus per-color degree, computed by joining `nodes`/`edges`/`colors`.
   - `pg_unitigs` / `pg_to` / `pg_annotations` — **temporary** tables shaped for the property-graph import; dropped again at the end of `export_all.sh`. The node-to-annotation relation needs no staging table of its own: `annotations` is already `(FROM, TO)`-shaped, and the Cypher import COPYs `annotations.csv` directly.
   It also writes the color-column DDL fragment to a path given as its 2nd argument, for the Cypher stage.
2. **`export_3port_graph.py`** — builds `<graph>_3port.graphdb`, the "3-port" state-expansion of the `edges` table's leftsign/rightsign columns (see "Directed-path semantics" below), as a networkdisk-backed graph. The extension is deliberately not `.db`: `~/.vizitig/data` is also where vizitig's own graphs live, and `vizitig.info.graphs_list()` enumerates them by globbing `*.db` there, so a `.db` file would show up as a bogus graph in `vizitig info` and friends (see `port_graph.PORT_GRAPH_SUFFIX`). Unlike every other stage here, its output isn't moved into `output_dir` at the end — like the vizitig `.db` itself, it stays in `~/.vizitig/data`, since it's consulted live by `.py` queries (`graph_backend.get_port_graph()`) rather than exported as a portable per-backend representation.
3. **`export_csv.sh`** and **`export_parquet.sh`** — DuckDB reads the SQLite file (`sqlite_all_varchar=true`) and dumps CSVs / Parquet + a `.duckdb` database.
4. **`export_pg.sh`** — `lbug` runs the Cypher import to build the `.lbug` property graph, splicing the color columns from the path given as its 2nd argument into the node-table DDL. `export_all.sh` creates this path with `mktemp` and passes the same one to both `export_sqlite.py` and `export_pg.sh`, so two exports running at once never share a file (the old design used a fixed `~/.vizitig/data/.color_sequences.txt`, which could be deleted by one export's cleanup while another was still reading it).
5. Cleanup moves outputs into `output_dir`, restores the vizitig `.db`, and drops the temporary `pg_*` tables.

The `.sql`/`.cypher` files under `export_dbs/templates/` (and `build_graphs/templates/`) are **templates**: placeholders are substituted with `sed` into a temp file before execution. When editing them, preserve those placeholders. SQL templates use the `:NAME` sigil (`:DBNAME`, `:SOURCE`, `:MAXDIST`, `:OUTNAME`) so that a SQL formatter parses them as named parameters and leaves them intact; the Cypher template keeps the older `<NAME>` form (`<DBNAME>`, `<COLORSEQUENCE>`), since `:` is Cypher's label sigil. Note that `<...>` in a script's usage line (e.g. `restrict_reachability.sh <base_graph> <SOURCE> <MAXDIST>`) is CLI metavariable notation, not a substitution placeholder.

## Repository layout

Graph creation and graph export are two separate stages, in two directories:
- **`build_graphs/`** — builds vizitig graphs into `~/.vizitig/data` (`build_cic.sh`, `build_chr21.sh`, `restrict_reachability.sh`, plus `templates/restrict_reachable.sql`). Nothing here touches `dbs/`.
- **`export_dbs/`** — exports an existing vizitig graph into the benchmark backends (`export_all.sh` and the per-format `create_*.sh`/`export_sqlite.py`, `export_rdf.py`, plus `templates/`). Nothing here builds a graph.

## Relational schema (the contract every backend implements)

```
nodes(name)
edges(id, source, target, leftsign, rightsign)  -- strand orientation, NULL if unannotated
colors(name, color_1, ..., color_n)      -- per-color abundance
sequences(name, value)                   -- value = unitig sequence
degrees(name, total, color_1, ..., color_n)
annotations(name, annotation)            -- annotation = "Type(id)", non-Color metadata
```
Node `name`s are integers (ids). Color columns are named after vizitig color/metadata ids, so column sets differ per graph — SQL that hardcodes color names is graph-specific. `edges.leftsign`/`edges.rightsign` together encode the strand orientation (`--`/`-+`/`+-`/`++`) that vizitig's `--edge-annotation` records: each is `1` for `+`, `-1` for `-`, and both are NULL for any graph built without that flag, so SQL that filters on them should tolerate NULL. See queries/queries.md's "On directed paths" for the semantics this encodes, and `port_graph.py` for how `.py` queries implement the same semantics via a state-expansion graph (`graph_backend.get_port_graph()`, built ahead of time by `export_dbs/export_3port_graph.py`).

## RDF formats (`export_rdf.py`)

Emits nested formats where format _k_ is a subgraph of format _k_+1 (base IRI `http://example.org/`):
- **Format 1** (`export_format_1`, `*_1.nt`): unitig nodes, `ex:sequence`, `ex:successor` edges, reified `ex:colour`/`ex:abundance` (reification carries per-color abundance), and reified `ex:leftsign`/`ex:rightsign` per annotated edge (`ex:edgeSource`/`ex:edgeTarget` link the reification blank node to its endpoints; same `1`/`-1` encoding as the SQL `edges.leftsign`/`rightsign` columns, as `xsd:byte` literals; edges from a graph built without `--edge-annotation` emit no reification at all). No degrees.
- **Format 2** (`export_format_2`, `*_2.nt`): adds `ex:total_degree` per node and `ex:degree` per color reification (from the `degrees` table).
- **Format 3** (`export_format_3`, `*_3.nt`): adds, per color, direct edges between successors that both have that color (`iter_colour_triples_format_3`) — needed for coloured reachability. See `howto/ExportRdfEtRequetes.md` for details.

## Queries

`queries/queries.md` defines the benchmark queries and their semantics (tips, bicolouration, bounded/one-end/two-ends/coloured reachability, bubbles, sequence containment). Each query lives under `queries/<queryclass>/` with per-language variants:
- `.sql` (SQLite/DuckDB), `.py` (vizitig + networkx), `.cypher` (property graph), `.sparql` (RDF).
- `.py` queries are standalone scripts invoked as `python <query.py> <graph> <params…>` (they load a graph via `graph_backend.py` and run networkx algorithms — `get_graph` for the plain DBG, `get_port_graph` for the 3-port state-expansion most reachability/bubbles queries need); `benchmark.py` runs them on the `networkdisk_3port` engine. Every query file in a class shares the class's one params file — see below.
- SPARQL files are suffixed `_1`, `_2`, … — the suffix is the **minimum RDF format** needed to express that query (e.g. `bicolouration_1` works on format 1; coloured reachability is expected to need format 3). A query with multiple SPARQL variants expresses the same question differently per format.

Every query class has exactly **one** shared `<queryclass>/<queryclass>.params` file — even a non-parametric class like `tips/` has one. It declares the output column types (mandatory, e.g. `# <output> node:int dist:int`), and optionally which columns to exempt from the cross-engine mismatch digest (`# <digest-exclude> path`, for columns like a shortest path that are legitimately non-unique) and, if the class is parametric, a `<dbname>` header naming placeholders plus one data row per (graph, parameter instance). **Full syntax, including range expansion (`start:stop:step`) and `.sql.sh` generator scripts for parameter-dependent query shapes, is in [DEVELOPMENT.md](DEVELOPMENT.md).**

## Docs

`README.md` is the user-facing quick start; `DEVELOPMENT.md` is the detailed reference for `benchmark.py` (flags, `output_dir` layout, `.params` syntax) and the on-disk schemas — this file (`CLAUDE.md`) covers the export pipeline's internals and repository layout instead of repeating that reference. `howto/` (in French): `ExportRdfEtRequetes.md` details the RDF formats and query conventions; `Qlever.md` covers standing up a Qlever SPARQL endpoint from a `.nt` file (Qleverfile template, indexing, Docker troubleshooting).

## Notes

- The `dbs/` directory is gitignored — generated artifacts, not source.
- `export_dbs/sqlite_export.sh` is a standalone helper (hardcoded Linux `SQLITEHOME`) for dumping arbitrary SQLite tables to CSV; not part of the main pipeline.

## Guardrail: query semantics

Never change the core algorithm/logic of a query implementation (e.g. swapping `nx.descendants` for `nx.has_path`, changing which graph/columns a query reads, altering how results are computed) without asking the user to confirm first, even if the change looks like a pure efficiency win with no behavioral difference. Cosmetic edits (formatting, variable renames) don't need this; comments are not cosmetic, see below. Flag the proposed change and what you believe it preserves/changes, then wait for explicit go-ahead before editing.

## Guardrail: comments

Comment edits are not cosmetic. Before adding, rewording, or deleting a comment on your own initiative (anywhere in the repo), show the user the proposed change and wait for explicit go-ahead. This does not apply to updating a comment that a requested code change has made wrong.
