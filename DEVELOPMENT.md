# Developer reference

This is the detailed reference for `benchmark.py` and the on-disk schemas.
For a quick start (build a graph, export it, run the benchmark), see
[README.md](README.md). For the export pipeline internals and repository
layout, see [CLAUDE.md](CLAUDE.md).

## `benchmark.py`

```
./benchmark.py timeout_ms [--faster] [--select] [--no-commit] [--max-ram-mb N] [--max-disk-mb N] [--results-dir DIR]
# e.g. ./benchmark.py 5000 --max-ram-mb 4000 --max-disk-mb 2000
```

`timeout_ms` (queries that exceed it get the value `TIMEOUT`) is the only
positional argument; everything else is a flag. The three directories a run
uses are fixed next to `benchmark.py`: `dbs/` (the graphs), `results/`
(created if missing) and `queries/` (subdirectories whose name starts with
`_` are archives and are not run). They do not depend on the current working
directory, so a run reads and writes the same places whatever directory it
was launched from. `dbs/` and `queries/` cannot be pointed elsewhere at all;
only `--results-dir` moves the output, and only for that one run (see
below). All four engines (`sqlite3`,
`duckdb`, `networkdisk_signed`, `networkdisk_signed_ram`) always run, unless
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

Results live on **`results`**, an orphan branch holding nothing
else, checked out as a **git worktree at `results/`**, a sibling of the code
worktree rather than a directory inside it. The directory runs write to is
therefore the branch itself: `cd ../results && git log` shows every recorded
run, and no copying or syncing happens. Run directories sit at the
branch's root (a `results/` prefix would say nothing there), and the branch
shares no history with the code branches, so publishing results never
publishes code and vice versa.

A finished run commits its own run directory there, with the message
`benchmark results <YYYY-MM-DD-HH-MM-SS-UTC> (autocommit)`, naming that
directory as the commit's only pathspec -- runs left uncommitted by
`--no-commit` stay untracked in the worktree rather than being swept in.
`--no-commit` skips this, for a throwaway or debugging run that shouldn't
become history.

`--results-dir DIR` goes further and writes the whole run somewhere else, so
a throwaway run leaves the worktree alone instead of sitting in it untracked
until deleted. It implies `--no-commit` -- that directory is not the results
branch, so there is nothing to commit to -- and the run says so once rather
than reporting a commit that failed. `DIR` is resolved against the current
working directory and created if missing. It moves nothing else: the graphs
and queries are still read from the code worktree.

The worktree is created on demand: a run whose results directory is absent
or empty checks the branch out there, creating the orphan branch itself
(`git worktree add --orphan`) the first time, so a fresh clone needs no
setup. A directory that already holds files is left alone -- git will not
adopt one -- and the run reports that instead of committing.

The worktree sits beside the code one, not inside it, so the code branch
needs no `.gitignore` entry for it and -- more importantly -- no checkout,
rebase or branch switch on the code branch can write to or delete a recorded
run. Nothing in the repository deletes `results/`: the `Makefile`
has no `clean` target, so results are never removed by a build step. To
retire the worktree deliberately, `git worktree remove results` (it refuses
while uncommitted runs are in there) and `git worktree prune`; committed runs
survive on the branch regardless.

The commit is then pushed with `push -u origin results`. Because
the branch is an orphan, this publishes only results commits, never a code
commit that happens to precede them. The push is never forced and never
interactive (`GIT_TERMINAL_PROMPT=0`, ssh `BatchMode=yes`) and gives up
after two minutes, so a credential git would have to ask for fails there
rather than hanging a finished run. A rejected push -- typically the remote
having moved on -- is reported and left alone: nothing is fetched, rebased
or forced, and the commit stays local until you resolve it.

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

