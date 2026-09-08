# Developer reference

This is the detailed reference for `benchmark.py` and the on-disk schemas.
For a quick start (build a graph, export it, run the benchmark), see
[README.md](README.md). For the export pipeline internals and repository
layout, see [CLAUDE.md](CLAUDE.md).

## `benchmark.py`

```
./benchmark.py timeout_ms [db_dir] [output_dir] [queries_dir] [--faster] [--select] [--max-ram-mb N] [--max-disk-mb N]
# e.g. ./benchmark.py 5000 dbs results queries --max-ram-mb 4000 --max-disk-mb 2000
```

`timeout_ms` is mandatory (queries that exceed it get the value `TIMEOUT`);
the rest are optional and positional, in that order: `db_dir` (default
`dbs`), `output_dir` (default `results`, created if missing), `queries_dir`
(default `queries`). Paths are resolved relative to the current working
directory, not the script's own location -- run it from
the repo root for the defaults to line up. All four engines (`sqlite3`,
`duckdb`, `networkdisk_3port`, `networkdisk_3port_ram`) always run, unless
narrowed down with `--select`; there is no non-interactive engine filter.

`--faster` (a real flag, may appear anywhere; off by default) makes a
`(query, engine)` that times out skip every larger value of that query's
last parameter (e.g. larger `MAXDIST` for the same `SOURCE`), reporting
`SKIPPED` instead of burning the full timeout again on values assumed to be
at least as slow. This only applies to classes whose `.params` file opts in
with a header line that is exactly `# <faster-monotonic>`, asserting that
the last-declared placeholder really is a cost knob (larger => at least as
expensive) -- this can't be inferred automatically (e.g. a colour name or an
unrelated node id has no such ordering), so classes that don't opt in always
run every combo under `--faster`, exactly as if the flag were off for them.

`--select` (also real, also off by default) interactively prompts -- via a
terminal checkbox menu, or a plain numbered prompt if stdin/stdout isn't a
TTY -- for which graphs, query classes, and engines to run, and restricts
the run to just that subset. Useful for re-running one query class on one
engine after fixing a bug, without waiting on the rest.

