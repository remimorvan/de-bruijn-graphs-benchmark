# AGENTS.md

Guidance for coding agents working anywhere in this repository.

## Layout

The repository is four worktrees of four unrelated branches. Each has its
own guidance; read it before working there.

| directory  | branch    | holds                                   | guidance         |
|------------|-----------|-----------------------------------------|------------------|
| `.` (root) | `main`    | `README.md` and this file               | this file        |
| `code/`    | `code`    | the benchmark, queries, export pipeline | `code/AGENTS.md` |
| `results/` | `results` | one directory per recorded run          | none             |
| `paper/`   | `paper`   | the article                             | `paper/AGENTS.md`|

## Guardrail: commits

Never commit unless explicitly asked: the user reviews changes first. This
covers `code/benchmark_test.py` and `code/benchmark_full.py` runs too:
always pass `--no-commit` (or `--results-dir`), since a run otherwise
commits and pushes its results.
