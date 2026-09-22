# de Bruijn graphs benchmark

Measures how different database technologies — SQLite, DuckDB, a Kùzu
property graph, RDF/SPARQL, and vizitig/networkx directly — perform when
querying the same de Bruijn graph.

**The code is on the [`code`](https://github.com/remimorvan/de-bruijn-graphs-benchmark/tree/code)
branch.** This branch holds only this file: the project is checked out as
four worktrees, one per branch, so the different kinds of thing it produces
never sit inside one another.

| directory  | branch              | holds                                       |
|------------|---------------------|---------------------------------------------|
| `.` (root) | `main`              | this README                                 |
| `code/`    | `code`              | the benchmark, queries and export pipeline  |
| `results/` | `benchmark-results` | one directory per recorded run, at its root |
| `paper/`   | `paper`             | the write-up (`main.tex`)                   |

The four branches share no history with one another, so pushing results or
the paper never pushes code. Keeping `results/` outside `code/` also means
nothing done on the code branch — a checkout, a rebase, a branch switch —
can reach a recorded run.

## Setting up

```bash
git clone git@github.com:remimorvan/de-bruijn-graphs-benchmark.git
cd de-bruijn-graphs-benchmark
git worktree add code    code
git worktree add results benchmark-results
git worktree add paper   paper
```

The clone gives you this branch; each `git worktree add` checks another one
out beside it, tracking its remote automatically, so `git pull` works in all
four directories.

Then point `code/venv` at a python environment with `vizitig` installed:

```bash
ln -s /path/to/vizitig/venv code/venv
```

`code/dbs/` holds the exported databases. It is not in git — build it with
`code/export_dbs/export_all.sh`. See
[code/README.md](https://github.com/remimorvan/de-bruijn-graphs-benchmark/blob/code/README.md)
for how to build a graph and run the benchmark.
