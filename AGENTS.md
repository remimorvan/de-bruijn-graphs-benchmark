# AGENTS.md

Guidance for coding agents working in the `code` worktree. The root
`AGENTS.md` applies too, including its rule on commits.

## What this is

A benchmark of database engines on de Bruijn graphs (DBGs). A graph is built
once with `vizitig`, exported into several equivalent representations, and
the same queries are run on each engine to compare runtimes and check that
the results agree. Engines and schema: `docs/engines.md`.

## Layout

The repository is four worktrees of four unrelated branches:

| directory  | branch    | holds                                       |
|------------|-----------|---------------------------------------------|
| `.` (root) | `main`    | the top-level `README.md` and `AGENTS.md`   |
| `code/`    | `code`    | this                                        |
| `results/` | `results` | one directory per recorded run              |
| `paper/`   | `paper`   | the article (`main.tex`)                    |

Inside `code/`:

- `build_graphs/`: builds vizitig graphs into `~/.vizitig/data`. Graph names
  are `<data>_k<kmer>_f<filter>`. `build_g5k.oar` builds them on a
  Grid'5000 node's local disk, then moves them into `~/.vizitig/data`.
- `export_dbs/`: exports a vizitig graph into `dbs/`; `export_virtuoso.py`
  loads its RDF export into Virtuoso.
- `dbs/` (gitignored): the exports; `benchmark_test.py` runs on the
  `dbs/*.sqlite` graphs.
- `benchmark_test.py` (laptop, interactive or `--config`) and
  `benchmark_full.py` (a whole Grid'5000 node, launched by
  `benchmark_g5k.oar`: builds, exports and deletes each graph on the local
  disk); their shared code is in `utils/` (map in `.agents/benchmark.md`).
- `configs/`: config files (TOML) for both.
- `queries/<class>/`: one directory per query class; `_archive/` is not run.
- `plot_results/`: plots the query times of benchmark runs, with its own
  venv (`plot_results/venv`, gitignored, managed by `plot_times.sh`).
- `install/`: one script per dependency, installing it into `tools/`
  (gitignored) at a pinned version.
- `utils/`: shared Python helpers, imported as `utils.<module>`;
  `neo4j_server.py`, a Neo4j server on a data directory (used by
  the benchmark, `export_neo4j.sh` and `neo4j_shell.sh`); `neo4j_shell.sh`, a
  server and `cypher-shell` on a graph's Neo4j export; and `neo4j_query.py`,
  the benchmark's Neo4j client (run with `tools/neo4j-venv`'s Python);
  `virtuoso_server.py`, a Virtuoso server on a graph's `dbs/<graph>.virtuoso/`
  (`virtuoso_docker.py`: the same in Docker, for `benchmark_test.py --docker`);
  `qlever_server.py`, a QLever server on a graph's `dbs/<graph>.qlever/`;
  `vzgraph.py`, read-only networkx-like graphs on vizitig's SQLite files and
  on `dbs/<graph>_signed.sqlite` (the `nx_sqlite_signed*` engines), checked by
  `check_vzgraph.py`; `signed_export.py`, the signed data graph export
  (NetworkDisk, disabled); `compact.py`, SQLite compaction;
  `database_sizes.py`, tables of the graphs' sizes in runs (CSV or LaTeX;
  also written by `plot_results/plot_times.py`);
  `slowness.py`, each engine's Q1, median and Q3 of time / optimal time in
  runs (CSV or LaTeX);
  `diameter.py`, the estimated diameter of a graph's signed graph, for
  `databases.csv` (run with `tools/scipy-venv`'s Python).
- `docs/`: documentation for humans. `.agents/`: documentation for agents.
- `docs/notes/`: findings of past investigations. `howto/` (French): procedures.
- `venv`: symlink to the vizitig checkout's venv.

Planned work, not yet done: `TODO.md`.

## Commands

```bash
./build_graphs/build_cic.sh                     # graph cic_k31_f1
./export_dbs/export_all.sh cic_k31_f1           # into dbs/
./benchmark_test.py 1 --no-commit               # picked queries, 1 min timeout
./benchmark_full.py configs/x.toml --not-whole-node --no-commit   # full mode, off a cluster
./plot_results/plot_times.sh ../results/<run>   # into ../results/<time>-plot/
venv/bin/mypy .                                 # type check
```

`mypy` needs `venv/bin/pip install mypy types-networkx` once. `mypy.ini`
excludes `venv/`, `tools/` and `_archive/`. vizitig ships no types: each vizitig import
carries `# type: ignore[import-untyped]`.

There is no build system, linter or test suite.

## Before touching…

| you are changing | read first |
|---|---|
| `benchmark_*.py`, `benchmark_g5k.oar`, the `utils/` modules listed in `.agents/benchmark.md` | `.agents/benchmark.md` |
| `build_graphs/`, `export_dbs/`, `utils/shard_color.py`, `utils/compact.py`, the schema | `.agents/export.md` |
| `queries/`, `utils/graph_backend.py`, `utils/signed_graph.py`, `utils/vzgraph.py`, `utils/signed_export.py` | `.agents/queries.md`, `docs/queries.md` |
| `plot_results/` | `.agents/plots.md` |
| `install/` | `.agents/install.md` |

The user-facing docs in `docs/` must stay short: a human should be able to
read `README.md` and the files at the root of `docs/` (not `docs/notes/`) in
about five minutes. Details and rationale go in `.agents/`. Notes worth
keeping about the project (invariants, gotchas, approaches ruled out) go in
the relevant `.agents/` file.

## Larger changes: what the spec and review must check

For a change to how the benchmark runs, measures or records (see the global
spec → plan → implement → review rule), the spec states, and the review
checks:

- **What is timed:** which span each engine's time covers (process, client
  and server startup; eviction; cache clearing), and that comparable engines
  are timed alike.
