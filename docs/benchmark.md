# Running the benchmark

Two commands run the same queries the same way:

- `benchmark_test.py`, for testing on a laptop, on graphs already exported
  into `dbs/`;
- `benchmark_full.py`, for the final measurements on a whole Grid'5000 node,
  launched by `benchmark_g5k.oar`: it builds what it queries, graph by graph,
  on the node's local disk.

## Test mode

```
./benchmark_test.py timeout_min [--repeat N] [--no-evict] [--faster] [--no-commit]
                    [--results-dir DIR]
./benchmark_test.py --config FILE [--no-commit] [--results-dir DIR]
```

It asks to pick the graphs, query classes and engines to run (or reads them from
a [config file](#config-file)), then runs every selected query class in
`queries/` (except `_`-prefixed directories) against every selected graph in
`dbs/`, on the selected [engines](engines.md). Graph by graph, each engine runs
all its queries before the next engine starts, and each query class starts
cold: the engine's data files are first dropped from the operating system's
cache (on macOS with `sudo purge`, which asks for your password once per run),
and Neo4j's server is restarted.

| flag | effect |
|---|---|
| `timeout_min` | a query running longer than this many minutes (a float) is killed and reported `TIMEOUT` |
| `--repeat N` | run each query N times in a row (default 1); a failed run ends its query's repetitions |
| `--no-evict` | don't empty the cache before each query class, so queries may start warm |
| `--faster` | after a timeout, skip larger values of the query's last parameter (`SKIPPED`), for classes that opt in |
| `--config FILE` | read the graphs, classes, engines and the four settings above from `FILE` |
| `--no-commit` | don't commit the run to the `results` branch |
| `--results-dir DIR` | write the run to `DIR` instead; implies `--no-commit` |

## Full mode

On a Grid'5000 frontend, once: `./install/all.sh`, and for `source = "export"`
the vizitig graphs in `~/.vizitig/data/` (copied there, or built by
[`build_g5k.oar`](#building-graphs-on-grid5000)). Then:

```
oarsub -S "./benchmark_g5k.oar configs/<config>.toml"
```

`benchmark_g5k.oar` reserves one whole node (12 h by default: override with
`oarsub -l host=1,walltime=…`) and runs
`benchmark_full.py CONFIG [--no-commit] [--results-dir DIR] [--not-whole-node]`.
For each graph of the config, on the local disk (`local_root`), it:

1. copies the vizitig graph from `~/.vizitig/data/` (`source = "export"`), or
   builds it with `build_graphs/` (`source = "build"`, inputs read from
   `data/`, downloaded beforehand);
2. exports what the selected engines read (always the SQLite and CSV exports,
   which `databases.csv` reads);
3. runs every engine, as in test mode;
4. deletes it all.

Each of these steps is timed in `build.csv`. A failed export skips only the
exports built from it; the engines that lose their database get `ERROR`
rows. A failed copy or build skips the graph.

It refuses to start outside an OAR job holding one whole node (unless
`--not-whole-node`), or on a local root that is not on a local disk (tmpfs and
network filesystems are refused). OAR stops
it 10 minutes before the walltime, as Ctrl-C would: the results so far are
kept and committed.

## Building graphs on Grid'5000

```
oarsub -S "./build_graphs/build_g5k.oar configs/<config>.toml"
```

builds the graphs of the config, one by one, on a node's local disk, and
moves each one's vizitig graph (its `.db`, not its index) and build log into
`~/.vizitig/data/`, for later `source = "export"` runs. A graph already there
is skipped; a failed build does not stop the next ones. Config, e.g.
`configs/build_full.toml`:

```toml
graphs = [["build_human_chr.sh", ["1", "21"]], ["build_cic.sh"]]
vizitig_dir = "~/.vizitig"           # optional: where the graphs go
local_root = "/tmp/dbg-build-{job}"  # optional; {job}: the OAR job id
```

To test it first on small graphs, in a 30-minute job (options given to
`oarsub` override the script's `#OAR` lines):

```
oarsub -l host=1,walltime=0:30:00 --checkpoint 180 -S "./build_graphs/build_g5k.oar configs/build_test.toml"
```

The job records the node's metrics (CPU, memory, disk, network, with
Kwollect); fetch them, from a frontend, with:

```
curl 'https://api.grid5000.fr/stable/sites/<site>/metrics?job_id=<job id>'
```

## Config file

TOML, e.g. `configs/example_full.toml`:

```toml
graphs = ["covid_001000g_k31_f1"]
classes = ["tips"]            # optional: all classes
engines = ["sqlite3", "neo4j"]  # optional: all engines
timeout_min = 10
repeat = 5                    # optional: 1
faster = false                # optional: false
evict = true                  # optional: true

[full]                        # benchmark_full.py only
source = "export"             # or "build"
vizitig_dir = "~/.vizitig"    # optional: where "export" copies graphs from
local_root = "/tmp/dbg-bench-{job}"  # optional; {job}: the OAR job id
```

`graphs` lists graph names, or builds: `[script, [arg, ...]]` is one graph
per argument, built by `build_graphs/<script> <arg>`, and `[script]` one
graph built without argument, e.g.
`[["build_human_chr.sh", ["1", "21"]], ["build_cic.sh"]]`. With
`source = "build"` it lists builds only, with `source = "export"` names only.

The file is copied into the run directory as `config.toml`.

## Output

Each run writes a directory `../results/<YYYY-MM-DD-HH-MM-SS-UTC>/` (full mode in
an OAR job: `…-UTC-oar<job id>/`), then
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
| `config.toml` | the config file, if any |
| `build.csv` | full mode: per graph and step (copy or build, each export, `sync`, `delete`): time (ms), status (`ok`, `ERROR`, `OOM`, `DISKFULL`, `KILLED`, `SKIPPED`, `INTERRUPTED`), size produced |
| `build_logs/` | full mode: the output of each step, and the vizitig build's own log |

`time.csv`, `result.csv`, `databases.csv` and `build.csv` are rewritten after
each graph. Outputs themselves are not stored: two engines agree when the
hashes of their sorted outputs agree. The console shows one progress bar per
engine and graph; once all engines are done with a graph, it prints, for
each query class, the engines from fastest to slowest and whether they agree.
With `--repeat N`, it shows the median time, and Q1 and Q3 from N = 5 on.
