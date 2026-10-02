# `benchmark.py` internals

Read before changing `benchmark.py` or `utils/environment.py`. The
user-facing summary is `docs/benchmark.md`; this file holds what it leaves out.

## Directories

`dbs/`, `queries/` and the results worktree are resolved from `benchmark.py`'s
own location, never the working directory, so a run reads and writes the same
places wherever it is launched. `dbs/` and `queries/` cannot be moved;
`--results-dir DIR` (resolved against the cwd, created if missing) moves only
one run's output. A leftover positional argument is rejected, not ignored.
There is no non-interactive engine filter: all seven engines run unless
narrowed with `--select`.

## Loop order

graph → engine (`ALL_ENGINES` order, fixed) → class → combo → query file
(`run_engine_block`). No other engine runs inside an engine's block. Each
graph's combos are computed once, so every engine runs the same ones in the
same order; with `--faster`, give-ups are per (engine, class).
`print_section` runs only after the graph's last engine block, from the rows
collected per (class, combo). An interrupt mid-graph prints nothing for that
graph; its rows still reach the CSVs. An engine with no query to run on the
graph gets no block. Meanwhile `Progress` redraws one line per block in
place (`\r`, on a terminal only: `USE_COLOR`), the name on the left and the
bar, count (padded to the total's width) and clock right-aligned: the bar
counts runs (queries × `--repeat`; a query that stops early jumps to its
last run), and the block's elapsed time is redrawn about once a second from
`execute()`'s poll loop, inside the timed wait: a query ending during a
redraw is noticed one short terminal write later. The line is kept narrower
than the terminal: the bar shrinks, and below `PROGRESS_BAR_MIN_WIDTH` the
block's name is printed once on a line of its own and the bar is redrawn
right-aligned on the next (`two_lines`, decided when the block starts); text
that still does not fit is cut. This is because `\r` only returns to the
start of a wrapped line's last row and every redraw would leave a copy of
the rows above. Without a terminal the line is printed once, with the
block's number of runs. `write_result_csvs` sorts rows itself, so the loop
order never shows in `time.csv`/`result.csv`.

## Engines

- `.sql` runs as `sqlite3 -readonly dbs/<graph>.sqlite` and
  `duckdb -readonly dbs/<graph>.duckdb`, so a query that writes gets `ERROR`
  instead of altering the database every export derives from.
  `CREATE TEMP TABLE` still works.
- `.cypher` runs as `kuzu -r -m csv -s -b dbs/<graph>.kuzu` and the same
  with `lbug` on `dbs/<graph>.lbug`. The two need separate databases: Kùzu
  0.11.3 and LadybugDB 0.21.0 each reject the other's (`KUZU` storage
  version 39, `LBUG` version 47); they run the same query files. Both CLIs:
  - print a failed query's `Error: …` to stdout and exit 0, so an `ok` run
    whose stdout has a line starting `Error:` is recorded as `ERROR`, with
    that stdout in `errors.log`;
  - print a header line before every result, even an empty one, and have no
    flag to turn it off: the first line is dropped before hashing, so a
    `.cypher` file must hold exactly one statement;
  - print nothing for a file with no statement, which is recorded as
    `ERROR` too.
- `.py` runs as `venv/bin/python <query.py> <graph> <params…>`, with the code
  worktree on `PYTHONPATH`. `networkdisk_signed` and `networkdisk_signed_ram`
  run the same script; the `GRAPH_BACKEND` env var makes
  `utils/graph_backend.py` return either the disk-backed graph or its
  `copy_to_networkx()`.
- A held DuckDB lock (another `duckdb` session on the file) shows up as
  `ERROR`.
- `neo4j` runs each query with its client,
  `tools/neo4j-venv/bin/python utils/neo4j_query.py <bolt URI> [--timeout s]`,
  the query on stdin (one statement; a trailing `;` is dropped). It prints a
  header line then CSV rows formatted as Kùzu's csv mode does (quoting only
  when needed, `NULL` and `''` both `""`, floats `%f`, `True`/`False`, lists
  `[a,b]` with their elements unquoted and the whole field quoted if needed;
  byte-identical on probes of each type, 2026-10-02), so the first
  line is dropped like Kùzu's. Unlike the Kùzu/LadybugDB CLIs, a failure
  exits 1 with `Error: <Neo4j code>: <message>` on stderr; the header may
  already be on stdout. `--timeout` is the server-side transaction timeout:
  the server terminates the transaction
  (`Neo.ClientError.Transaction.TransactionTimedOutClientConfiguration`).
  The client's startup (Python, driver, connection) is timed, like a CLI's:
  about 0.22 s for `RETURN 1` (2026-10-02).
