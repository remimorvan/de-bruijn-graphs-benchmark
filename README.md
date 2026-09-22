# de Bruijn graphs benchmark

Measures how different database technologies (SQLite, DuckDB, a Kùzu
property graph, RDF/SPARQL, and vizitig/networkx directly) perform when
querying the same de Bruijn graph.

## Repository layout

The project is checked out as three worktrees of one repository, one per
branch, side by side under a project root that is itself a bare repository:

```
de-bruijn-graphs-benchmark/
├── .bare/     the repository; the root's .git file points at it
├── code/      branch main               <- you are here
├── results/   branch benchmark-results  one directory per recorded run
└── paper/     branch paper              the write-up
```

`benchmark-results` and `paper` are orphan branches sharing no history with
`main`, so pushing either never pushes code, and nothing done on the code
branch -- a checkout, a rebase, a branch switch -- can reach a recorded run.

### Setting this up from a fresh clone

```bash
mkdir de-bruijn-graphs-benchmark && cd de-bruijn-graphs-benchmark
git clone --bare git@github.com:remimorvan/de-bruijn-graphs-benchmark.git .bare
echo 'gitdir: ./.bare' > .git
git config remote.origin.fetch '+refs/heads/*:refs/remotes/origin/*'
git fetch origin
for b in main benchmark-results paper; do
    git branch --set-upstream-to="origin/$b" "$b"
done
git worktree add code    main
git worktree add results benchmark-results
git worktree add paper   paper
```

A bare clone copies `refs/heads/*` but sets no fetch refspec and no
upstreams, which is what the `git config` and `git branch` lines above
restore -- without them `git pull` inside a worktree has nothing to pull
from.

Then point `code/venv` at a python environment with `vizitig` installed:

```bash
ln -s /path/to/vizitig/venv code/venv
```

`code/dbs/` is created by the export pipeline and is not in git.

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