No redirection is needed -- everything is written directly into a fresh
directory per run, `results/<YYYY-MM-DD-HH-MM-SS-UTC>` (UTC, named for when
the run was launched), so runs accumulate side by side
instead of overwriting each other:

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
  (sqlite3) and `dbs/<graph>.duckdb` (duckdb), both opened `-readonly`, so a
  query that tries to write reports `ERROR` instead of altering the database
  every other representation derives from (`CREATE TEMP TABLE` still works:
  the temp database is separate) -- except `<q>.sqlite.sql` /
  `<q>.duckdb.sql`, which run on that engine only and are
  reported under query name `<q>` (for SQL the two dialects can't share,
  e.g. indexing `colors.colors_array`); Python queries
  (`.py`, networkdisk + networkx) run as `venv/bin/python <query.py> <graph>
  <params…>`, once on the `networkdisk_signed` engine (querying the graph
  live via the networkdisk library, disk-backed) and once on
  `networkdisk_signed_ram` (the same script and args, but with the
  `GRAPH_BACKEND` env var telling `utils/graph_backend.py` to hand back
  `G.copy_to_networkx()` instead, an in-memory networkx copy). Most
  reachability/bubbles queries run against the signed graph of
  the graph (`graph_backend.get_signed_graph()`, built ahead of time by
  `export_dbs/export_signed_graph.py` -- see `utils/signed_graph.py` and
  `queries/queries.md`'s "On directed paths" for why); tips/bicolouration
  don't need that and use `graph_backend.get_graph()` (the plain DBG)
  instead, under the same disk/RAM toggle. A query an engine cannot run --
  rejected SQL, a held DuckDB lock (close other `duckdb` sessions on the
  file), a missing db file, or a Python error -- gets the value `ERROR` in
  `time.csv` and a matching block here.
- `result.csv` -- header `database,engine,query class,query,rows,sha256`:
  what each experiment returned, rather than how long it took. `rows` is the
  number of rows, `sha256` a hash of the whole output. Both are blank for an
  experiment that produced none (`TIMEOUT`/`ERROR`/`OOM`/`DISKFULL`/`SKIPPED`),
  whose row is kept all the same: `result.csv` has exactly the rows of
  `time.csv`, in the same order, with the same four leading columns, so the
  two join 1:1. The output itself is **not** stored -- two engines agree iff
  their row count and hash agree.

  The hash is taken over the output normalized to one CSV row per line and
  sorted by each column's declared type (numeric columns sort as integers,
  not text -- see the params section below), identically for every engine
  (SQL queries are re-run internally with `.headers off` / `.mode csv`;
  `.py` output is parsed and re-encoded through Python's `csv` module), so
  the same result hashes the same whichever engine produced it. Unlike
  `.mode quote`, `.mode csv` doesn't add SQL-type-based quoting, so a VARCHAR
  column holding an integer-looking string renders identically to a native
  `INT` column.
- `query/` -- every query as it was actually run, at
  `query/<queryclass>/<params>/<query file>` -- one directory per (query
  class, parameter instance), as `result.csv`'s first four columns name them
  (a non-parametric class like `tips` has no `<params>` directory level at
  all). A `.sql` file is stored with its placeholders substituted, and a
  `.sql.sh` generator as the SQL it emitted, under the generator's name minus
  the `.sh`; both keep any `.sqlite`/`.duckdb` engine suffix, so the two
  dialects of one query don't collide. Neither depends on the database, so
  all of them share one file. A `.py` query, having no substituted text, is
  stored as a verbatim copy of the script plus a `<query>.py.cmd` file
  holding the command line it runs with -- one per database, since the script
  takes the database as an argument. Every query the run covered is recorded,
  including ones `--faster` skipped, so a `result.csv` row points at a file
  here whatever its status -- the one exception being a `.sql.sh` generator
  that failed or timed out, which never produced any SQL to record.
- `mismatches.log` -- for every section (see below) whose engines disagreed,
  each engine's row count and content digest.
- `environment.log` -- what the run ran on, written before the first
  experiment (so it survives a run that is killed) and closed with a
  `[completed]` section holding the duration when the run ends -- no such
  section means the run didn't finish. In `[...]`-headed sections: `run` (the
  full command line, the flags, and the graphs/classes/engines that actually
  ran, which is how `--select`'s choices are recorded), `benchmark repo` and
  `vizitig` (branch, commit, and what the tree carries uncommitted -- a commit
  alone doesn't identify what ran -- listed path by path, with tracked
  changes counted apart from untracked files, and untracked files listed in
  full (`-uall`) so one inside an untracked directory is still seen. A
  pip-installed vizitig has no tree and is recorded by its pinned version
  instead), `engines` (sqlite3/duckdb/lbug versions and the
  binary used, plus the venv's python, networkdisk and networkx), `engine
  settings` (sqlite3's compile options and DuckDB's
  `memory_limit`/`threads`/`temp_directory`, read through one of the run's
  own `.duckdb` files because DuckDB derives the spill directory from the
  database -- configuration moves timings more than a version string does), `machine`
  (`uname -a`, OS, CPU, cores, RAM), `storage` (the device behind the db and
  run directories, whether it's an SSD or network-mounted, and free space),
  `load` (AC or battery, and load average -- both silently make timings
  incomparable), and `databases` (each graph's k and the size and build time
  of every file the engines read for it: the exported `.sqlite`/`.duckdb`,
  plus the vizitig `.db` and the `_signed.graphdb` that the networkdisk
  engines query in place under `~/.vizitig/data`). Probing is best-effort:
  anything that can't be determined reads `unavailable` rather than failing
  the run.

  Both kinds count as making the tree dirty, all of them except the few
  paths matching `IGNORED_PATHS` (`utils/environment.py`): today just
  `*.DS_Store`, which no query can read, whether tracked or not. The list
  is deliberately a **denylist, not an allowlist of things that matter**.
  The two mistakes are not symmetric: a missing denylist entry costs one
  spurious warning, which you see and fix, whereas a missing allowlist entry
  silently withholds the warning for a file that did take part in the run,
  and records an irreproducible result as reproducible. So a new engine,
  query language, or data format needs no change here -- an unrecognised
  untracked file warns by default, which is the safe direction. Only add a
  pattern once you are sure nothing the benchmark reads can match it.

  A run that dies instead gets an `[interrupted]` section naming what
  stopped it -- Ctrl-C, `kill` (SIGTERM unwinds like Ctrl-C), or the
  exception -- and how many experiments had finished. `time.csv` and
  `result.csv` are written on the way out too, so the experiments that did
  finish keep their timings; only `mismatches.log` is lost, being written
  after the loop. Neither `[completed]` nor `[interrupted]` means the
  process was killed outright (SIGKILL), which nothing can record.

  A run that ends early has its directory renamed -- `_interrupted` when it
  was stopped, `_crash` when an exception escaped the loop -- so a partial
  run is recognisable in the results branch without opening its
  `environment.log`. Note that a query failing is neither: a bad SQL
  statement, a held DuckDB lock or a timeout is an ordinary recorded
  outcome (`ERROR`/`TIMEOUT` in `time.csv`, detail in `errors.log`) and the
  run carries on. `_crash` means the run itself could not continue.

  A crashed run is left where it is, uncommitted, with what it had recorded:
  a crash is a bug to look at, not a decision to make, so nothing is asked.
  An interrupted run's autocommit message says `(autocommit, interrupted)`,
  and the run asks what to do with it: keep and commit
  (the default), keep without committing, or delete. Under `--no-commit` or
  `--results-dir`, where nothing would be committed anyway, the choice is
  just keep (the default) or delete. The question is only asked on a
  terminal: a run with no tty -- `nohup`, a batch scheduler killing it at
  its walltime -- takes the default and says so rather than blocking on
  input that cannot come, and a second Ctrl-C or an EOF at the prompt takes
  the default too.
- `pip.log` -- `pip freeze` for the venv, one package per line, kept separate
  so `environment.log` stays readable and two runs' dependencies diff
  directly.

Hashing the output doesn't add measurable overhead to the recorded time: the
timed subprocess call writes its output straight to a scratch file (OS-level
redirection, like shell `>`, no Python-side buffering/decoding); only after
timing stops is that file read back, sorted/normalized and hashed, then
deleted. No query file needs its own `ORDER BY`/`.sort()`: sorting is done
once, centrally, here -- a query's own sort algorithm would otherwise become
part of its measured time. The scratch files live in a `.scratch/` directory
inside the run directory, removed when the run ends; they are kept there
rather than in the system temp dir so that the disk-usage polling above still
watches the filesystem the results are written to.

While it runs, a console report prints one **section** at a time, as soon as
it's ready -- a section is every query file in a class (e.g.
`bounded_reachability_recursive.sql`, `bounded_reachability_joins.sql.sh` and
`bounded_reachability_shortestpath.py` all answer the same question for a
given SOURCE/MAXDIST, so they're reported together), with engines ranked
fastest to slowest and flagged if they don't all agree.

It closes on two separate verdicts, because whether the engines agreed and
whether they all ran are different questions: one line for cross-engine
agreement, and one for how many experiments produced any output at all,
listing the statuses of those that didn't. Without the second, a run in
which an engine never produced a number -- a timeout, or a DuckDB lock held
by another session -- reads exactly like a clean pass. The same tally is
recorded in `environment.log`'s `[completed]` section. Last comes the run
directory and the files in it, one per line, each with a word on what that
file holds.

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
Excluded columns still count towards `result.csv`'s `sha256`, which always
covers the whole output; only the cross-engine comparison drops them. Absent
for a class, every column participates in both (the default).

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
`K = 1:20:1,20:30:2`. Text enclosed in single quotes (e.g. `'Exon(transcript:ENST...)'`)
is treated as a string literal: colons or commas inside quotes are not recognized
as range or union delimiters.

## Schemas

### Relational databases

The canonical `.sqlite` file (built by `export_sqlite.py`) and the `.duckdb`
file (built from it by `sqlite_to_parquet.sql`) are both typed and
constrained -- see CLAUDE.md's "Relational schema" section for the logical
column list and the constraints (every column `NOT NULL`, foreign keys to
`nodes(node)`/`color_names(idx)`, `UNIQUE`, `CHECK`s), omitted below.
DuckDB (the Parquet files, exported from it, have the same types):

```
CREATE TABLE nodes(node INTEGER PRIMARY KEY);
CREATE TABLE edges("source" INTEGER, "target" INTEGER, leftsign TINYINT, rightsign TINYINT, PRIMARY KEY("source", "target"));
CREATE TABLE "sequences"(node INTEGER PRIMARY KEY, "sequence" VARCHAR);
CREATE TABLE annotations(node INTEGER, annotation VARCHAR, PRIMARY KEY(node, annotation));
CREATE TABLE color_names(idx INTEGER PRIMARY KEY, name VARCHAR);
CREATE TABLE colors(node INTEGER PRIMARY KEY, colors_array INTEGER[]);
CREATE TABLE colors_by_line(node INTEGER, colorid INTEGER, abundance INTEGER, PRIMARY KEY(node, colorid));
CREATE TABLE graph_info(name VARCHAR PRIMARY KEY, k INTEGER);
CREATE VIEW degrees_total AS ...;   -- (node, total)
CREATE VIEW degrees_color AS ...;   -- (node, colorid, degree)
```

SQLite is the same with `INTEGER` signs, `TEXT` strings,
`colors_array TEXT` holding a JSON array, and `WITHOUT ROWID` on `edges`,
`colors_by_line` and `annotations`. The views are
defined once, in `export_dbs/templates/degrees_views.sql`. The CSV export
has the tables only (no views), `colors_array` as `[1,0,...]` text.

### Property graphs

Disabled for now (not yet ported to the schema above); the last schema was:

```
CREATE NODE TABLE Unitigs (name INT PRIMARY KEY, color_1 FLOAT, ..., color_n FLOAT, sequence STRING);
CREATE REL TABLE To (FROM Unitigs TO Unitigs, leftsign INT8, rightsign INT8);
CREATE NODE TABLE Annotations (name STRING PRIMARY KEY);
CREATE REL TABLE HasAnnotation (FROM Unitigs TO Annotations);
```

### Signed graph

`export_dbs/export_signed_graph.py` builds `<graph>_signed.graphdb`, a plain
networkdisk-backed graph (like the vizitig/networkdisk graph itself, no
node/edge data columns) whose nodes are `utils/signed_graph.py`-encoded `(node,
sign)` states and whose edges encode directed-path (strand-consistent)
adjacency as plain graph adjacency -- see `utils/signed_graph.py` and
`queries/queries.md`'s "On directed paths". It lives in `~/.vizitig/data`
next to `<graph>.db`, not in the exported `dbs/`: `utils/graph_backend.py`'s
`.py`-query helpers consult it the same way they consult the live
vizitig/networkdisk graph, not as one of the portable per-backend exports.
Its extension is deliberately not `.db`: `vizitig.info.graphs_list()`
enumerates vizitig's own graphs in that same directory by globbing `*.db`,
so a `.db` file there would show up as a bogus graph in `vizitig info` and
friends -- see `signed_graph.SIGNED_GRAPH_SUFFIX`.

## Type checking

The Python code is typed and checked with mypy, run from `code/`:

```bash
venv/bin/pip install mypy types-networkx   # once: mypy, and networkx's type stubs
venv/bin/mypy .
```

`mypy.ini` excludes `venv/` and every `_archive/` directory. vizitig ships no
type information, so each vizitig import carries a
`# type: ignore[import-untyped]`.