- `neo4j`'s server (`utils/neo4j_server.py`, a context manager) runs for the
  graph's neo4j block (`neo4j_server()` in `benchmark.py`), untimed, and is
  restarted before each query class but the first (`neo4j_restart()`):
  started on a free local port, read-only, without auth, heap and page cache
  `NEO4J_HEAP`/`NEO4J_PAGECACHE`, `dbms.memory.transaction.total.max` =
  `NEO4J_TRANSACTIONS_MAX` (memory Neo4j tracks for all running
  transactions, mostly heap: a ceiling within the heap, not an extra pool),
  `db.transaction.timeout` = timeout + `NEO4J_TIMEOUT_MARGIN_S`, a backstop
  only: the benchmark kills the client at the timeout, and the server ends a
  transaction within a second of its client's connection dropping (checked
  2026-10-02). Its configuration, logs and run files are in `.scratch/`.
  Before each run, untimed (`neo4j_prepare()`): restart the server if it
  died (its log tail in `errors.log`), terminate leftover user transactions
  (`SHOW TRANSACTIONS … TERMINATE TRANSACTIONS`) and wait until none is left,
  `CALL db.clearQueryCaches()`. Eviction runs after the server is (re)started (its
  start reads part of the store); Neo4j's own page cache then still holds
  what the start read. No RSS/disk sampling and no `--max-ram-mb` /
  `--max-disk-mb` for its runs (`execute(sample=False)`): the client's would
  mean nothing. A server that does not start (missing `tools/`, a database
  locked by another server, e.g. a `utils/neo4j_shell.sh` session on the same
  graph) is logged once in `errors.log` (`NEO4J SERVER`), and the block's
  queries are `ERROR`; a missing `dbs/<graph>.neo4j/` starts no server.
  Neo4j's memory and transaction-timeout errors map to `OOM` and `TIMEOUT`
  (`ENGINE_FAILURES`). Stopping waits for the clean shutdown (~10 s), then
  kills the process group; a second Ctrl-C meanwhile kills it at once.
  SIGKILL of `benchmark.py` leaves the server running (its own session).

## What a Neo4j time is made of

Measured 2026-10-02 on `cic_k31_f1` and `covid_001000g_k31_f1`, steady state:

- the client's start, ~215 ms per run, ~190 ms of it `import neo4j` (the
  driver always loads its async machinery, `asyncio` included); the Kùzu
  CLI answers `RETURN 1` in ~50 ms. Kept (user decision): the client's
  start is timed, like a CLI's;
- compiling the plan, paid on every run since the plan cache is cleared:
  ~25 ms for `tips`, ~120–140 ms for `simple_bubbles` (from `EXPLAIN` after
  `db.clearQueryCaches()`, and server times with and without the cache);
- executing: ~2–3 ms on cic, ~20 ms (`tips`) and ~220 ms (`simple_bubbles`)
  on covid1000.

Warm-up: on a fresh server, a query's first run is 2–4× slower than its
later ones (550–2150 ms against 270–650 ms), fading over 3–5 runs, as much
on cic (25 nodes) as on covid1000: the JVM, not the data. The first query
class on a server paid the most (`simple_bubbles` on cic: 1110 ms first,
697 ms second), hence the restart before each class (user decision), with
eviction per class for every engine so that the classes start alike.

## Cache eviction

Before each query class of an engine block (`run_engine_block`), untimed,
`evict()` drops the engine's data from the OS page cache, so that every
class's first run starts cold (the engines' own caches are already cold:
each run is a fresh process; Neo4j's server is restarted first). The
method is chosen once, in `choose_eviction()`, before the run directory
exists, and recorded as `cache eviction` in `environment.log`:

