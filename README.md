# de Bruijn graphs benchmark

Measures how database engines (SQLite, DuckDB, Kùzu, LadybugDB,
networkx/networkdisk) perform
when querying the same de Bruijn graph.

## Install

Clone the repository and set up its worktrees and `venv` as described in the
[root README](https://github.com/remimorvan/de-bruijn-graphs-benchmark).
You also need `sqlite3` and `duckdb` on `PATH`.

## Run

Build a graph (into `~/.vizitig/data`), then export it into `dbs/`:

```bash
./build_graphs/build_cic.sh              # graph cic_k31_f1: CIC gene, 31-mers
./export_dbs/export_all.sh cic_k31_f1
```

`make graphs dbs` does this for the CIC and chromosome 21 graphs.

Run every query against every graph in `dbs/`, with a 5-second timeout:

```bash
./benchmark.py 5000
```

Results go to `../results/<YYYY-MM-DD-HH-MM-SS-UTC>/` and are committed to
the `results` branch. Add `--no-commit` for a throwaway run.

## Where to go next

- [docs/benchmark.md](docs/benchmark.md): flags and output files.
- [docs/engines.md](docs/engines.md): the engines and the database schemas.
- [docs/queries.md](docs/queries.md): what each query computes, and which
  query files run on which engine.
