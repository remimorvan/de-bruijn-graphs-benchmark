# de Bruijn graphs benchmark

Measures how different database engines and schema perform when querying de Bruijn graph.

**This branch holds only this file and `AGENTS.md`: the project is checked out as
five worktrees, one per branch, so the different kinds of thing it produces
never sit inside one another.**

| directory  | branch              | holds                                       |
|------------|---------------------|---------------------------------------------|
| `.` (root) | [`main`](https://github.com/remimorvan/de-bruijn-graphs-benchmark/tree/main)              | this README and `AGENTS.md`                 |
| `code/`    | [`code`](https://github.com/remimorvan/de-bruijn-graphs-benchmark/tree/code)              | the benchmark, queries and export pipeline  |
| `results/` | [`results`](https://github.com/remimorvan/de-bruijn-graphs-benchmark/tree/results) | one directory per recorded run, at its root |
| `paper/`   | [`paper`](https://github.com/remimorvan/de-bruijn-graphs-benchmark/tree/paper)             | the research article presenting our results |
| `abstract-seqbim/` | [`abstract-seqbim`](https://github.com/remimorvan/de-bruijn-graphs-benchmark/tree/abstract-seqbim) | the SeqBIM abstract |

The five branches share no history with one another.

## Setting up

```bash
git clone git@github.com:remimorvan/de-bruijn-graphs-benchmark.git
cd de-bruijn-graphs-benchmark
git worktree add code    code
git worktree add results results
git worktree add paper   paper
git worktree add abstract-seqbim abstract-seqbim
```

The clone gives you this branch; each `git worktree add` checks another one
out beside it, tracking its remote automatically, so `git pull` works in all
five directories.

Then point `code/venv` at a python environment with `vizitig` installed:

```bash
ln -s /path/to/vizitig/venv code/venv
```

## Where to go next

- [code/README.md](https://github.com/remimorvan/de-bruijn-graphs-benchmark/blob/code/README.md):
  build a graph, export it, run the benchmark.

## Extra notes

- [code/docs/notes/MANY_COLOURS.md](https://github.com/remimorvan/de-bruijn-graphs-benchmark/blob/code/docs/notes/MANY_COLOURS.md):
  cost of colouring thousands of samples in vizitig, and workarounds.
- [code/howto/ExportRdfEtRequetes.md](https://github.com/remimorvan/de-bruijn-graphs-benchmark/blob/code/howto/ExportRdfEtRequetes.md):
  RDF export formats and SPARQL query conventions (French).
- [code/howto/Qlever.md](https://github.com/remimorvan/de-bruijn-graphs-benchmark/blob/code/howto/Qlever.md):
  setting up a Qlever SPARQL endpoint from an N-Triples file (French).