- Linux: `posix_fadvise(DONTNEED)` on every file of `engine_data_files()`
  (`dbs/<graph>.<ext>`, or the vizitig `.db` and the signed graph for the
  networkdisk engines, plus `-wal`/`-shm`/`.wal` siblings; directories
  walked). No root needed. Advisory: the kernel keeps pages another process
  has mapped, so check with `fincore` on a new machine.
- macOS: `sudo -n purge`, which empties the whole cache. The password is
  asked once (`sudo -v`, only with a terminal); a daemon thread then renews
  the credentials every `SUDO_KEEPALIVE_S` seconds, concurrently with the
  timed queries (one short `sudo -v` process a minute).
- Otherwise, or with `--no-evict`: nothing.

The two are not the same cold: `purge` also evicts the engines' binaries,
Python and the venv's libraries, which per-file eviction leaves cached, so
first runs measured on macOS are not comparable with Linux ones. A block
whose engine has no data file at all counts as a failed eviction.

Eviction never stops a run (user decision): when it cannot be set up, a
warning is printed and the method is recorded as `unavailable (<reason>)`;
when it fails for a block, the block is warned about and listed under
`[cache eviction failed]` in `environment.log`.

## `--repeat N`

Each query runs N times back to back inside its engine block (the first run
counts), one `Row` per run; a run that does not produce output ends that
query's repetitions, so its rows are the successful runs then the failed
one. `SKIPPED` has one row with `repetition` blank (`None`). The console
groups a section's rows by (query, engine) in `QueryRuns`: a failure shows
as `TIMEOUT (repetition 3/5)`, ranked like any failure; otherwise the median,
plus Q1/Q3 from `QUARTILES_FROM` runs (`statistics.quantiles`, inclusive
method), ranked by the median; RAM and disk are the maximum over the runs.
All the section's hashes are compared together, so runs of one engine that
disagree (`⚠ VARIES`) are a mismatch too, logged run by run in
`mismatches.log`. Experiment counts (console, `environment.log`) count
queries, not runs (`query_outcomes`). `--faster` gives up when a query's
last run failed for lack of time, memory or disk.

## `--faster`

Only classes whose `.params` has the line `# <faster-monotonic>` are
affected: it asserts that the last placeholder is a cost knob (larger is at
least as expensive), which cannot be inferred. `TIMEOUT`, `OOM` and
`DISKFULL` all trigger the skip.

## RAM and disk limits

Peak RSS and disk are sampled every ~200 ms whether or not a limit is set:
RSS via `/proc` or `ps`, disk as the free-space delta on the filesystems of
the run directory and the system temp dir (DuckDB/SQLite spill files).
Breaching a limit kills the query's whole process group. Not an rlimit:
`RLIMIT_AS` false-positives on mmap-heavy engines like DuckDB. Consequences:

- detection lags by up to one poll; a query faster than one poll is never
  sampled and gets a blank peak, not `0`;
- the disk counter is machine-wide, so an unrelated process filling the same
  disk can trip `--max-disk-mb` or inflate the peak;
- RSS polling sees only the process-group leader (see `TODO.md`).

