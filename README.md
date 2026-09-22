# de Bruijn graphs benchmark

Measures how different database engines and schema perform when querying de Bruijn graph.

**This branch holds only this file: the project is checked out as
four worktrees, one per branch, so the different kinds of thing it produces
never sit inside one another.**

| directory  | branch              | holds                                       |
|------------|---------------------|---------------------------------------------|
| `.` (root) | [`main`](https://github.com/remimorvan/de-bruijn-graphs-benchmark/tree/main)              | this README                                 |
| `code/`    | [`code`](https://github.com/remimorvan/de-bruijn-graphs-benchmark/tree/code)              | the benchmark, queries and export pipeline  |
| `results/` | [`results`](https://github.com/remimorvan/de-bruijn-graphs-benchmark/tree/results) | one directory per recorded run, at its root |
| `paper/`   | [`paper`](https://github.com/remimorvan/de-bruijn-graphs-benchmark/tree/paper)             | the research article presenting our results |

The four branches share no history with one another.

## Setting up

```bash
git clone git@github.com:remimorvan/de-bruijn-graphs-benchmark.git
cd de-bruijn-graphs-benchmark
git worktree add code    code
git worktree add results results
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