Every experiment's peak RSS and disk consumption (the query's subprocess,
plus anything spilling to the system temp dir, e.g. DuckDB/SQLite's own
out-of-core temp files) are sampled and recorded in `time.csv` regardless
of whether any limit is set. `--max-ram-mb N` / `--max-disk-mb N` (both
optional; unset means unchecked, today's behaviour) additionally cap
those: breaching either kills the subprocess (its whole process group) and
reports `OOM`/`DISKFULL` in `time.csv` -- a clean status, like `TIMEOUT`,
not an `ERROR` -- and both count as "too expensive" for `--faster`'s
skip-ahead the same way a timeout does. Both sampling and enforcement work
by polling every ~200ms (RSS via `/proc` or `ps`; disk via free-space delta
on the relevant filesystems) rather than a hard `RLIMIT_AS`/`RLIMIT_FSIZE`:
an rlimit on virtual address space would false-positive on mmap-heavy
engines like DuckDB, which reserve far more address space than they
actually use. This means detection (and the recorded peak) lags reality by
up to a poll interval -- a query finishing faster than that is never
sampled, and shows up blank rather than a misleading `0` -- and disk usage
is inferred from a shared machine-wide free-space counter, so a
concurrent, unrelated process filling the same disk can also trip
`--max-disk-mb` or inflate the recorded peak. `.sql.sh` generator scripts
(the SQL text they emit, not the query itself) aren't covered by either.

No redirection is needed -- everything is written directly into `output_dir`:

- `time.csv` -- header `database,engine,query class,query,time (in ms),max
  ram (MB),max disk (MB)` (query class is the query's directory); the time
  is wall-clock. A query an engine cannot run gets `ERROR`; `TIMEOUT` if it
  exceeds `timeout_ms`; `OOM`/`DISKFULL` if it breaches
  `--max-ram-mb`/`--max-disk-mb`; `SKIPPED` if `--faster` gave up on it. The
  `max ram`/`max disk` columns are the experiment's peak RSS and peak disk
  consumption (see `--max-ram-mb`/`--max-disk-mb` above for how each is
  sampled) regardless of outcome -- blank, not `0`, if the query finished
  faster than one poll interval and so was never sampled.
- `errors.log` -- for every `ERROR` row, the engine's full error message
  verbatim. SQL queries (`.sql`/`.sql.sh`) run against `dbs/<graph>.sqlite`
  (sqlite3) and `dbs/<graph>.duckdb` (duckdb, `-readonly`); Python queries
  (`.py`, networkdisk + networkx) run as `venv/bin/python <query.py> <graph>
  <params…>`, once on the `networkdisk_3port` engine (querying the graph
  live via the networkdisk library, disk-backed) and once on
  `networkdisk_3port_ram` (the same script and args, but with the
  `GRAPH_BACKEND` env var telling `graph_backend.py` to hand back
  `G.copy_to_networkx()` instead, an in-memory networkx copy). Most
  reachability/bubbles queries run against the "3-port" state-expansion of
  the graph (`graph_backend.get_port_graph()`, built ahead of time by
  `export_dbs/export_3port_graph.py` -- see `port_graph.py` and
  `queries/queries.md`'s "On directed paths" for why); tips/bicolouration
  don't need that and use `graph_backend.get_graph()` (the plain DBG)
  instead, under the same disk/RAM toggle. A query an engine cannot run --
  rejected SQL, a held DuckDB lock (close other `duckdb` sessions on the
  file), a missing db file, or a Python error -- gets the value `ERROR` in
  `time.csv` and a matching block here.
- `outputs/` -- for every successful experiment, its query output as CSV, at
  `outputs/<queryclass>/<params>/<query>__<database>__<engine>.csv` -- one
  directory per (query class, parameter instance), shared by every query
  variant/database/engine for that combination, so neither the class nor the
  params need repeating in the filename (a non-parametric class like `tips`
  has no `<params>` directory level at all). Each file is one row per line,
  sorted for a deterministic order using each column's declared type
  (numeric columns sort as integers, not text -- see the params section
  below) -- normalized the same way for all engines (SQL queries are
  re-run internally with `.headers off` / `.mode csv`; `.py` output is parsed
  and re-encoded through Python's `csv` module), so the files for the same
  query are directly diffable across engines. Unlike `.mode quote`, `.mode
  csv` doesn't add SQL-type-based quoting, so a VARCHAR column holding an
  integer-looking string (as in DuckDB's all-VARCHAR export) renders
  identically to a native `INT` column. `TIMEOUT`/`ERROR`/`SKIPPED`
  experiments write no file here.
- `mismatches.log` -- for every section (see below) whose engines disagreed,
  each engine's row count and content digest.

Saving `outputs/` doesn't add measurable overhead to the recorded time: the
timed subprocess call writes its output straight to a temp file (OS-level
redirection, like shell `>`, no Python-side buffering/decoding); only after
timing stops is that file read back, sorted/normalized, and moved into
place. No query file needs its own `ORDER BY`/`.sort()`: sorting is done
once, centrally, here -- a query's own sort algorithm would otherwise become
part of its measured time.

While it runs, a console report prints one **section** at a time, as soon as
it's ready -- a section is every query file in a class (e.g.
`bounded_reachability_recursive.sql`, `bounded_reachability_joins.sql.sh` and
`bounded_reachability_shortestpath.py` all answer the same question for a
given SOURCE/MAXDIST, so they're reported together), with engines ranked
fastest to slowest and flagged if they don't all agree.

## `.params` files

Every query class has exactly one shared `<queryclass>/<queryclass>.params`
file -- even a non-parametric class like `tips/` has one, purely to declare
the query's output shape:
```
# <output>      node:int
```
one `name:int`/`name:str` token per output column; mandatory for every
class, and checked before anything runs (a missing/malformed declaration
aborts immediately). Optionally, a second header line can name output
columns (by the names just declared) to exempt from the cross-engine
mismatch check above -- e.g. a shortest path's exact content can legitimately
differ between engines/algorithms even when its length doesn't:
```
# <digest-exclude>      path
```
Excluded columns are still saved to `outputs/` normally, just not compared
for agreement; absent for a class, every column participates (the default).

If the class also takes parameters (e.g. bicolouration's
two colours, reachability's start node), the same file adds a `<dbname>`
header naming them and one data row per graph:
```
# <output>      node:int
# <dbname>      :COLOUR_A               :COLOUR_B
cic_k31_f1      CIC_exons              ENST00000940332.1
```
Every `.sql` file in the class gets these substituted into its `:PLACEHOLDER`
tokens; `.py`/generator files receive them positionally as argv. The `:NAME`
sigil is SQL's named-parameter syntax, chosen so that a SQL formatter leaves
placeholders intact -- but substitution is still plain text (`benchmark.py`'s
`sql.replace`), so they never reach an engine as real bound parameters.

A numeric param value may be a union of ranges `start:stop:step` and single
values (step optional, default 1; both ends inclusive), e.g.
`K = 1:20:1,20:30:2`.

## Schemas

### Relational databases

The canonical `.sqlite` file (built by `export_sqlite.py`) has native-typed
columns -- see CLAUDE.md's "Relational schema" section for the logical
column list (`nodes(name)`, `edges(id, source, target, leftsign, rightsign)`,
etc.). The DuckDB/CSV/Parquet exports are produced from it with
`sqlite_all_varchar=true`, so every column in *those* is `VARCHAR` regardless
of its type in the `.sqlite` file:

```
CREATE TABLE nodes("name" VARCHAR);
CREATE TABLE edges(id VARCHAR, "source" VARCHAR, "target" VARCHAR, leftsign VARCHAR, rightsign VARCHAR);
CREATE TABLE colors("name" VARCHAR, color_1 VARCHAR, ..., color_n VARCHAR);
CREATE TABLE "sequences"("name" VARCHAR, "value" VARCHAR);
CREATE TABLE degrees("name" VARCHAR, total VARCHAR, color_1 VARCHAR, ..., color_n VARCHAR);
CREATE TABLE annotations("name" VARCHAR, annotation VARCHAR);
```

### Property graphs

```
CREATE NODE TABLE Unitigs (name INT PRIMARY KEY, color_1 FLOAT, ..., color_n FLOAT, sequence STRING);
CREATE REL TABLE To (FROM Unitigs TO Unitigs, leftsign INT8, rightsign INT8);
CREATE NODE TABLE Annotations (name STRING PRIMARY KEY);
CREATE REL TABLE HasAnnotation (FROM Unitigs TO Annotations);
```

### 3-port state graph

`export_dbs/export_3port_graph.py` builds `<graph>_3port.graphdb`, a plain
networkdisk-backed graph (like the vizitig/networkdisk graph itself, no
node/edge data columns) whose nodes are `port_graph.py`-encoded `(node,
port)` states and whose edges encode directed-path (strand-consistent)
adjacency as plain graph adjacency -- see `port_graph.py` and
`queries/queries.md`'s "On directed paths". It lives in `~/.vizitig/data`
next to `<graph>.db`, not in the exported `output_dir`: `graph_backend.py`'s
`.py`-query helpers consult it the same way they consult the live
vizitig/networkdisk graph, not as one of the portable per-backend exports.
Its extension is deliberately not `.db`: `vizitig.info.graphs_list()`
enumerates vizitig's own graphs in that same directory by globbing `*.db`,
so a `.db` file there would show up as a bogus graph in `vizitig info` and
friends -- see `port_graph.PORT_GRAPH_SUFFIX`.