- **Cold and warm:** each engine block still starts cold, and nothing untimed
  warms one engine and not another.
- **Agreement:** each repetition's output is still hashed and compared across
  engines; no change to an engine's output (header, order, format) makes equal
  results hash differently or different results hash alike.
- **Failures:** timeouts, OOMs and errors are still recorded as such in
  `time.csv`, and a timeout still stops the work, server-side included.
- **Even limits:** memory and time limits apply alike across engines, or the
  difference is stated.

## Guardrail: query semantics

Never change the core algorithm/logic of a query implementation (e.g. swapping `nx.descendants` for `nx.has_path`, changing which graph/columns a query reads, altering how results are computed) without asking the user to confirm first, even if the change looks like a pure efficiency win with no behavioral difference. Cosmetic edits (formatting, variable renames) don't need this; comments are not cosmetic, see below. Flag the proposed change and what you believe it preserves/changes, then wait for explicit go-ahead before editing.

## Guardrail: where query semantics live

What a query class computes is defined in `docs/queries.md` only, never in a
comment or docstring of a file under `queries/` (`.sql`, `.py`, `.cypher`,
`.sparql`, `.params`). Comments there may say what a part of the
implementation denotes, not restate the query's specification.
`queries/_archive/` is exempt.

## Guardrail: comments

Comment edits are not cosmetic. Before adding, rewording, or deleting a comment on your own initiative (anywhere in the repo), show the user the proposed change and wait for explicit go-ahead. This does not apply to updating a comment that a requested code change has made wrong.

## Guardrail: data and vizitig graphs

Never alter a file under `data/` or a vizitig graph (in `~/.vizitig/`: creating, rebuilding, annotating, or moving one other than into a temporary directory, including through `build_graphs/` or `vizitig create`/`annotate`) unless (1) the user asked for it directly, and (2) the user confirmed it a second time when asked. Both are required, every time.

Deleting data outside your scratchpad (a vizitig graph, a file under `data/`, anything else), or moving it into a temporary directory:

- If the user clearly asks for it, do it without a second confirmation. If anything in the request is unclear (ambiguous target, missing word, …), ask for confirmation first.
- If you think some data should be deleted or moved into a temporary directory, always ask the user first.

When in doubt, ask again.
