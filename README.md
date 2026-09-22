# de Bruijn graphs benchmark

Measures how different database technologies (SQLite, DuckDB, a Kùzu
property graph, RDF/SPARQL, and vizitig/networkx directly) perform when
querying the same de Bruijn graph.

This is the `code` branch, checked out at `code/`. The project layout and
how to set it up are in the [root README](https://github.com/remimorvan/de-bruijn-graphs-benchmark).

## Requirements

A python virtual environment with `vizitig` installed, plus `sqlite3`,
`duckdb`, and `lbug` (Kùzu / "ladybugdb") on `PATH`.

## Quick start

Build a graph, then export it into every backend:

```bash
./build_graphs/build_cic.sh
./export_dbs/export_all.sh cic_k31_f1
```

The first command creates a de Bruijn graph called `cic_k31_f1` (CIC gene,
31-mers, no filter) under `~/.vizitig/data`. The second exports it into
`dbs/` as SQLite, DuckDB/Parquet, CSV, and a Kùzu property graph.

Run the query benchmark against everything in `dbs/`:

```bash
./benchmark.py 5000
```

This runs every query under `queries/` against every graph in `dbs/`, on
all four engines, with a 5-second timeout. `dbs/` and `queries/` sit next
to `benchmark.py` and `results/` is the worktree beside it, so it can be run
from anywhere. Each run gets its own directory
`../results/<YYYY-MM-DD-HH-MM-SS-UTC>`, named for
when it was launched, holding the
timings (`time.csv`), each query's row count and output hash (`result.csv`),
every query as it was actually run, parameters substituted (`query/`), and
what it all ran on -- engine and library versions, the machine, the databases
(`environment.log`, with the venv's packages in `pip.log`). The outputs
themselves are not kept. A console report prints as each group of
comparable queries finishes, flagging any engines that disagree.

`time.csv` also records each query's peak RAM and disk usage.
Add `--max-ram-mb N` / `--max-disk-mb N` to kill a query that exceeds
either (reported as `OOM`/`DISKFULL`, not a crash) -- useful for a
deliberately-expensive query class like `bounded_reachability`.

## Where to go next

- **DEVELOPMENT.md** -- full reference for `benchmark.py` (flags, output
  format, `.params` file syntax) and the database schemas.
- **CLAUDE.md** -- repository layout, the export pipeline's internals, and
  conventions for adding new queries or backends.
- **queries/queries.md** -- what each query class computes.
- **howto/** -- notes (in French) on the RDF export and standing up a
  Qlever SPARQL endpoint.
