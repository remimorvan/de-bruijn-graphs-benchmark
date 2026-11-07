# de Bruijn graphs benchmark

Measures how database engines (SQLite, DuckDB, DuckPGQ, LadybugDB, Neo4j,
networkx on SQLite, Virtuoso) perform
when querying the same de Bruijn graph.

## Install

Clone the repository and set up its worktrees and `venv` as described in the
[root README](https://github.com/remimorvan/de-bruijn-graphs-benchmark).
You also need `sqlite3`, `duckdb-1.5` and `duckdb-2.0` (`install/duckdb.sh`),
`lbug` and `aria2c` on `PATH`,
and the venv activated (`source venv/bin/activate`).

The other dependencies install into `tools/` (gitignored) with the scripts of
`install/`, at pinned versions:

```bash
./install/duckpgq.sh    # DuckDB 2.0's DuckPGQ extension (after install/duckdb.sh)
./install/neo4j.sh      # Neo4j Community, its Java runtime, its Python driver
./install/gds.sh        # Neo4j's Graph Data Science plugin
./install/virtuoso.sh   # Virtuoso Open Source: its server and isql
./install/scipy.sh      # scipy, for the graphs' diameter in databases.csv
```

TigerGraph Community 4.2.4 is optional and requires native Linux x86-64
and a local Docker daemon accessible to your user:

```
bash install/tigergraph.sh
./export_dbs/export_all.sh cic_k31_f1 --tigergraph
./benchmark_test.py --config configs/tigergraph.toml cic_k31_f1 --no-commit
```

The two engine names are `tigergraph` (installed/compiled GSQL) and
`tigergraph_interpreted` (GSQL interpreted on every request). Full mode
exports TigerGraph automatically when either is selected. See
[the methodology and validation notes](docs/notes/tigergraph-integration.md)
for its server-startup/cache behaviour and measurement limits.

`export_all.sh` needs `install/duckpgq.sh`, `install/neo4j.sh` and
`install/virtuoso.sh` to have run, the benchmark's Neo4j queries `install/gds.sh`, and the benchmark itself
`install/scipy.sh`.

## Run

Build a graph (into `~/.vizitig/data`), then export it into `dbs/`:

```bash
./build_graphs/build_cic.sh              # graph cic_k31_f1: CIC gene, 31-mers
./export_dbs/export_all.sh cic_k31_f1
```

Export a graph with `export_all.sh` only, never one of its stages
(`export_sqlite.py`, `export_csv.sh`, …) on its own: every export of a graph
must come from the same run, so that all engines query the same data. The
full benchmark runs the same stages, in the same order.

Human chromosomes: the first build downloads 2.5 GB into `data/human/`.

```bash
./build_graphs/build_human_chr.sh 21     # graph human_chr21_k31_f1, ~25 min
./export_dbs/export_all.sh human_chr21_k31_f1
./build_graphs/build_human_chr.sh 1      # graph human_chr01_k31_f1
./export_dbs/export_all.sh human_chr01_k31_f1
```

SARS-CoV-2 genomes: the reference plus the first n - 1 genomes of
`data/covid/genomes.tsv.gz` (criteria in `data/covid/INFO.md`), about 30 kB
each to download into `data/covid/genomes/`.

```bash
./build_graphs/build_covid_pangenome.sh 1000   # graph covid_001000g_k31_f1
./export_dbs/export_all.sh covid_001000g_k31_f1
```

Bread wheat: one chromosome (1A to 7D) of the cultivars listed in
`build_graphs/build_wheat_chr.sh`, Chinese Spring first (details in
`data/wheat/INFO.md`), about 4.3 GB to download per cultivar into
`data/wheat/`.

```bash
./build_graphs/build_wheat_chr.sh 1A     # graph wheat_chr1A_k31_f1
./export_dbs/export_all.sh wheat_chr1A_k31_f1
```

Barley: chromosome 1H of the 76 genomes of the barley pangenome (Morex V3
and the 75 BPGv2 lines), listed in `build_graphs/build_barley_chr.sh`
(details in `data/barley/INFO.md`), about 170 MB to download per line into
the build's temporary directory. Built on a Grid'5000 granite node, with a
large local disk (`configs/build_barley.toml`; the `.db` is expected around
200–220 GB).

```bash
./build_graphs/build_barley_chr.sh 1H    # graph barley_chr1H_k31_f1
```

These scripts record the time of each step, or the error that stopped them,
in `~/.vizitig/data/.<graph>.log`.

`./export_dbs/remove_dbs.sh <graph>` undoes `export_all.sh`: it removes the
graph's exports, and keeps the vizitig graph.

To query a graph's Neo4j export by hand (read-only; Neo4j Browser at
<http://localhost:7474> meanwhile; extra arguments go to `cypher-shell`):

```bash
./utils/neo4j_shell.sh cic_k31_f1
./utils/neo4j_shell.sh cic_k31_f1 -f queries/tips/tips.cypher
```

Run the queries against the graphs in `dbs/`, picked interactively, with a
1-minute timeout:

```bash
./benchmark_test.py 1
```

Results go to `../results/<YYYY-MM-DD-HH-MM-SS-UTC>/` and are committed and
pushed to the `results` branch. Add `--no-commit` for a throwaway run.

The final measurements run on Grid'5000, one job (a whole node) per graph,
which copies the graph to the node's local disk, exports it, runs every
engine on it, then deletes it (details: `docs/benchmark.md`):

```bash
oarsub -S "./benchmark_g5k.oar configs/benchmark_full.toml human_chr21_k31_f1"
```

To build graphs on a Grid'5000 node and keep them in `~/.vizitig/data`
(for `source = "export"`):

```bash
oarsub -S "./build_graphs/build_g5k.oar configs/build_full.toml"
```

Plot the query times of one or more runs, one PDF and one PNG (300 dpi)
per query class, or per group of its `.params` rows, into a new
`../results/<UTC time>-plot/` directory (gitignored; `-o DIR` to change it),
with a `plot.log` holding the command and its output; the directory is then
opened:

```bash
./plot_results/plot_times.sh ../results/<run>...
```

Each graph gets one column, its parameter instances merged; `--all` gives
each instance its own column, with Q1–Q3 bars. Each graph's total CSV size
is shown next to its name. `--dachshund` draws
`plot_results/dachshund.png` behind the plots. `--legend right` puts the
engine legend on the right, one engine per line, under its category. Which engines are plotted,
and their names, colours and markers, come from `plot_results/engines.toml`
(`--engines FILE` to use another file).

To try it on invented runs, written by `plot_results/fake_runs.py`:

```bash
./plot_results/plot_times.sh plot_results/fake_results/run-covid plot_results/fake_results/run-chromosomes -o /tmp/fake-plots
```

## Where to go next

- [docs/benchmark.md](docs/benchmark.md): the two modes, flags, config file and output files.
- [docs/engines.md](docs/engines.md): the engines and the database schemas.
- [docs/queries.md](docs/queries.md): what each query computes, and which
  query files run on which engine.
