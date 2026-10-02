# Running the benchmark

```
./benchmark.py timeout_min [--repeat N] [--no-evict] [--faster] [--select] [--no-commit]
               [--max-ram-mb N] [--max-disk-mb N] [--results-dir DIR]
```

It runs every query class in `queries/` (except `_`-prefixed directories)
against every graph in `dbs/`, on all seven [engines](engines.md). Graph by
graph, each engine runs all its queries before the next engine starts, and
each query class starts cold: the engine's data files are first dropped from
the operating system's cache (on macOS with `sudo purge`, which asks for your
password once per run), and Neo4j's server is restarted.

| flag | effect |
|---|---|
| `timeout_min` | a query running longer than this many minutes (a float) is killed and reported `TIMEOUT` |
| `--repeat N` | run each query N times in a row (default 1); a failed run ends its query's repetitions |
| `--no-evict` | don't empty the cache before each query class, so queries may start warm |
| `--select` | interactively pick the graphs, query classes and engines to run |
| `--faster` | after a timeout, skip larger values of the query's last parameter (`SKIPPED`), for classes that opt in |
| `--max-ram-mb N`, `--max-disk-mb N` | kill a query exceeding that RAM or disk usage (`OOM`, `DISKFULL`; also recorded when the engine itself runs out); not applied to `neo4j` |
| `--no-commit` | don't commit the run to the `results` branch |
| `--results-dir DIR` | write the run to `DIR` instead; implies `--no-commit` |

## Output

Each run writes a directory `../results/<YYYY-MM-DD-HH-MM-SS-UTC>/`, then
commits and pushes it on the `results` branch. A run that was stopped or
crashed gets a `_interrupted` or `_crash` suffix.

| file | holds |
|---|---|
| `time.csv` | per run of a query (`repetition` from 1, blank for `SKIPPED`): time (ms), or `ERROR`/`TIMEOUT`/`OOM`/`DISKFULL`/`SKIPPED`; peak RAM and disk (blank for `neo4j`) |
| `result.csv` | per run of a query: row count and a hash of the sorted output (same rows as `time.csv`) |
| `query/` | every query as it was run, parameters substituted |
| `errors.log` | the error message of each `ERROR`, and of each `OOM`/`DISKFULL` the engine reported itself |
| `mismatches.log` | the queries (class and parameters) on which engines, or the runs of one engine, disagreed |
| `environment.log` | versions, machine, storage, databases, and the run's command line |
| `databases.csv` | per graph: its numbers of nodes, genomes (colours), colourings and annotations, total sequence length, and CSV export size |
| `pip.log` | `pip freeze` of the venv |

Outputs themselves are not stored: two engines agree when the hashes of
their sorted outputs agree. The console shows one progress bar per engine and
graph; once all engines are done with a graph, it prints, for each query class, the
engines from fastest to slowest and whether they agree. With `--repeat N`, it shows
the median time, and Q1 and Q3 from N = 5 on.
