# Running the benchmark

## Final measurements, on Grid'5000

From the `code` worktree, on a Grid'5000 frontend:

1. Once: `./install/all.sh`, which installs the engines into `tools/`.
2. Check that the graphs are in `~/.vizitig/data/` (`ls ~/.vizitig/data/*.db.gz`);
   build the missing ones with [`build_g5k.oar`](#building-graphs-on-grid5000).
3. Submit one job per graph:

   ```
   oarsub -S "./benchmark_g5k.oar configs/benchmark_full.toml human_chr21_k31_f1"
   ```

   or one job for each graph in `~/.vizitig/data/`, largest first:

   ```bash
   for f in $(ls -S ~/.vizitig/data/*.db.gz); do
   	oarsub -S "./benchmark_g5k.oar configs/benchmark_full.toml $(basename "$f" .db.gz)"
   done
   ```

Each job reserves one whole granite node for at most 16 h (see below for
more), runs every query class on every
engine for that graph, with the settings of `configs/benchmark_full.toml`
(see [Config file](#config-file)), and commits and pushes the results on the
`results` branch. Graphs listed after the config run one after the other in
the same job. Add `--no-commit` after the graphs for a throwaway run.

For another walltime, submit without `-S`, so that OAR ignores the script's
`#OAR` lines, and give them by hand (with `-S`, OAR may keep the script's
walltime):

```
oarsub -n dbg-benchmark -p granite -l host=1,walltime=24:00:00 --checkpoint 600 -t "monitor=prom_.*default_metrics" "./benchmark_g5k.oar configs/benchmark_full.toml human_chr21_k31_f1"
```

Follow the jobs with `oarstat -u`; a job's console output is in
`OAR.dbg-benchmark.<job id>.stdout`, in the `code` worktree.

## Tests, on a laptop

On graphs exported into `dbs/` (`./export_dbs/export_all.sh <graph>`):

```
./benchmark_test.py 1 --no-commit
./benchmark_test.py --config configs/example_full.toml covid_001000g_k31_f1 --no-commit
```

The first asks which graphs, query classes and engines to run, with a
1-minute timeout; the second reads them from a [config file](#config-file)
and the command line.

## What a run does

Every selected query class in `queries/` (except `_`-prefixed directories)
runs against every selected graph, on the selected [engines](engines.md).
Graph by graph, each engine runs all its queries before the next engine
starts, and each query (a query file with one parameter row) starts cold:
the engine's data files are first dropped from the operating system's cache (on macOS with `sudo purge`, which
asks for your password once per run), and Neo4j's, Virtuoso's and QLever's servers are restarted
(OS eviction does not clear a server's internal caches). Soufflé compiles
each query anew on every run, within the query's timeout; `souffle_interpreted`
does not compile.

### `benchmark_test.py`

```
./benchmark_test.py timeout_min [--repeat N] [--no-evict] [--no-commit]
                    [--results-dir DIR] [--docker]
./benchmark_test.py --config FILE GRAPH [GRAPH ...] [--no-commit] [--results-dir DIR] [--docker]
```

| flag | effect |
|---|---|
| `timeout_min` | a query running longer than this many minutes (a float) is killed and reported `TIMEOUT` |
| `--repeat N` | run each query N times in a row (default 1); a failed run ends its query's repetitions |
| `--no-evict` | don't empty the cache before each query, so queries may start warm |
| `--config FILE` | read the classes, engines and the three settings above from `FILE`; the graphs follow it |
| `--no-commit` | don't commit the run to the `results` branch |
| `--results-dir DIR` | write the run to `DIR` instead; implies `--no-commit` |
| `--docker` | run `virtuoso` in its Docker container (`export_dbs/create_virtuoso_containers.py`, Docker running) instead of from `tools/` |

### `benchmark_full.py`

`benchmark_g5k.oar CONFIG GRAPH ...` runs
`benchmark_full.py CONFIG GRAPH [GRAPH ...] [--no-commit] [--results-dir DIR] [--not-whole-node]`.
For each graph, on the node's local disk (`local_root`), it:

1. copies the vizitig graph from `~/.vizitig/data/` (`source = "export"`):
   its `<graph>.db.gz`, decompressed straight onto the local disk, or else
   its `<graph>.db` (a graph with both is refused); or builds it with
   `build_graphs/` (`source = "build"`, inputs read from `data/`, downloaded
   beforehand);
2. exports the SQLite and CSV exports, which `databases.csv` reads, then
   deletes the vizitig graph;
3. engine by engine, as in test mode: makes the exports the engine reads
   that are not there yet, runs it, then deletes the exports no later engine
   reads;
4. deletes what is left.

Each of these steps is timed in `export.csv`. An export running longer than
`export_timeout_min` is stopped and recorded `TIMEOUT`. A failed export skips only the
exports built from it; the queries of the engines that lose their
database are not run, and get that export's status (`OOM`, `MEMLIMIT`, `DISKFULL`,
`TIMEOUT`, or `ERROR` for any other failure). A failed copy or build skips the graph.

It refuses to start outside an OAR job holding one whole node (unless
`--not-whole-node`), or on a local root that is not on a local disk (tmpfs and
network filesystems are refused). OAR stops it 10 minutes before the
walltime, as Ctrl-C would: the results so far are kept and committed.

## Building graphs on Grid'5000

```
oarsub -S "./build_graphs/build_g5k.oar configs/build_full.toml"
```

builds the graphs of the config, one by one, on a node's local disk, and
moves each one's vizitig graph (its `.db`, compressed into a `.db.gz`, not
its index) and build log into `~/.vizitig/data/`, for later
`source = "export"` runs. A graph already there (`.db` or `.db.gz`) is
skipped; a failed build does not stop the next ones. Config, e.g.
`configs/build_full.toml`:

```toml
graphs = [["build_human_chr.sh", ["1", "21"]], ["build_cic.sh"]]
vizitig_dir = "~/.vizitig"           # optional: where the graphs go
local_root = "/tmp/dbg-build-{job}"  # optional; {job}: the OAR job id
```

To test it first on small graphs, in a 30-minute job (without `-S`, as
above):

```
oarsub -n dbg-build -p grappe -l host=1,walltime=0:30:00 --checkpoint 180 -t "monitor=prom_.*default_metrics" "./build_graphs/build_g5k.oar configs/build_test.toml"
```

Build and benchmark jobs record the node's metrics (CPU, memory, disk,
network, with Kwollect); fetch them, from a frontend, with:

```
curl 'https://api.grid5000.fr/stable/sites/<site>/metrics?job_id=<job id>'
```

## Config file

TOML, e.g. `configs/example_full.toml`:

```toml
classes = ["tips"]            # optional: all classes
engines = ["sqlite3", "neo4j"]  # optional: all engines
timeout_min = 10
repeat = 5                    # optional: 1
evict = true                  # optional: true

[class_timeout_min]           # optional: timeouts other than timeout_min
simple_bubbles = 120
reachability_between_annotations = { short = 10, long = 120 }

[full]                        # benchmark_full.py only
source = "export"             # or "build"
vizitig_dir = "~/.vizitig"    # optional: where "export" copies graphs from
local_root = "/tmp/dbg-bench-{job}"  # optional; {job}: the OAR job id
export_timeout_min = 240      # optional: no cap on an export
memory_gib = 64               # optional, with threads: the resource cap
threads = 32
```

A class's timeout in `class_timeout_min`, or one per group of its
`.params` rows ([queries](queries.md)), replaces `timeout_min` for its
queries; a group left out keeps `timeout_min`.

The graphs, by vizitig name, are given on the command line after the config.
Only a `source = "build"` config lists its graphs itself, as builds, and
takes none on the command line: `graphs = [[script, [arg, ...]], ...]`, one
graph per argument, built by `build_graphs/<script> <arg>`, and `[script]` one
graph built without argument, e.g.
`graphs = [["build_human_chr.sh", ["1", "21"]], ["build_cic.sh"]]`.

With `memory_gib` and `threads`, the whole run (copies, exports, queries,
servers) runs in a cgroup holding it to that much memory, page cache
included, and that many CPUs, whole cores, taken from NUMA node 0 on (one
node if it has enough); DuckDB,
LadybugDB, Neo4j and Virtuoso are sized as on a machine with that much
(details in `.agents/benchmark.md`), except that LadybugDB's queries run on
at most 8 threads, as without a cap (`docs/engines.md`). This needs
`sudo-g5k`, so the node is redeployed after the job.
Builds are never capped, so `source = "build"` takes neither.

The file is copied into the run directory as `config.toml`, with a first line
`# graphs: …` naming the command line's graphs.

## Output

Each run writes a directory `../results/<YYYY-MM-DD-HH-MM-SS-UTC>/` (full mode in
an OAR job: `…-UTC-oar<job id>/`), then
commits and pushes it on the `results` branch. A run that was stopped or
crashed gets a `_interrupted` or `_crash` suffix.

| file | holds |
|---|---|
| `time.csv` | per run of a query (`repetition` from 1, blank for a query not run because its database's export failed): its `.params` group (blank for none), in `swap of` the instance a `<symmetric>` line swapped to make it (blank for a row's own instance), its timeout (ms), and its time (ms), or `ERROR`/`TIMEOUT`/`OOM` (a process killed by the kernel's OOM killer)/`MEMLIMIT` (an engine out of the memory it may use)/`DISKFULL`; for Soufflé (`souffle`), the time is the sum of the last two columns, its compile time and its execution time (ms), blank for the other engines (`souffle_interpreted` included) |
| `result.csv` | per run of a query: row count and a hash of the sorted output (same rows as `time.csv`) |
| `query/` | every query as it was run, parameters substituted |
| `errors.log` | the error message of each `ERROR` (a traceback for an error of the benchmark itself), and of each `OOM`/`MEMLIMIT`/`DISKFULL` |
| `mismatches.log` | the queries (class and parameters) on which engines, or the runs of one engine, disagreed, and the engines whose row counts differ between the two orientations of a `<symmetric>` instance |
| `environment.log` | versions, machine, storage, databases, and the run's command line |
| `databases.csv` | per graph: its numbers of nodes, edges, genomes (colours), colourings and annotations, total sequence length, CSV export size, and an estimate of its signed graph's diameter (in edges) |
| `pip.log` | `pip freeze` of the venv |
| `config.toml` | the config file, if any |
| `export.csv` | full mode: per graph and step, in the order they ran (copy, copy and decompress, or build; each export; `sync` before each engine; `delete <export>` once no later engine reads it; `delete` for what is left): time (ms), status (`ok`, `ERROR`, `OOM`, a step killed by the kernel's OOM killer, `MEMLIMIT`, `DISKFULL`, `TIMEOUT`, `SKIPPED`, `INTERRUPTED`), size produced, peak RSS of its largest process (MB), and the processes of the job the kernel's OOM killer killed meanwhile (blank where unknown) |
| `export_logs/` | full mode: the output of each step, and the vizitig build's own log |

`time.csv`, `result.csv`, `databases.csv` and `export.csv` are rewritten after
each graph. Outputs themselves are not stored: two engines agree when the
hashes of their sorted outputs agree. The console shows one progress bar per
engine and graph; once all engines are done with a graph, it prints, for
each query class, the engines from fastest to slowest and whether they agree.
With `--repeat N`, it shows the median time, and Q1 and Q3 from N = 5 on.

`venv/bin/python utils/database_sizes.py {csv,latex} ../results/<run>...`
prints the graphs' sizes (counts, and each database's size from
`export.csv`), each value from the last run holding it on the command line:
in LaTeX, one table, one column per graph, covid graphs then chromosomes (as
in the paper); in CSV, one table, one row per graph, with raw values (sizes
in bytes, or the export's status). `plot_times.sh` writes both into its
output directory, as `database_sizes.tex` and `database_sizes.csv`.

`venv/bin/python utils/slowness.py {csv,latex} {merge,split} ../results/<run>...`
prints each engine's slowness: Q1, median and Q3 of its time divided by the optimal
time (the least time any engine finished the instance in, both NetworkX/SQLite
engines and Soufflé's execution time alone left out), over all graphs, queries
and parameter instances that one of those engines finished; NetworkX/SQLite's
ratios can thus be below 1. A failure (timeout, out of memory, not implemented,
not expressible, …) ranks above every ratio; a quartile falling on one shows
all the engine's failure kinds. Soufflé gets two rows: its total time and its
execution time alone. `merge` gives one set of quartiles over all query
classes; `split` gives two, side by side: reachability
(`reachability_between_annotations`), then bubbles (`simple_bubbles` and
`bicoloured_bubbles` together), each with its own failure kinds; other query
classes are left out, with a note. In LaTeX, one line per engine, 2
significant digits; in CSV, raw ratios and each failure kind's count.