`OOM` and `DISKFULL` are also recorded, with or without these limits, when
the engine itself fails for lack of memory or disk: an error whose message
matches `ENGINE_FAILURES` (Kùzu/LadybugDB's full buffer pool, DuckDB's
`Out of Memory Error`, SQLite's `out of memory` and `database or disk is
full`, Python's `MemoryError`, `No space left on device`, Neo4j's
`MemoryPoolOutOfMemoryError`/`OutOfMemoryError`), and `TIMEOUT` for Neo4j's
`Neo.ClientError.Transaction.TransactionTimedOut…`. Its message
still goes to `errors.log`, under an `OOM`/`DISKFULL` header; a kill by
the limits logs nothing. Kùzu and LadybugDB keep their data in a buffer
pool fixed when the database opens (`-d`, not passed: about 80% of RAM);
a query that needs more pages while all are pinned fails with
`Buffer manager exception: Unable to allocate memory`. Only the Kùzu
message has been seen in a run (2026-10-01-19-53-17-UTC); Neo4j's were
checked on a server with a 10 MB transaction cap and a 1 s transaction
timeout (2026-10-02); the other patterns come from the engines' documented
messages.

## Output hashing

The timed subprocess writes straight to a scratch file in `<run>/.scratch/`
(inside the run directory, so the disk polling watches it). After timing
stops, the output is read back, normalised to one CSV row per line, sorted by
each column's declared type (`int` columns numerically), and hashed.
SQL is re-run with `.headers off` / `.mode csv` (not `.mode quote`, which
would quote a VARCHAR integer differently from an `INT`); `.py` output is
re-encoded through Python's `csv`. Sorting happens here once, so queries need
no `ORDER BY`, which would otherwise be timed.

`result.csv` has exactly the rows of `time.csv`, same order, same five
leading columns. `sha256` covers the whole output.

## `query/`

`query/<class>/<params>/<file>` (no `<params>` level for a non-parametric
class). `.sql` and `.cypher` are stored substituted, keeping any engine
suffix; `<q>.kuzu.cypher` is the file both `kuzu` and `lbug` ran.
A `.py` is a verbatim copy plus `<query>.py.cmd`, one per database. Skipped
queries are recorded too.

## `environment.log`

Written before the first experiment, so it survives a killed run. Sections:
`run` (command line, flags including `--repeat` and the cache eviction
method, what `--select` chose), `benchmark repo`,
`vizitig`, `engines`, `engine settings` (sqlite3 compile options; DuckDB
`memory_limit`/`threads`/`temp_directory`, read through one of the run's
`.duckdb` files since DuckDB derives the spill directory from the database;
Kùzu and LadybugDB `threads`/`timeout`/`var_length_extend_max_depth`/
`spill_to_disk`, read in-memory, the buffer pool size not being queryable),
`machine`, `storage`, `load` (AC/battery, load average), `databases` (each
graph's k and the size and build time of every file an engine reads). Every
probe falls back to `unavailable` and never aborts the run.
During the run, `[cache eviction failed]` may follow, one line per engine
block that may have started warm; then `[completed]` or `[interrupted]`.

The two repo sections list uncommitted changes path by path, untracked files
in full (`-uall`). Everything counts as dirty except `IGNORED_PATHS`
(`*.DS_Store`). This is a denylist on purpose: a missing entry costs one
spurious warning, whereas a missing allowlist entry would silently record an
irreproducible run as reproducible. Add a pattern only if nothing the
benchmark reads can match it.

## `databases.csv`

Written with `time.csv` at the end of the run (completed, interrupted or
crashed; not after a SIGKILL), for the graphs the run selected: counting
reads the `.sqlite` files, so doing it before the experiments would warm the
cache for the first sqlite3 queries. The counts are `count(*)` of `nodes`,
`color_names`, `colors_by_line` and `annotations`, and the summed length of
`sequences.sequence`, in `dbs/<graph>.sqlite` opened read-only (about 5 s
for the six graphs of 2026-10-01); the CSV size is the bytes of
`dbs/<graph>_csv/*.csv` except `colors.csv`, which holds the same colours as
`colors_by_line.csv` in another layout. A graph whose counts fail
gets blank fields and a warning, never an abort.
`plot_results/` reads this file, which is how a run's figures survive the
removal of its `dbs/`.

## End of a run

- Completed: a `[completed]` section with the duration and the tally of
  experiments that produced no output.
- Ctrl-C or SIGTERM: an `[interrupted]` section, `time.csv`/`result.csv`
  still written (`mismatches.log` is lost), directory suffixed
  `_interrupted`. On a tty it asks: keep and commit (default), keep, or
  delete; without a tty, or on a second Ctrl-C or EOF, it takes the default.
  Under `--no-commit`/`--results-dir` the choice is keep or delete.
- An exception escaping the loop: suffix `_crash`, left uncommitted, nothing
  asked. A failing query is not a crash.
- SIGKILL: neither section.

## Results branch

`results` is an orphan branch checked out as a worktree beside `code/`, so no
checkout on `code` can touch recorded runs, and nothing in the repo deletes
it. If the directory is absent or empty, a run creates the worktree
(`git worktree add --orphan` the first time); a non-empty directory is left
alone and the commit skipped.

A finished run commits only its own directory, as
`benchmark results <timestamp> (autocommit)` (`, interrupted` when stopped),
then runs `git push -u origin results`: never forced, never interactive
(`GIT_TERMINAL_PROMPT=0`, ssh `BatchMode=yes`), two-minute timeout. A
rejected push is reported and left alone. Git failures never fail the run.
