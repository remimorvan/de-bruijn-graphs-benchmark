# AGENTS.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A benchmark that measures how different database technologies perform when querying **de Bruijn graphs** (DBGs). A single genomic DBG (built once with `vizitig`) is exported into several equivalent representations, and the same set of graph queries is run against each backend so their runtimes can be compared.

Backends / representations produced per graph:
- **SQLite** (`*.sqlite`) — the canonical relational form; all other exports derive from it.
- **DuckDB + Parquet** (`*.duckdb`, `*_parquet/`) — columnar relational.
- **CSV** (`*_csv/`) — one file per table.
- **Property graph** (`*.lbug`) — Kùzu database, queried with Cypher via the `lbug` CLI. **Currently disabled**: its stage is commented out of `export_all.sh` (and of `export_sqlite.py`/`sqlite_to_csv.sql`) until it is ported to the current relational schema.
- **RDF** (`*_N.nt`) — N-Triples, queried with SPARQL (typically served via Qlever). Not part of `export_all.sh`; generated separately with `export_rdf.py`. **Out of date**: `export_rdf.py` and the `.sparql`/`.cypher` queries still read the previous schema (`edges.id`, `name` columns, one column per colour, `degrees` table) and have not been ported.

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
./export_dbs/export_all.sh <graph_name>
# e.g. ./export_dbs/export_all.sh cic_k31_f1
```
The outputs always go to `dbs/` at the root of the `code/` worktree, created if missing — that is the only place `benchmark.py` looks for graphs. Graph names encode parameters: `<data>_k<kmer>_f<filter>`.

Generate the RDF exports (writes `<graph>_1.nt`, `<graph>_2.nt`, and `<graph>_3.nt` in the current directory):
```
python3 export_dbs/export_rdf.py <graph_name>
```

Run the query benchmark (times every `queries/*/*.{sql,py}` against each graph, on all four engines — no redirection needed, everything is written directly to the run's own directory under the sibling `results/` worktree):
```
./benchmark.py timeout_ms [--faster] [--select] [--no-commit] [--max-ram-mb N] [--max-disk-mb N] [--results-dir DIR]
# e.g. ./benchmark.py 5000
```
`timeout_ms` is the only positional argument; `dbs/` and `queries/` are fixed next to `benchmark.py` and `results/` is the worktree beside it, so a run doesn't depend on the directory it was launched from (a leftover positional argument is rejected rather than ignored). `dbs/` and `queries/` can't be pointed elsewhere at all; `--results-dir DIR` sends one run's output somewhere else and implies `--no-commit`, for a throwaway run that shouldn't sit in the results worktree. Each run writes to its own `results/<YYYY-MM-DD-HH-MM-SS-UTC>` directory, named for when it was launched. All four engines (`sqlite3`, `duckdb`, `networkdisk_signed`, `networkdisk_signed_ram`) always run unless narrowed with `--select`. `networkdisk_signed`/`networkdisk_signed_ram` run the same `.py` query file twice — disk-backed vs. `G.copy_to_networkx()` in RAM, chosen via the `GRAPH_BACKEND` env var that every query reads through `utils/graph_backend.py` — so no query is duplicated to get both timings. Most reachability/bubbles queries run against the signed graph of the graph (`graph_backend.get_signed_graph()`, see "Directed-path semantics" below) rather than the plain DBG; tips/bicolouration don't need that and use `graph_backend.get_graph()` instead, under the same disk/RAM toggle. `--faster` lets a class opt in (via a `# <faster-monotonic>` header in its `.params` file) to skipping larger values of its last parameter once a smaller one times out. `--select` interactively restricts which graphs/classes/engines run. Results live on `results` — an orphan branch holding only results, run directories at its root — checked out as a **git worktree at `results/`**, a sibling of `code/` rather than a directory inside it, so the directory runs write to is the branch itself (`cd ../results && git log`). A finished run commits its run directory there as `benchmark results <YYYY-MM-DD-HH-MM-SS-UTC> (autocommit)`, then pushes with `push -u origin results`; since the branch shares no history with the code branches, publishing results never publishes code. The worktree is created on demand (`git worktree add --orphan` on a fresh clone), but never over a directory that already holds files. `results/` needs no `.gitignore` entry on the code branch at all, being outside the code worktree entirely — which also means a checkout, rebase or branch switch on the code branch can no longer reach recorded runs. Nothing in the repo deletes `results/` — the `Makefile` deliberately has no `clean` target, since results are recorded data rather than a build artifact. `--no-commit` skips both, and any git failure (no repository, no remote, a rejected push) is reported rather than failing the run; the push is never forced, never interactive, and times out after two minutes. Every experiment's peak RSS/disk consumption is recorded in `time.csv` regardless of limits; `--max-ram-mb`/`--max-disk-mb` additionally cap them, reporting a clean `OOM`/`DISKFULL` status instead of letting a runaway query (e.g. `bounded_reachability_joins.sql.sh`'s deliberately-exponential walk enumeration) crash the whole run or fill the disk. The query outputs themselves are not stored: `result.csv` records each experiment's row count and output hash (engines agree iff those agree), and `query/` keeps every query as it was actually run, with parameters substituted and `.sql.sh` generators resolved to the SQL they emitted. `environment.log` (plus `pip.log`) records what the run ran on — engine/library versions, the vizitig and benchmark checkouts including whether they were dirty, the machine, the storage, and each graph's database files — written before the first experiment and closed with the run's duration. **Full flag semantics, run directory layout (`time.csv`/`result.csv`/`query/`/`errors.log`/`mismatches.log`/`environment.log`/`pip.log`), and the console report format are in [DEVELOPMENT.md](DEVELOPMENT.md).**

There is no build system, linter, or test suite — the project is shell/SQL/Python scripts driving external CLIs.

## Export pipeline (how `export_all.sh` works)

The stages are strictly ordered because each consumes the previous stage's output:

1. **`export_sqlite.py`** — reads the vizitig graph via `vizitig.info.get_graph` and builds a fresh `<graph>.sqlite` (leaving the original vizitig DB untouched). It copies `nodes`/`edges`/`node_data`, then derives the benchmark's canonical tables from `node_data`. `edges` additionally gets `leftsign`/`rightsign` columns (the strand orientation `--`/`-+`/`+-`/`++`, split into two `1`/`-1`-valued columns — see "Relational schema" below), LEFT JOINed from vizitig's `edge_data1`: that table stores both key and value JSON-encoded (`"sign"`, `"++"`), so the quotes are stripped with `TRIM(value, '"')` before splitting. The signs are `NOT NULL`: a graph built without `vizitig create --edge-annotation` has no such rows, so the LEFT JOIN yields NULL signs and the export fails on the constraint rather than silently dropping every edge. Such graphs are not supported.
   - `color_names` — each color's id (`idx`, numbered from 1 in vizitig's metadata order) and name.
   - `colors_by_line` — one `(node, colorid, abundance)` row per nonzero abundance, as vizitig stores it in `node_data` (whose `value` is text, hence the `CAST`).
   - `colors` — the same abundances as one dense array per node, `colors_array[idx]` being color `idx`'s abundance (0 if absent). SQLite has no array type: it is a JSON array there (0-based, `colors_array ->> '$[idx-1]'`), and a native 1-based `INTEGER[]` in DuckDB.
   - `sequences` — the unitig sequence for each node (`node_data` rows with `key = -1`).
   - `annotations` — one `(node, "Type(id)")` row per annotation of a node, for every metadata type but `Color` (`Exon`, `Gene`, `Transcript`, `CDS`, …, as listed in the graph's `types_list`). vizitig stores these in `node_data` exactly like colors, keyed by the metadata's encoded key, so the export joins `node_data` against a key→label table built from `graph.metadata.get_all_by_type(...)`. A graph built without `vizitig annotate` (e.g. `cic_k31_f1`) has no such metadata and gets an empty table.
   - `graph_info` — a single `(name, k)` row: the graph's name and k-mer size, from vizitig's graph metadata (`graph.metadata.name`/`.k`). vizitig does not record the build-time `-f` filter, so it isn't stored.
   - `degrees_total` / `degrees_color` — non-materialized **views** (defined in `templates/degrees_views.sql`, shared with the DuckDB export): out-degree of every node, and per `(node, color)` the number of out-neighbours having that color (nonzero rows only).
   - *(disabled with the property-graph stage)* `pg_unitigs` / `pg_to` / `pg_annotations` — **temporary** tables shaped for the property-graph import, and the color-column DDL fragment written to the path given as its 2nd argument.
2. **`export_signed_graph.py`** — builds `<graph>_signed.graphdb`, the signed graph of the `edges` table's leftsign/rightsign columns, as a networkdisk-backed graph: each node `u` has two states `(u,+)`/`(u,-)` (the last sign of a directed path reaching `u`), and each edge `u → v` with orientation `(l, r)` becomes the single edge `(u,l) → (v,r)`. Directed paths from `u` are then the walks from `(u,+)` and from `(u,-)`, so every `.py` reachability query runs one search per start state and merges them (union of reached nodes, minimum distance). The SQL queries mirror it, seeding their recursion with both `(:SOURCE, 1)` and `(:SOURCE, -1)`. **Not yet ported: bubbles.** `bubbles.sql` still implements the former 3-port semantics (a single virtual start state `(:SOURCE, NULL)`), and `bubbles.py` still imports the removed `port_graph` module, so it fails. The extension is deliberately not `.db`: `~/.vizitig/data` is also where vizitig's own graphs live, and `vizitig.info.graphs_list()` enumerates them by globbing `*.db` there, so a `.db` file would show up as a bogus graph in `vizitig info` and friends (see `signed_graph.SIGNED_GRAPH_SUFFIX`). Unlike every other stage here, its output isn't moved into `dbs/` at the end — like the vizitig `.db` itself, it stays in `~/.vizitig/data`, since it's consulted live by `.py` queries (`graph_backend.get_signed_graph()`) rather than exported as a portable per-backend representation.
3. **`export_csv.sh`** and **`export_parquet.sh`** — DuckDB reads the SQLite file and dumps CSVs (tables only, no views) / a `.duckdb` database + Parquet. The `.duckdb` tables are created with explicit types and primary keys (`sqlite_to_parquet.sql`), `colors_array` is converted from JSON text to `INTEGER[]`, and the degree views are recreated from `degrees_views.sql` (substituted for the `:VIEWS` placeholder and run with `.read`); `EXPORT DATABASE` then writes the typed Parquet files, with the views in `schema.sql`.
4. *(disabled)* **`export_pg.sh`** — `lbug` runs the Cypher import to build the `.lbug` property graph, splicing the color columns from the path given as its 2nd argument into the node-table DDL. `export_all.sh` creates this path with `mktemp` and passes the same one to both `export_sqlite.py` and `export_pg.sh`, so two exports running at once never share a file (the old design used a fixed `~/.vizitig/data/.color_sequences.txt`, which could be deleted by one export's cleanup while another was still reading it).
5. Cleanup moves the exports into `dbs/` (dropping the temporary `pg_*` tables is disabled with the property-graph stage). The vizitig `.db` is not among them: it never leaves `~/.vizitig/data`, so an interrupted export cannot strand the graph itself outside vizitig's view.

The `.sql`/`.cypher` files under `export_dbs/templates/` (and `build_graphs/templates/`) are **templates**: placeholders are substituted with `sed` into a temp file before execution. When editing them, preserve those placeholders. SQL templates use the `:NAME` sigil (`:DBNAME`, `:VIEWS`, `:SOURCE`, `:MAXDIST`, `:OUTNAME`) so that a SQL formatter parses them as named parameters and leaves them intact; the Cypher template keeps the older `<NAME>` form (`<DBNAME>`, `<COLORSEQUENCE>`), since `:` is Cypher's label sigil. Note that `<...>` in a script's usage line (e.g. `restrict_reachability.sh <base_graph> <SOURCE> <MAXDIST>`) is CLI metavariable notation, not a substitution placeholder.

## Repository layout

The repository is checked out as four worktrees, one per branch, so the
different kinds of thing this project produces never sit inside one another.

| directory  | branch              | holds                                        |
|------------|---------------------|----------------------------------------------|
| `.` (root) | `main`              | the README, and nothing else                  |
| `code/`    | `code`              | everything below, plus `dbs/` and `venv`      |
| `results/` | `results`           | one directory per recorded run, at its root   |
| `paper/`   | `paper`             | the write-up (`main.tex`)                     |

The four branches share no history with one another, so publishing results or
the paper never publishes code. `main` is the repository's default branch and
holds only `README.md`, which is what a plain `git clone` gives you and where
the setup instructions live; `code/` is a worktree checked out beside it.

Inside `code/`, graph creation and graph export are two separate stages, in two directories:
- **`build_graphs/`** — builds vizitig graphs into `~/.vizitig/data` (`build_cic.sh`, `build_chr21.sh`, `restrict_reachability.sh`, plus `templates/restrict_reachable.sql`). Nothing here touches `dbs/`.
- **`export_dbs/`** — exports an existing vizitig graph into the benchmark backends (`export_all.sh` and the per-format `create_*.sh`/`export_sqlite.py`, `export_rdf.py`, plus `templates/`). Nothing here builds a graph.
- **`utils/`** — a Python package of shared helpers, imported as `utils.<module>` (the code worktree's root is on `PYTHONPATH`: `benchmark.py` sets it for `.py` queries, `export_signed_graph.py` inserts it into `sys.path`): `graph_backend.py` and `signed_graph.py` (used by `.py` queries), `environment.py` (used by `benchmark.py`, which imports it directly, to probe the engines/machine/databases for `environment.log`; every probe there falls back to `unavailable` rather than raising, so it can never abort a run), and `shard_color.py`, which colours a vizitig graph with one colour per file of a folder, like `vizitig color GRAPH --folder FOLDER`, but split over s copies of the graph coloured in parallel, then merged. Run it from `code/` as `python -m utils.shard_color GRAPH FOLDER --shards s --workdir DIR`. The merge depends on vizitig internals: a colour's `node_data1` key is `-(offset + 10)`, where offset is its insertion index in the metadata graph, so the shards' keys collide and are remapped.

## Relational schema (the contract every backend implements)

```
nodes(node)                                     -- PK node
edges(source, target, leftsign, rightsign)      -- PK (source, target); strand orientation
sequences(node, sequence)                       -- PK node
annotations(node, annotation)                   -- PK (node, annotation); annotation = "Type(id)", non-Color metadata
color_names(idx, name)                          -- PK idx; colors numbered from 1
colors(node, colors_array)                      -- PK node; colors_array[idx] = abundance of color idx (0 if absent)
colors_by_line(node, colorid, abundance)        -- PK (node, colorid); colorid = color_names.idx; nonzero abundances only
graph_info(name, k)                             -- PK name; exactly one row: the graph's name and k-mer size
degrees_total(node, total)                      -- view: out-degree
degrees_color(node, colorid, degree)            -- view: out-neighbours having colour colorid; nonzero degrees only
```
Constraints, identical in SQLite and DuckDB: every column is `NOT NULL`; every `node`/`source`/`target` column is a foreign key to `nodes(node)`, and `colors_by_line.colorid` to `color_names(idx)`; `color_names.name` is `UNIQUE`; `CHECK`s enforce `leftsign`/`rightsign IN (-1, 1)` and `abundance <> 0` (`-1` is how `vizitig color` records bare presence, for colours added without `--abundances`). DuckDB enforces them all on load; SQLite enforces all but the foreign keys (declared, but `PRAGMA foreign_keys` is off by default). In SQLite, `edges`, `colors_by_line` and `annotations` (the composite-key tables) are `WITHOUT ROWID`, i.e. stored clustered on their primary key. Node ids are integers. Types: ids `INTEGER`, signs `INTEGER` in SQLite / `TINYINT` in DuckDB, `sequence`/`annotation`/`name` text, abundances and degrees integers. `colors_array` is JSON text in SQLite and `INTEGER[]` in DuckDB, so array-layout queries need one file per engine (see "Queries" below); `colors_by_line` is the engine-portable layout of the same data. `(source, target)` is a key because vizitig's own `edges1` has `UNIQUE (source, target)` — one strand orientation per ordered pair (see queries/queries.md on the `A^k` self-loop). `edges.leftsign`/`edges.rightsign` together encode the strand orientation (`--`/`-+`/`+-`/`++`) that vizitig's `--edge-annotation` records: each is `1` for `+`, `-1` for `-`. See queries/queries.md's "On directed paths" for the semantics this encodes, and `utils/signed_graph.py` for how `.py` queries implement the same semantics via a state-expansion graph (`graph_backend.get_signed_graph()`, built ahead of time by `export_dbs/export_signed_graph.py`).

## RDF formats (`export_rdf.py`)

Emits nested formats where format _k_ is a subgraph of format _k_+1 (base IRI `http://example.org/`):
- **Format 1** (`export_format_1`, `*_1.nt`): unitig nodes, `ex:sequence`, `ex:successor` edges, reified `ex:colour`/`ex:abundance` (reification carries per-color abundance), and reified `ex:leftsign`/`ex:rightsign` per annotated edge (`ex:edgeSource`/`ex:edgeTarget` link the reification blank node to its endpoints; same `1`/`-1` encoding as the SQL `edges.leftsign`/`rightsign` columns, as `xsd:byte` literals; edges from a graph built without `--edge-annotation` emit no reification at all). No degrees.
- **Format 2** (`export_format_2`, `*_2.nt`): adds `ex:total_degree` per node and `ex:degree` per color reification (from the former `degrees` table — out of date, see above).
- **Format 3** (`export_format_3`, `*_3.nt`): adds, per color, direct edges between successors that both have that color (`iter_colour_triples_format_3`) — needed for coloured reachability. See `howto/ExportRdfEtRequetes.md` for details.

## Queries

`queries/queries.md` defines the benchmark queries and their semantics (tips, bicolouration, bounded/one-end/two-ends/coloured reachability, bubbles, sequence containment). Each query lives under `queries/<queryclass>/` with per-language variants:
- `.sql` (SQLite/DuckDB; `<q>.sqlite.sql` / `<q>.duckdb.sql` restrict a query to that one engine, recorded under query name `<q>` — used where the dialects differ, e.g. `colors_array` indexing), `.py` (vizitig + networkx), `.cypher` (property graph), `.sparql` (RDF).
- `.py` queries are standalone scripts invoked as `python <query.py> <graph> <params…>` (they load a graph via `utils/graph_backend.py` and run networkx algorithms — `get_graph` for the plain DBG, `get_signed_graph` for the signed graph most reachability/bubbles queries need); `benchmark.py` runs them on the `networkdisk_signed` engine. Every query file in a class shares the class's one params file — see below.
- SPARQL files are suffixed `_1`, `_2`, … — the suffix is the **minimum RDF format** needed to express that query (e.g. `bicolouration_1` works on format 1; coloured reachability is expected to need format 3). A query with multiple SPARQL variants expresses the same question differently per format.

Every query class has exactly **one** shared `<queryclass>/<queryclass>.params` file — even a non-parametric class like `tips/` has one. It declares the output column types (mandatory, e.g. `# <output> node:int dist:int`), and optionally which columns to exempt from the cross-engine mismatch digest (`# <digest-exclude> path`, for columns like a shortest path that are legitimately non-unique) and, if the class is parametric, a `<dbname>` header naming placeholders plus one data row per (graph, parameter instance). **Full syntax, including range expansion (`start:stop:step`) and `.sql.sh` generator scripts for parameter-dependent query shapes, is in [DEVELOPMENT.md](DEVELOPMENT.md).**

## Docs

`README.md` is the user-facing quick start; `notes/MANY_COLOURS.md` reports what colouring a graph with thousands of samples costs in vizitig (measurements on 2k/5k/10k SARS-CoV-2 genomes), why, what `utils/shard_color.py` buys, and how specialised colored-dBG indexes represent colours instead; `DEVELOPMENT.md` is the detailed reference for `benchmark.py` (flags, run directory layout, `.params` syntax) and the on-disk schemas — this file (`AGENTS.md`) covers the export pipeline's internals and repository layout instead of repeating that reference. `howto/` (in French): `ExportRdfEtRequetes.md` details the RDF formats and query conventions; `Qlever.md` covers standing up a Qlever SPARQL endpoint from a `.nt` file (Qleverfile template, indexing, Docker troubleshooting). `notes/` holds findings — what an investigation measured and concluded, written once and left to stand — as against the maintained reference at the root; `howto/` holds procedures.

## Notes

- The `dbs/` directory is gitignored — generated artifacts, not source.
- `export_dbs/sqlite_export.sh` is a standalone helper (hardcoded Linux `SQLITEHOME`) for dumping arbitrary SQLite tables to CSV; not part of the main pipeline.
- Export performance gotchas (measured on `covid2k_k31_f1`, 19 M `colors_by_line` rows):
  - networkdisk's `add_nodes_from` falls back to one `add_node` (a `SELECT` + `INSERT`) per node when given an iterator (`iter(x) is x`, e.g. a generator) and the schema cascades deletes, as the signed graph's does; a list or other re-iterable takes the bulk-insert path (27 s → 0.1 s for 36 k nodes).
  - vizitig's `node_data1` is ordered by colour, not by node, so inserting into a `WITHOUT ROWID` table keyed `(node, …)` without an `ORDER BY` on that key does random B-tree inserts (`colors_by_line`: 45 s → 11 s with it). Reading `vz.node_data1` in node order through its `(name, key)` index is slower still: `value` isn't in the index, so every row is a random read into the vizitig file.
  - In DuckDB, `INSERT`ing into a table with foreign keys straight from the SQLite scanner is ~3× slower than staging the rows in a DuckDB temp table first. A larger SQLite `cache_size` or `journal_mode = OFF` gave no measurable gain.
- Under `GRAPH_BACKEND=ram`, `get_graph()`'s `copy_to_networkx()` of the vizitig DBG carries every node's data (colours, annotations, `sequence`, `occurence`), so it dominates any `.py` query that uses it. On `chr21_k31_f1`, it took 474 s for 605 k nodes, against 33 s for the signed graph (1.2 M states, 1.9 M edges) and ~2 s for the rest of `simple_bubbles.py`.
- Recursive CTEs that carry a distance/length column never reach a fixpoint under `UNION` on a cyclic region, since each lap yields a new row. DuckDB's `USING KEY` fixes this only if the recursive step emits a key's row solely when it strictly improves on `recurring.<cte>`; DuckDB 1.5 also deprecates plain `UNION` there in favour of `UNION ALL`. SQLite has neither, so its queries bound an iteration counter instead (see `reachability_between_exons`).
- An `Exon(transcript:X)` annotation does not denote one exon. GFF exon lines have no `ID=`, so vizitig names them after their `Parent=` transcript. It then merges all features sharing a `(type, id)` into one metadata spanning `[min start, max stop]`, and tags nodes over that span. So the label covers the whole of transcript X, introns included: on `chr21_k31_f1` its node set equals the transcript label's for 5,581 of 5,586 transcripts. The `exon_id`s survive only as text in the merged metadata's `list_attr`, with no link to nodes. The merge hits any feature split over several GFF lines sharing one ID, as GFF3 prescribes for CDS: on GRCh38 chr21 32–34 Mbp with the RefSeq GFF, 9,189 of the 9,391 CDS-labelled unitigs overlap no CDS segment at all. A GTF input is always affected: vizitig names every GTF line after its `transcript_id` (never `exon_id`), so each transcript's exons merge into one label (same region: 10,060 of 11,325 exon-labelled unitigs are intronic, versus none with the GFF3's per-exon IDs). Separately, a feature whose slice `ref[start:stop]` has at most k bases (a GFF/GTF length of k+1 or less) is silently never tagged.

## Guardrail: query semantics

Never change the core algorithm/logic of a query implementation (e.g. swapping `nx.descendants` for `nx.has_path`, changing which graph/columns a query reads, altering how results are computed) without asking the user to confirm first, even if the change looks like a pure efficiency win with no behavioral difference. Cosmetic edits (formatting, variable renames) don't need this; comments are not cosmetic, see below. Flag the proposed change and what you believe it preserves/changes, then wait for explicit go-ahead before editing.

## Guardrail: comments

Comment edits are not cosmetic. Before adding, rewording, or deleting a comment on your own initiative (anywhere in the repo), show the user the proposed change and wait for explicit go-ahead. This does not apply to updating a comment that a requested code change has made wrong.
