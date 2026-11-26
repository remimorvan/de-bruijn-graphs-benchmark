# Benchmark internals

Read before changing `benchmark_test.py`, `benchmark_full.py`,
`benchmark_g5k.oar` or the modules below. The user-facing summary is
`docs/benchmark.md`; this file holds what it leaves out.

## Modules

| module | holds |
|---|---|
| `benchmark_test.py` | test mode: CLI, interactive selection or `--config` |
| `benchmark_full.py` | full mode: CLI, start-up checks, local root, warm-up |
| `utils/run.py` | the run shared by both: checks, `environment.log`, the graph loop with its `GraphHooks`, how it ends |
| `utils/run_state.py` | fixed paths (`CODE_DIR`, `QUERIESDIR`, `RESULTS_DIR`), `Timeouts`, and `STATE`, the run's mutable state |
| `utils/engines.py` | engine names, files, commands, Neo4j memory settings |
| `utils/query_specs.py` | `.params` parsing, query discovery, combos |
| `utils/execution.py` | `execute`, each engine's run, hashing, warm-up, eviction, Neo4j's, Virtuoso's and QLever's servers (a `ServerKind` each, Docker's container included; the block's one in `STATE.server`), `run_engine_block` |
| `utils/recording.py` | `Row`, `errors.log`, `query/`, sections and `mismatches.log`, the CSVs |
| `utils/diameter.py` | `databases.csv`'s diameter estimate, run in `tools/scipy-venv` |
| `utils/results_git.py` | results worktree, commit, push, interrupted runs |
| `utils/console.py` | colours, formatting, progress line, menus |
| `utils/config.py` | the TOML config file |
| `utils/full_pipeline.py` | full mode's checks, `LocalRoot`, export stages, `FullHooks` |
| `utils/environment.py` | `environment.log` and `pip.log` |
| `utils/graph_backend.py` | the `.py` queries' graph, per `GRAPH_BACKEND` (see `.agents/queries.md`) |

Every module reads the run's settings and accumulated state from
`run_state.STATE` (`STATE.timeouts`, `STATE.rows`, …), set by `run.run()`;
never copy one of its fields into a module-level name.

## Directories

`queries/` and the results worktree are resolved from the code worktree
(`run_state.CODE_DIR`), never the working directory, so a run reads and
writes the same places wherever it is launched. The exports are read from
`$DBG_DBS_DIR` (default `dbs/`, read once into `STATE.db_dir`) and the
vizitig graphs from `$VIZITIG_DIR` (default `~/.vizitig`); full mode sets
both. `--results-dir DIR` (resolved against the cwd, created if missing)
moves only one run's output. A leftover positional argument is rejected,
not ignored; with `--config`, every positional argument is a graph name (a
stray `timeout_min` fails as an unknown graph). With `--config`, the
measuring flags (`--repeat`, `--no-evict`) are rejected too: a
run is described by its file and the graphs on its command line, which
`run()` notes as a `# graphs: …` first line of the run's `config.toml` (a
`graphs = …` line would make the copy a config `load_config` refuses).
A run's `config.toml` from before 2026-10-25 has a `faster = false` line,
which `load_config` now refuses: delete it to rerun that config.

## Loop order

graph → engine (`ALL_ENGINES` order, fixed) → class → combo → query file
(`run_engine_block`). No other engine runs inside an engine's block. Each
graph's combos are computed once, so every engine runs the same ones in the
same order.
`print_section` runs only after the graph's last engine block, from the rows
collected per (class, combo). An interrupt mid-graph prints nothing for that
graph; its rows still reach the CSVs. Around each graph, `run.run()` calls
the `GraphHooks` (nothing in test mode; full mode's `FullHooks`):
`before_graph` (may skip the graph), then `after_graph` in a `finally`, then
rewrites `time.csv`/`result.csv`/`databases.csv` (and `export.csv`). An engine with no query to run on the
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

## Timeouts

`STATE.timeouts` (`run_state.Timeouts`) holds the run's: `default_s`
(`timeout_min`, or test mode's positional argument, which sets no other) and
`by_class` (`class_timeout_min`: a class's timeout, or its groups'; a group
it does not list gets `default_s`), restricted by `run()` to the selected
classes, so that `environment.log` and Neo4j's backstop ignore the others. Before each combo, `run_engine_block`
sets `STATE.group`, the combo's `.params` group (`combo_groups`, computed
once per graph in `run.py`), and `STATE.timeout_s`, its timeout; the
query's timeout is the same on every engine. `execute()`, the Neo4j
client's `--timeout` and the Virtuoso container read `STATE.timeout_s`;
`emit()` copies both into the `Row`. Nothing outside an engine block reads
`STATE.timeout_s`: Neo4j's server takes the largest timeout
(`Timeouts.max_s()`). Before anything runs, a class of `class_timeout_min`
missing from `queries/`, or a group missing from its `.params`, stops both
entry points (`timeout_problems`), and so does a parameter instance that
rows of two groups give (`run.py`).

`execute()` records `TIMEOUT` for any run measured longer than
`STATE.timeout_s`, one that ended by itself within the last `POLL_S` of
polling included, so `time.csv` never holds a time above its row's timeout
(except under `--docker`: `run_virtuoso_docker` does not go through
`execute()`). A timed-out query's whole process group gets SIGTERM, then
SIGKILL for whatever of it is left after `KILL_GRACE_S` (2 s), children
included (`stop_group`, shared with full mode's steps and `build_g5k.py`).

## Engines

TigerGraph was removed on 2026-11-10: its licence forbids benchmarks
(`docs/notes/tigergraph-integration.md`).

- `.sql` runs as `sqlite3 -readonly dbs/<graph>.sqlite`,
  `duckdb-2.0 -no-agent -readonly dbs/<graph>.duckdb` (`duckdb20`) and
  `duckdb-1.5 -readonly dbs/<graph>.duckdb` (`duckdb15`; which DuckDB files
  each runs: `.agents/queries.md`), so a query that writes gets `ERROR`
  instead of altering the database every export derives from. `CREATE TEMP TABLE`
  still works. DuckDB 2.0's CLI enters an agent mode when `CLAUDECODE` or
  `AI_AGENT` is set and stdout is not a terminal: `.mode csv` still sets the
  output, but errors are printed as JSON, which `ENGINE_FAILURES` would not
  match (2026-10-25), hence `-no-agent`. The two DuckDB engines have a block
  each, so each starts cold through eviction; without it, `duckdb20` starts on
  the file `duckdb15`, run just before, left cached. Full mode exports
  `.duckdb` before the first and deletes it after the last (`ENGINE_STAGE`).
- `.duckpgq.sql` runs on `duckpgq`: the same `duckdb-2.0 -no-agent -readonly`
  on `dbs/<graph>.duckpgq`, with `-cmd` loading the extension by name from
  `tools/duckpgq-<version>` and switching on its parser (`DUCKPGQ_LOAD`), the
  resource cap's `-cmd` after it, and the same CSV prefix. Its timed span is
  `duckdb20`'s plus the extension's load (DuckDB checks its signature on each
  load); its queries' temporary tables and CSRs are built inside the timed
  query. `warm_up()` stops the run unless the installed binary matches
  `install/duckpgq.sha256` and loads as the pinned version, and warms it.
  The memory its CSR functions allocate is outside `memory_limit`; only the
  cgroup bounds it. Full mode's `duckpgq` stage reads the `.duckdb`, which
  `_needed()` therefore keeps until that stage has run; `selected_stages()`
  follows `stage_closure()` so that a `duckpgq`-only run still exports it.
- `.cypher` runs as `lbug -r -m csv -s -b dbs/<graph>.lbug`, the script
  starting with `CALL threads=<n>;` (`cap_prefix`: at most 8 and the usable
  CPUs, with or without the cap; see the cap's LadybugDB item). Kùzu, disabled
  since 2026-10-12, ran the same files on `dbs/<graph>.kuzu`: Kùzu 0.11.3
  and LadybugDB 0.21.0 each reject the other's database (`KUZU` storage
  version 39, `LBUG` version 47). Both CLIs:
  - print a failed query's `Error: …` to stdout and exit 0, so an `ok` run
    whose stdout has a line starting `Error:` is recorded as `ERROR`, with
    that stdout in `errors.log`;
  - print a header line before every result, even an empty one, and have no
    flag to turn it off: the first line is dropped before hashing, so a
    `.cypher` file must hold exactly one statement;
  - print nothing for a file with no statement, which is recorded as
    `ERROR` too.

  For a class whose `.params` has `:MAXDEPTH`, the runner puts
  `CALL var_length_extend_max_depth=<value>;` before the query text, inside
  the timed process (well under a millisecond). The CALL prints an empty
  line before the header, which `summarize()` drops with the other blank
  lines. `query/` records the query file's text, without the CALL. Before
  a graph's engine blocks, untimed, `check_maxdepth()` compares each value
  with 2 × COUNT(nodes) of the graph's `.sqlite`: a difference, or a missing
  `.sqlite`, is printed in red and written to `errors.log` (`MAXDEPTH`).
- `.py` runs as `venv/bin/python <query.py> <graph> <params…>`, with the code
  worktree on `PYTHONPATH` and `DBG_DBS_DIR` set to the run's `dbs/`. The two
  `.py` engines run the same script; the `GRAPH_BACKEND` env var makes
  `utils/graph_backend.py` read `dbs/<graph>_signed.sqlite` through
  `utils.vzgraph.SignedSqliteGraph` (`nx_sqlite_signed`: on disk;
  `nx_sqlite_signed_ram`: its `to_networkx()`, without the query's `drop`).
  Since 2026-11-10 that copy runs with the cyclic GC off (its previous state
  restored after), then, on success, `gc.freeze()` moves every object alive at
  that point, the copy included, out of every later cyclic collection (query
  and exit; reference counting still frees objects). It fills `_succ` (aliased
  as `_adj`), `_pred` and `_node` directly instead of
  `add_nodes_from`/`add_edges_from`, so it relies on networkx 2.8's internal
  layout; 3.x is not checked. The on-disk `nx_sqlite_signed` keeps the default
  GC settings: it builds no large graph. On chr01 (laptop, warm, one run, same hashes): tips
  83 -> 20 s, simple_bubbles 97 -> 31 s, reachability short 174 -> 30 s; on
  covid 2048 the copy is unchanged (10 s, reading colours). `_ram` times
  from before are not comparable.
  The NetworkDisk engines (`networkdisk_signed`, `networkdisk_signed_ram`,
  on `<graph>_signed_data.graphdb`) are disabled (2026-10-15).
  Since that date the `nx_sqlite_signed*` engines read a plain SQLite file
  (int edges and node tables, no JSON) instead of the networkdisk file: their
  times are not comparable with runs from before. Outputs are unchanged
  (checked on `covid_000250g_k31_f1`).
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
  graph's neo4j block (`block_server()` in `utils/execution.py`), untimed, and is
  restarted before each query but the first (`restart_server()`):
  started on a free local port, read-only, without auth, with the GDS plugin
  (`server.directories.plugins` = `tools/gds`, `gds.*` unrestricted), heap and page cache
  `STATE.neo4j_memory`: computed once per run, before the run directory
  exists and only if `neo4j` is selected, by `neo4j-admin server
  memory-recommendation --memory=<available RAM>` (MemAvailable on Linux;
  free + inactive + speculative pages on macOS, which is far below the
  total: ~3 GB of 16 on the laptop, 2026-10-21). Its rule: the heap is at most 31g (compressed
  pointers); the page cache gets the rest minus an OS reserve (4 GB of 16,
  12 of 96, 27 of 768), whatever the store's size. A failure stops the
  run. `dbms.memory.transaction.total.max` is left at Neo4j's default, 70% of the heap (memory Neo4j tracks for all running
  transactions, mostly heap: a ceiling within the heap, not an extra pool; 7/8 until 2026-10-21),
  except for `_gds` files (query name ending in `_gds`; since 2026-11-19, user
  decision): their server gets `STATE.neo4j_gds_memory` (`gds_memory()`), the
  same total split as heap min(31g, 90%), page cache the rest, and
  transactions 90% of that heap; under the cap 31744m / 21556m / 28569m
  instead of 24600m / 28700m / 70%. GDS's System Requirements page (2.13)
  recommends a heap of ~90% of the RAM for analytical work but "a higher page
  cache" for Cypher projections, which both `_gds` files use; 31g keeps the
  JVM's compressed pointers. `run_engine_block` sets the server's memory before
  each query (`set_neo4j_memory`) and restarts it, untimed, also before a
  block's first query when that changes it; a server that failed to start or
  restart is tried again at the next change of memory, not before (`is_gds_query`,
  `GDS_QUERY_SUFFIX` in `utils/neo4j_server.py`). A stated difference within Neo4j,
  in `environment.log`'s neo4j line (before, barley `_gds` died of a Java heap
  `OutOfMemoryError` building its projection, on the 24.6g heap; on wheat 2D
  (grvingt, 2026-11-19), where the heap was not exhausted, `_gds` reachability
  is unchanged: 1.86–2.0 ks against 2.0 ks);
  `-XX:+ExitOnOutOfMemoryError` (a Java OOM ends the server rather than
  leaving it half alive: the client then only sees a dropped connection, so
  a failed run whose server died with `OutOfMemoryError` in its log is
  recorded as `OOM`; `prepare_server()` restarts it before the next run),
  `db.transaction.timeout` = the run's largest timeout + `NEO4J_TIMEOUT_MARGIN_S`, a backstop
  only: the benchmark kills the client at the query's timeout, and the server ends a
  transaction within a second of its client's connection dropping (checked
  2026-10-02). Its configuration, logs and run files are in the scratch directory.
  Before each run, untimed (`prepare_server()`, then `_neo4j_ready()`): restart the server if it
  died (its log tail in `errors.log`), terminate leftover user transactions
  (`SHOW TRANSACTIONS … TERMINATE TRANSACTIONS`) and wait until none is left,
  drop every GDS projection (`GDS_DROP_ALL`: a killed `_gds` query leaves its
  projection, virtual nodes included; failing here, e.g. without GDS,
  makes the run `ERROR`), `CALL db.clearQueryCaches()`. A `_gds` query's
  time covers building its projection, which it drops itself. Eviction runs after the server is (re)started (its
  start reads part of the store); Neo4j's own page cache then still holds
  what the start read. A server that does not start (missing `tools/`, a database
  locked by another server, e.g. a `utils/neo4j_shell.sh` session on the same
  graph) is logged once in `errors.log` (`NEO4J SERVER`), and the block's
  queries are `ERROR`; a missing `dbs/<graph>.neo4j/` starts no server.
  Neo4j's memory and transaction-timeout errors map to `OOM` and `TIMEOUT`
  (`ENGINE_FAILURES`). Stopping waits for the clean shutdown (~10 s), then
  kills the process group; a second Ctrl-C meanwhile kills it at once.
  SIGKILL of the benchmark leaves the server running (its own session); a run refuses to start while such servers exist (`orphaned_servers()`: a launcher run from `tools/` whose parent is not a Python process), since they hold memory and would shrink the Neo4j sizing, and prints the command that stops them.
- `.virtuoso.sparql` runs as `tools/virtuoso/bin/isql 127.0.0.1:<port> dba
  dba BANNER=OFF VERBOSE=OFF PROMPT=OFF ECHO=OFF ERRORS=STDOUT`, the query on
  stdin (`exec="…"` would turn `+` into a space), with `LD_LIBRARY_PATH` set
  to `tools/virtuoso/lib-ncurses5` on Linux rather than through the
  `isql-vt` wrapper, so no shell is timed. The time covers the client
  process, from its start to its exit. With these options isql prints only
  the rows, columns separated by blanks, which `virtuoso_line_to_csv_row()`
  turns into CSV. A failed query exits 0 with `*** Error` in stdout (isql's
  own parse errors: `ERROR: `), so a run whose stdout has either is
  recorded as `ERROR`, with that stdout in `errors.log`; a failed connection
  exits 3.
- `virtuoso`'s server (`utils/virtuoso_server.py`, like Neo4j's) runs for the
  graph's block (`block_server()`), untimed, restarted before each query
  but the first (`restart_server()`): `virtuoso-t +foreground` on a
  free `127.0.0.1` port, its database `dbs/<graph>.virtuoso/` (lock and
  transaction file there; a stale lock of a killed server is reclaimed by
  Virtuoso itself), its `virtuoso.ini`, log and temporary database in the
  scratch directory, no HTTP server, `CheckpointInterval = 0` and
  `+no-checkpoint`: Virtuoso has no read-only mode, but so a run leaves the
  export byte-identical (checked 2026-10-23; a startup checkpoint rewrote
  it). Sized once
  per run from the available RAM (`memory_for()`), after OpenLink's RDF
  performance tuning page (user decision, 2026-11-04, replacing buffers ½ /
  MaxQueryMem ¼ of 2026-10-23): NumberOfBuffers by its formula,
  `(Free Memory * 0.66)/8000` (its table: 5 450 000 for 64 GB), which with
  8 KiB buffers is 0.676 of the RAM; MaxDirtyBuffers ¾ of those (the page);
  MaxQueryMem 0.16 (at least the default 2 GB) and `tn_max_memory` 0.25
  (user decision, 2026-11-13, was 0.16: its 11 GB stopped reachability on
  chr21 and covid; at least 1 GB, the default being 10⁹ bytes), so the three
  sum to more than the RAM above ~13 GB available (the floors overcommit smaller machines),
  more than the other servers get (QLever's `-m` ⅔, Neo4j's heap and page
  cache ~0.8: a stated difference);
  ThreadsPerQuery the CPU count. `AsyncQueueMaxThreads` (the pool those
  threads come from; 10 in the shipped ini) is left unset: unset, it read
  back 64 on grvingt (`sys_stat('aq_max_threads')`), and setting it to 32 or
  48 changed nothing, `tips` and `simple_bubbles` running on one CPU
  throughout (human chr01, warm, pinned to node 0, job 7047670,
  2026-11-18). The page
  also says "the Virtuoso process" should use "2/3 to 3/5 of system RAM",
  which its own buffer table already exceeds; that sentence is set aside.
  Fallback, if the cgroup ever kills Virtuoso: buffers 0.66 × ⅔ ≈ 0.44 and
  MaxQueryMem and `tn_max_memory` ≈ 0.11 each, ⅔ in all (user decision,
  2026-11-04; set aside on 2026-11-13, when the cgroup killed barley's load:
  the queries' sizing stays, and the export's buffers are by 0.4 in the
  formula, about 0.43 of the RAM, `EXPORT_BUFFER_SHARE`, query and transitive
  memory unchanged, user decision 2026-11-16). `tn_max_memory` is `OPTION (TRANSITIVE …)`'s temporary memory
  (1 GB by default, which made the long chr21 reachability pair `OOM` on
  2026-11-04), set by `select __dbf_set('tn_max_memory', …)` once the server
  answers, at each start (no ini key sets it; it lasts until the server
  stops). It comes on top of MaxQueryMem (checked 2026-11-04 on the Mac:
  with MaxQueryMem 256M, a path enumeration grew the server by 1.4 GB).
  Buffers only fill up to the database's size. On grvingt under the 64 GiB
  cap (2026-11-04, transitive memory then ⅔), a path enumeration on a tiny
  graph stopped at Virtuoso's own limit (45.8 GB), no OOM kill, with the
  server at 60.9 GB RSS (17 GB before the query) and the cgroup peaking at
  59.7 GiB; with the sizing above, it stopped at 11.0 GB, no OOM kill, the
  server at 33.6 GB RSS (23 GB before the query, buffers nearly empty) and
  the cgroup peaking at 33.0 GiB. Untested: buffers full (an export over
  ~46 GB). A killed isql leaves its query running on the server (760% CPU,
  checked 2026-10-23), so a `TIMEOUT` marks the server stale and
  `prepare_server()` restarts it (~3 s on covid 256) before the next
  run, as it does a dead one. Virtuoso has no call clearing its compiled
  queries or buffers (`DB.DBA.SPARQL.CLEAR_CACHE()` is not one: a syntax
  error, which the Docker path's isql exits 0 on), so repetitions reuse
  both (user decision, 2026-10-23). A server killed by SIGKILL during a run
  makes it `OOM`. SIGTERM shuts it down in ~0.2 s. Orphaned servers block a
  run's start, as for Neo4j (`virtuoso_server.orphaned_servers()`).
- `benchmark_test.py --docker` keeps the earlier Docker path
  (`utils/virtuoso_docker.py`, `VIRTUOSO_CONTAINER`, `run_virtuoso_docker()`):
  `docker exec … isql exec="…"` on the container
  `create_virtuoso_containers.py` made on `dbs/virtuoso_dbs/<graph>/`. Its
  times are not comparable: on macOS the server runs in Docker's VM, whose
  page cache `purge` does not empty; `docker exec` is timed; a timeout
  kills the client only.
- `.qlever.sparql` runs as `curl -sS --fail-with-body` on the block's QLever
  server, the query on stdin, unchanged (`--data-urlencode query@-`), CSV
  accepted; the time covers the curl process (the `qlever query` client cost
  ~0.29 s more per query, and joined the query's lines). An HTTP error makes
  curl exit 22: `ERROR` with QLever's JSON answer in `errors.log`, `OOM` for
  its memory limit ("Tried to allocate …", user decision, 2026-11-02).
- `qlever`'s server (`utils/qlever_server.py`, like Virtuoso's): `qlever-server`
  run directly (not qlever-control's `qlever start`), untimed, restarted
  before each query but the first, on a free `127.0.0.1` port with a fresh
  access token, its log in the scratch directory, the metrics and
  resource-usage logs off, so the export is left untouched. Its memory limit
  `-m` (query processing and cache) is ⅔ of the RAM available at the run's
  start, at least 2 GB (user decisions, 2026-11-04: the index's pages, curl
  and the driver come on top), sized once per run like Virtuoso's; the other options are qlever-control's defaults (`-c 2G -e 1G
  -k 200`; `-j 8` is the number of simultaneous queries, QLever has no
  per-query thread setting). Each query carries
  `timeout=<query's timeout + 60>s` (over the server's 3600 s default only
  with the token). A killed client leaves its query running (100% CPU,
  checked 2026-11-02), so a `TIMEOUT` marks the server stale and it is
  restarted before the next run. The query cache is cleared before each run
  (`cmd=clear-cache-complete`). Orphaned servers block a run's start
  (`qlever_server.orphaned_servers()`: a `qlever-server` whose parent is not
  a Python process).

- `.dl` runs on `souffle` (`run_souffle()`), each repetition in a fresh
  `souffle.*` directory of the run's scratch directory (`mkdtemp`), removed
  after it. Not named after the parameters, unlike the raw output's
  directory: `souffle-compile.py` runs the C++ compiler through `/bin/sh`
  with the paths unquoted, so a `'`, `(` or space in a path breaks the
  compilation (2026-11-19). The paths of the run directory and of `tools/`
  must not hold one either. The query, placeholders
  substituted (`'x'` becomes `"x"`, `souffle_value()`), is compiled by
  `tools/souffle/bin/souffle -j <usable CPUs> -I queries/ -o program q.dl` (Soufflé, its
  preprocessor, then `souffle-compile.py` and the C++ compiler at `-O3`: one
  timed process group), then `program -F dbs/<graph>.souffle -D out -j <usable
  CPUs>` runs (a second timed process). `souffle` must be started by that path:
  it looks for `souffle-compile.py` beside the path it was started as, links not
  followed. The query's timeout covers both: compilation gets it all,
  execution what compilation left (`execute(timeout_s=…)`), so `time.csv`
  never exceeds it. `out/result.csv` (tab-separated) is moved to the raw
  path and re-encoded as CSV for hashing; a missing one is `ERROR`. A
  compile failure is `ERROR` with Soufflé's stdout and stderr (it prints
  some errors on stdout). `Row.compile_ms` is set once compilation succeeded,
  `Row.exec_ms` once execution did; the time is their sum (each rounded to
  the ms first), and `time.csv`'s last two columns hold them. Every
  repetition recompiles (user decision, 2026-11-12). `-j` is
  `souffle_threads()`: `resource_cap.usable_cpus()`, the cap's threads under
  the cap, but 1 in `benchmark_test.py` (`STATE.souffle_threads`, user
  decision 2026-11-20, for the Apple M crashes below), given to
  both: without `-j` at compile time Soufflé generates sequential code
  (no `pfor`), and the program's own `-j` then does nothing (checked
  2026-11-12 on `tips.dl`). No memory
  setting. Soufflé loads only the input relations a program uses (checked
  2026-11-12: a program reading `edges` reads no other `.facts`). Warm-up
  compiles and runs a one-rule program in a temporary directory, so the
  compiler and Soufflé's headers are read before the first timed compile;
  compiling even that takes ~3.7 s on the laptop (the headers).
  `environment.log` gives the version, `-j`, the compiler, its flags and the
  preprocessor (`mcpp` if on `PATH`, else `gcc -E`, Soufflé's own order).

- `.dl` also runs on `souffle_interpreted` (user decision, 2026-11-20), its
  own engine block after `souffle`'s, on the same `dbs/<graph>.souffle/`
  export (in full mode, made once and deleted after the last of the two
  blocks). Same `run_souffle()`, scratch directory, substitution and output
  handling, but each repetition is one timed process,
  `tools/souffle/bin/souffle -F dbs/<graph>.souffle -D out -j <usable CPUs> -I queries/ q.dl`
  (parsing, interpretation and output), under the whole timeout. Its
  `time.csv` compile and execution columns are empty, so the plot draws no
  compile marker for it. A failure is `ERROR` with Soufflé's stdout and
  stderr. `-j` works in the interpreter (292 % CPU at `-j 8` on
  `simple_bubbles`, covid 2048, 2026-11-20). Warm-up interprets the same
  one-rule program. `environment.log`'s `souffle_interpreted` line gives its `-j`;
  the `souffle` version line covers both engines (one binary).

- Sporadic Soufflé segfaults on the Apple M laptop (2026-11-20), both engines:
  "Segmentation violation signal in rule: reach(u,s,l1) :- reach(u,s,l1),
  reach(u,s,l2), l2 < l1", the subsumption rule of
  `reachability_between_annotations.dl` (then `_oneway.dl`), recorded as `ERROR` (4 of
  192 experiments on covid 256/2048, never twice in a row). Rerunning
  the covid 2048 instance ['Gene(gene-GU280_gp04)','Gene(gene-GU280_gp10)','None']
  interpreted: 4 of 40 runs crash at `-j 8`, 0 of 40 at `-j 1`, same output.
  Matches upstream souffle-lang/souffle#2476 (open): sporadic crashes with
  multi-threading on Apple M (ARM) only, suspected in Soufflé's lock-free
  structures or LLVM's libomp, "should never happen" single-threaded or on
  Intel, per a maintainer. Hence `-j 1` in `benchmark_test.py` (user
  decision); on the laptop, Soufflé is then single-threaded while the other
  engines are not. Not seen on Intel: the same instance on gros-1 (Xeon Gold
  5220, oar 7062486, 2026-11-20), 100 interpreted and 100 compiled runs at
  `-j 36`, no crash, every output equal to the laptop's.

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
697 ms second), hence a restart before each class (user decision), with
eviction per class for every engine so that the classes start alike. Since
2026-11-07 both happen before each query, a file with one `.params` row
(user decision): within a class, every row after the first and every
second file of a row (`_dijkstra`, Neo4j's `_gds`/`_all`) used to start
warm. It costs one server restart per query instead of per class (e.g. 6
instead of 1 for reachability on Neo4j).

## Cache eviction

Before each query of an engine block (`run_engine_block`), untimed,
`evict()` requests dropping the engine's data from the OS page cache.
CLI engines start each repetition in a fresh process; server engines
restart before each query. Startup can populate internal server memory
that fadvise does not clear: do not claim uniformly cold data across
engines. Later repetitions retain OS/server caches; their median is not
a controlled warm-up protocol either. The
method is chosen once, in `choose_eviction()`, before the run directory
exists, and recorded as `cache eviction` in `environment.log`:

- Linux: `posix_fadvise(DONTNEED)` on every file of `engine_data_files()`
  (`dbs/<graph>.<ext>`, or `dbs/<graph>_signed.sqlite` for the `.py`
  engines, plus `-wal`/`-shm`/`.wal` siblings; directories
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
one. A query not run (its export failed) has one row with `repetition`
blank (`None`). So has each parameter instance of a class a selected engine
has no file for (`record_not_run()`, after the graph's engine blocks, also for
an engine with no other query): `NOT_EXPRESSIBLE` if the class's `.params`
names the engine on its `# <not_expressible>` line, else `NOT_IMPLEMENTED`
(`STATE.not_run`, from every file of the class, not just those selected, and
checked up front: an unknown engine there, or one with a file, stops the run).
These rows have no hash and are not experiments: `query_outcomes()` skips
them, and the console shows them dimmed, last. The console
groups a section's rows by (query, engine) in `QueryRuns`: a failure shows
as `TIMEOUT (repetition 3/5)`, ranked like any failure; otherwise the median,
plus Q1/Q3 from `QUARTILES_FROM` runs (`statistics.quantiles`, inclusive
method), ranked by the median.
All the section's hashes are compared together, so runs of one engine that
disagree (`⚠ VARIES`) are a mismatch too, logged run by run in
`mismatches.log`. Experiment counts (console, `environment.log`) count
queries, not runs (`query_outcomes`).

A class's `# <symmetric> :A :B` line (`read_symmetric`) adds, for each
`.params` tuple, the tuple with the values of `:A` and `:B` swapped
(`combo_swaps`; not when it is already a row's tuple, e.g. `:A` = `:B`), in
the same group (`combo_groups`). Each is an instance of its own, cold, with
its own section. `STATE.swaps` holds a graph's swaps, `STATE.swap_of` the
running one's original, and `Row.swap_of` that original's label, written to
the `swap of` column of `time.csv` and `result.csv`. After a graph's
sections, `check_orientations` compares, per query and engine, the row counts
of each swapped instance and its original (both with an output; hashes are
not compared, as an orientation may name its rows differently): each
difference is printed in red and logged in `mismatches.log`, and the run ends
with their count.

## RAM and disk limits

Disk is unbounded. RAM and CPUs are unbounded too, except under full mode's
resource cap (below). Without it, Neo4j and Virtuoso alone are given explicit sizes, chosen
to use the RAM available at the run's start (see Engines); the other engines
use what they take. RAM and disk are not measured either (user decision,
2026-10-23; since 2026-10-26, export steps' peak RSS is measured, see Full mode): `time.csv`'s `max ram (MB)` and `max disk (MB)` columns, peaks
sampled during each run (RSS of the process-group leader, free-space drop of
the run and temp directories), are only in runs up to that date. Should caps
come back: not with `RLIMIT_AS`, which counts virtual address space, and
DuckDB's large mmap reservations would then fail as false OOMs.

### Resource cap

With `[full] memory_gib` and `threads` (user decision, 2026-10-26: 64 GiB and
32 threads, "a good personal computer in a few years"; never for builds, so
`source = "build"` refuses them), `benchmark_full.py`, after its start-up
checks (the whole-node check included, on the uncapped process) and before
the local root, narrows its OAR job's own memory and cpuset cgroups
(`utils/resource_cap.py`), which hold it and so everything after (copy,
exports, servers, queries, warm-up):

- Nancy's nodes (Debian 13, kernel 6.12; checked on grvingt, 2026-10-27) run
  cgroup v1, and OAR's job cgroups belong to `oar`: writing into them needs
  root, hence `sudo-g5k` (the node is then redeployed after the job). v2 is
  refused.
- Not child cgroups: in v1 a cgroup's `tasks` lists only its direct members,
  so OAR's end-of-job cleanup, which finds the job's processes in its
  cgroups, would likely miss them and fail to remove the job's cgroup (from a
  code review, not seen; user decision, 2026-10-27). Nothing is undone at
  the end: the job's end removes the cgroups. Anything else in the job (an
  `oarsh` session) is capped too.
- memory: `memory.limit_in_bytes`, then `memory.memsw.limit_in_bytes` (no
  swap), at `memory_gib` GiB, refused if the job's limit is lower. The limit
  counts the page cache, which the kernel reclaims within it, and what the
  process held before the cap, being in the same cgroup.
- cpuset: `threads` CPUs made of whole cores (all SMT siblings), filled NUMA
  node by node from node 0, `cpuset.mems` the nodes used, so the memory
  usable is also that of those nodes (about half the node's per socket on
  granite in NPS1; to check); the process's affinity is checked to be that set.
- Any failure while setting up stops the run before anything is made (the
  cgroups may stay partly narrowed until the job ends).

The cap holds the engines; their own sizing follows it, as their defaults
would on such a machine, through environment variables set by `apply_cap`
(`DBG_DUCKDB_SETTINGS`, `DBG_LBUG_BUFFER_MB`, `DBG_LBUG_EXPORT_BUFFER_MB`,
`DBG_LBUG_THREADS`, `DBG_LBUG_EXPORT_THREADS`), read by
queries, export scripts and `environment.log`'s probes alike:

- DuckDB: `-cmd "SET memory_limit='<70%>MiB'; SET threads=<threads>;"`
  (`utils/engines.py`'s `cap_args`, and the `duckdb-1.5` calls of
  `export_csv.sh`, `export_parquet.sh`, `export_neo4j.sh`). The colour lists of
  `export_pg.sh` and `export_neo4j.sh` are written by SQLite since 2026-11-24
  (`.agents/export.md`), on one thread and with no limit but the cgroup's
  (~6 MB), so those exports' times are not comparable with earlier runs'. Its default
  `threads` counts every CPU of the node, not the cpuset; `-cmd` prints nothing.
  80% (its default) until 2026-11-19, then 70% (user decision): its queries
  spill to its temporary directory, unlike LadybugDB's, but its limit does not
  bound the whole process (25% over it on the laptop), and DuckPGQ was killed
  by the kernel on human chr21 and chr01 `simple_bubbles` (grappe, where one
  NUMA node's ~46 GB was the real limit). 70% of 64 GiB is 44.8 GiB.
- LadybugDB: `-d <⅔ in MiB>` (below its default buffer pool ratio, 80%: its
  allocations outside the pool and the page cache come on top, and a 32 GiB
  pool in a 48 GiB cgroup was OOM-killed importing `HasColour`, Charles
  Paperman's `report_config` branch, 2026-10-27; user decision, 2026-11-04)
  and `CALL threads=<min(threads, 8)>;` before the script (`cap_prefix`,
  `LBUG_QUERY_THREADS`; since 2026-11-19, user decision, and also without
  the cap, `min(usable CPUs, 8)`: see "LadybugDB: threads" below; a stated
  difference), inside the
  timed process like the MAXDEPTH call (one blank line before the header,
  dropped); `export_pg.sh` too, but with `-d <½ in MiB>`
  (`DBG_LBUG_EXPORT_BUFFER_MB`, `LBUG_EXPORT_MEMORY_SHARE`, falling back to
  the queries' pool when unset; user decision, 2026-11-16: at ⅔, covid
  32768's and barley's exports were killed by the cgroup, 2026-11-11/12).
  ½ does not fit them either: covid 32768 fails with `MEMLIMIT` after 90 s
  (pool full, 50 GB peak RSS; oar 7036338) and the cgroup killed barley's
  after 27 min (65 GB; oar 7036339); kept anyway (user decision,
  2026-11-17), and all `<threads>` (`DBG_LBUG_EXPORT_THREADS`; its speed at
  8 is unmeasured). `query/` keeps the query file's text. Queries keep `-r`:
  LadybugDB spills only during `COPY FROM` (its docs; a 16 MB pool fails alike
  with and without `-r`), and a read-write open rewrites the database file,
  even for `RETURN 1` (0.22.0, checked 2026-11-04; user decision).
- Neo4j, Virtuoso and QLever: `resource_cap.available_memory_mb()` is the
  smaller of MemAvailable and what the memory cgroup's limit leaves (its usage
  less its file pages), read once per run for the three servers, so they are
  sized for the cap, for queries and for exports;
  Virtuoso's `ThreadsPerQuery` and environment.log count the affinity mask
  (`usable_cpus()`), as the JVM already does. `neo4j-admin import` keeps
  its default, 90% of the memory left beside its heap: a fixed size would not
  leave room for the heap. That relies on its JVM seeing the cgroup's limit
  (to check in the import's log on Grid'5000).
- sqlite3, the `.py` engines and `export_sqlite.py` are single-threaded.

`oom_kills()` (now in `utils/resource_cap.py`) reads the process's own
memory cgroup, so under the cap it counts the cap's. A Neo4j server that dies
after that counter moved (since its start) makes the run `OOM`, and one
dying of a Java `OutOfMemoryError` `MEMLIMIT` (`died_of_oom`): the cgroup's OOM killer
SIGKILLs the JVM, which then logs nothing. Kwollect's agent runs outside the cap. Times measured under
it are not comparable with grappe runs (earlier full runs, uncapped).
Checked on the laptop (2026-10-27, covid 256, sqlite3/DuckDB/LadybugDB): the
cap's settings give the same hashes. Not yet checked on Grid'5000.

### LadybugDB: threads and `sparse_frontier_threshold`

Measured 2026-11-07 with LadybugDB 0.22.0 on `reachability_between_annotations`'
long pairs (human chr01; covid 2048), warm cache, medians of 3 runs, on the
laptop (8 cores, 16 GB) and grappe; grappe's results are in
`~/sparse-bench-results/7011511/` on Nancy. All runs of a graph gave the same hash.

- `sparse_frontier_threshold` (default 1000, never set by the benchmark): at
  1e9, 9.2× slower on chr01 (226 s against 24.7 s, twice the memory) and 2.2×
  on covid 2048 (435 s against 197 s), laptop. The default stays.
- `CALL threads=80` against 8: chr01 1.7× slower on the laptop (41 s against
  25 s) and 1.55× on grappe, 80 logical CPUs (282 s against 182 s); covid 2048
  unchanged on the laptop. Cause unknown; suspected: the per-round cost of the
  parallel recursive join when frontiers are small, or cross-socket contention.
  Sweep on grvingt-11 (job 7047675, 2026-11-18; one export, pinned to NUMA
  node 0 = 16 cores / 32 hardware threads, pool as under the cap, cold
  start, 3 runs; same outputs at every count): 8 threads is the fastest on
  every non-trivial chr01 reachability instance, 1.24–1.36× faster than 32
  (16 threads in between; 4 threads 8–10 % slower than 8); chr01 `simple_bubbles` warm
  37.1 s at 32, 19.1 at 16, 19.2 at 8, 26.9 at 4 (SMT siblings hurt);
  `tips` and queries under 3 s barely change (chr01 `tips` 1.2 s at 32,
  1.7 at 8). Queries run on at most 8 threads since 2026-11-19, with or
  without the cap (`cap_prefix`; user decision).
  Untested: one socket against two.
- At 8 threads grappe is 7.4× slower than the laptop on chr01 and at least 9×
  on covid 2048 (timeout at 30 min): most of grappe's LadybugDB time (chr01:
  321 s in oar6988755, 80 threads, cold) comes from the machine, not the
  thread count.

`MEMLIMIT` and `DISKFULL` are recorded when
the engine itself fails for lack of memory or disk (`MEMLIMIT`: the memory it
may use; since 2026-11-13, `OOM` before): an error whose message
matches `ENGINE_FAILURES` (LadybugDB's full buffer pool, QLever's
`Insufficient memory for merging`, DuckDB's
`Out of Memory Error`, SQLite's `out of memory` and `database or disk is
full`, Python's `MemoryError`, `No space left on device`, Neo4j's
`MemoryPoolOutOfMemoryError`/`OutOfMemoryError`, GDS's `Memory required to
run … exceeds available memory`, its refusal to start an algorithm whose
estimate exceeds the free heap: wheat's Yen's runs, 2026-10-25), and `TIMEOUT` for Neo4j's
`Neo.ClientError.Transaction.TransactionTimedOut…`; also `MEMLIMIT` for a
Neo4j run whose server died of a Java `OutOfMemoryError`. `OOM` is a process
killed by the kernel: a Neo4j server after the cgroup's OOM-kill counter
moved, a Virtuoso or QLever server killed by SIGKILL, and a query killed by
SIGKILL, unless it reported a full disk (`SIGKILLED`, as for exports; in both
modes). A server found killed after a `MEMLIMIT` message is `OOM` too.
Its message still goes to `errors.log`, under an `OOM`/`MEMLIMIT`/`DISKFULL` header, and so does
a note for a SIGKILL. Kùzu and LadybugDB keep their data in a buffer
pool fixed when the database opens (`-d`, not passed: about 80% of RAM);
a query that needs more pages while all are pinned fails with
`Buffer manager exception: Unable to allocate memory`. Only the Kùzu
message has been seen in a run (2026-10-01-19-53-17-UTC); Neo4j's were
checked on a server with a 10 MB transaction cap and a 1 s transaction
timeout (2026-10-02), and a server dying of a Java OOM on a 256 MB heap
without a cap (2026-10-21); the other patterns come from the engines' documented
messages.

## Output hashing

The timed subprocess writes straight to a scratch file in the scratch
directory (`STATE.scratch_dir`: `<run>/.scratch/` in test mode, so the disk
polling watches the run's filesystem; `<local root>/scratch/` in full mode,
since the run directory is then on NFS). After timing
stops, the output is read back, normalised to one CSV row per line, sorted by
each column's declared type (`int` columns numerically), and hashed.
SQL is re-run with `.headers off` / `.mode csv` (not `.mode quote`, which
would quote a VARCHAR integer differently from an `INT`); `.py` output is
re-encoded through Python's `csv`. Sorting happens here once, so queries need
no `ORDER BY`, which would otherwise be timed.

`result.csv` has exactly the rows of `time.csv`, same order, same six
leading columns. `sha256` covers the whole output.

## `query/`

`query/<class>/<params>/<file>` (no `<params>` level for a non-parametric
class). `.sql` and `.cypher` are stored substituted, keeping any engine
suffix; in runs before 2026-10-12, `<q>.kuzu.cypher` is the file both `kuzu`
and `lbug` ran.
A `.py` is a verbatim copy plus `<query>.py.cmd`, one per database.

## `environment.log`

Written before the first experiment, so it survives a killed run. Sections:
`run` (command line, the timeouts: `timeout`, the default, then one
`timeout <class>` or `timeout <class>.<group>` line per `class_timeout_min`
entry, flags including `--repeat` and the cache eviction
method, the selected graphs, classes and engines), `benchmark repo`,
`vizitig`, `engines`, `engine settings` (sqlite3 compile options; DuckDB
`memory_limit`/`threads`/`temp_directory`, read through one of the run's
`.duckdb` files since DuckDB derives the spill directory from the database;
LadybugDB `threads`/`timeout`/`var_length_extend_max_depth`,
read in-memory, the buffer pool size not being queryable; not `spill_to_disk`,
which only concerns `COPY FROM` and reads `True` even under `-r`;
Virtuoso's `virtuoso.ini` sizes, or `docker (<image>)` with `--docker`;
QLever's server options and query timeout margin),
`machine`, `storage`, `load` (AC/battery, load average), `databases` (each
graph's k and the size and build time of every file an engine reads). Every
probe falls back to `unavailable` and never aborts the run.
During the run, `[cache eviction failed]` may follow, one line per engine
block that may have started warm; then `[completed]` or `[interrupted]`.
In full mode the run section also gives the mode, local root, export stages
and whether the whole node was checked; `databases` is empty at the start,
and each graph appends `[databases: <graph>]` once its `.sqlite` is made,
then one line per export as it is made (reopening the section if needed), the first
`.duckdb` a `[duckdb settings]` section (the start's `engine settings` had
no `.duckdb` to read them through). A `[cache eviction failed]` section is
reopened after such a section.

The two repo sections list uncommitted changes path by path, untracked files
in full (`-uall`). Everything counts as dirty except `IGNORED_PATHS`
(`*.DS_Store`). This is a denylist on purpose: a missing entry costs one
spurious warning, whereas a missing allowlist entry would silently record an
irreproducible run as reproducible. Add a pattern only if nothing the
benchmark reads can match it.

## `databases.csv`

Each graph's row is counted once its engine blocks are over, or were
interrupted; in full mode, right after its export instead (its files are
then still in the page cache, and eviction before each query makes
the queries start cold anyway), and always before full mode deletes it: counting reads the `.sqlite`
file, so counting a graph before its blocks would warm the cache for its
first sqlite3 queries (with `--no-evict`, or no eviction method). The file
is rewritten after each graph; when the run ends (completed, interrupted
or crashed; not after a SIGKILL), the selected graphs not counted yet whose
`.sqlite` exists are counted too. The counts are `count(*)` of `nodes`,
`edges` (since 2026-10-26: each edge in both directions, as in the signed
graph), `color_names`, `colors` and `annotations`, and the summed length of
`nodes.sequence`, in `dbs/<graph>.sqlite` opened read-only (about 5 s
for the six graphs of 2026-10-01); the CSV size is the bytes of
`dbs/<graph>_csv/*.csv`, the signed graph's three files included since
2026-10-12 (larger than in earlier runs for the same graph). A graph whose counts fail
gets blank fields and a warning, never an abort.

`diameter (signed graph)` (since 2026-10-27, after the CSV size) estimates
the diameter of the signed graph, in edges: the largest finite directed
distance found by a 2-dSweep (Crescenzi et al. 2012: forward and backward
BFS from a start vertex r, then a backward BFS from the vertex the forward
one reached last, and a forward BFS from the one the backward one reached
last) from each of 4 start vertices with an out-edge (`SEEDS`), drawn with
`numpy`'s seed 0. It is a real distance, so a lower bound; on covid 256 it
is the exact diameter (3,098, against networkx's all-pairs BFS), and one
start vertex already gives it, whereas a single BFS from a random vertex
gives 236 to 2,678. The graph is read from `dbs/<graph>.sqlite`'s `edges`
(state `2 * node + (sign = -1)`, as in `export_signed_sqlite.py`), so the
page cache sees no other file than for the counts. `utils/diameter.py` runs
in its own process with `tools/scipy-venv`'s Python (`install/scipy.sh`):
`scipy.sparse.csgraph.breadth_first_order` is in C, whereas a level-by-level
BFS in numpy pays about 8 µs per level, so hours over the sweeps on a
chromosome whose diameter is in the millions. On a random graph of 40 M
edges, one BFS takes 1 s and building the two adjacency matrices about 25 s
each (the sort); its memory is about 5 int64 or float64 arrays of the edge
count, in that process, not the benchmark's. A failure (missing venv,
killed process, error, or more than an hour, `DIAMETER_TIMEOUT_S`) leaves
the field blank with a warning. A run that is
stopping (interrupted or crashed) leaves it blank for the graphs it counts
from then on (the graph whose block was cut, then the final counting), so
that an OAR job stopped near its walltime still writes its CSVs in time;
an estimate running when the run is interrupted is killed by
`subprocess.run`.
`plot_results/` reads this file, which is how a run's figures survive the
removal of its `dbs/`.

## End of a run

- Completed: a `[completed]` section with the duration and the tally of
  experiments that produced no output.
- Ctrl-C, SIGTERM, SIGHUP (a closed terminal: the console then goes to `/dev/null`, the default answer is taken, and a second SIGHUP, which a closing terminal sends, is ignored; not handled when inherited as ignored, as under `nohup`) or SIGUSR2 (OAR's checkpoint signal): an `[interrupted]` section, `time.csv`/`result.csv`
  still written (`mismatches.log` is lost), directory suffixed
  `_interrupted`. On a tty it asks: keep and commit (default), keep, or
  delete; without a tty, or on a second Ctrl-C or EOF, it takes the default.
  Under `--no-commit`/`--results-dir` the choice is keep or delete.
- An exception escaping the loop: suffix `_crash`, left uncommitted, nothing
  asked. A failing query is not a crash, and neither is an exception raised
  while running one (`run_spec`: from starting its process to hashing its
  output): that repetition is `ERROR`, its traceback in `errors.log`, and
  the run goes on.
- SIGKILL: neither section.

## Full mode

A full run's directory is named `<timestamp>-oar<OAR_JOB_ID>` inside an OAR
job, so that jobs started in the same second do not collide.

`benchmark_full.py` checks everything it can before creating anything: the
config (`load_config` resolves each build's graph name with its script's
`--name`), the classes, that each graph to copy has a `.db.gz` or a `.db`, not both (`vizitig_sources`), the whole node (`whole_node_problem`: in
an OAR job, one host in `OAR_NODEFILE`, CPU affinity covering every CPU;
hyperthreads make `OAR_NODEFILE`'s line count differ from `os.cpu_count()`,
so it is not compared), and the local root (absent or empty; on a
local disk filesystem per `/proc/mounts`, `LOCAL_FILESYSTEMS`, Linux only:
an allowlist, since on tmpfs, a network filesystem or ZFS (its own cache)
eviction silently drops nothing, and cold runs would be warm). Then `LocalRoot.create()`
makes `vizitig/data`, `dbs`, `tmp` and `scratch` under it and exports
`VIZITIG_DIR`, `DBG_DBS_DIR`, `TMPDIR` and `VIZITIG_TMP_DIR` (`annotate`'s
temporary index reached 37 GB on chr1) to every child. vizitig passes
`VIZITIG_TMP_DIR` to `tempfile` as a file-name `prefix`, hence its trailing
`/`: without it, its files land beside `tmp/`, which no step empties; `STATE.db_dir` is set
after, since `RunState` read `$DBG_DBS_DIR` at import.

`warm_up()` runs each selected engine's binaries once (`SELECT 1`, `RETURN
1`, `import neo4j`, `java -version`, the venv importing networkdisk and
vizitig), untimed: `tools/` and the venv are on NFS, and the export stages
would otherwise have warmed some engines' binaries (duckdb, lbug,
Neo4j) and not others (sqlite3's CLI, the client). Test mode runs it too,
before `run()`, as its check that each engine's binaries are there (user
decision, 2026-10-25): a failure prints a warning and the run starts
anyway. Under `--docker`, Virtuoso's entry is `docker --version`.

`FullHooks.before_graph` decompresses the `.db.gz` from NFS straight into
the local `.db` (`pigz -dc`, one `copy and decompress vizitig graph` step:
no compressed copy on the local disk), or copies the `.db` (only:
`get_graph` never opens `index/`), or runs the build script. It then runs
`sqlite`, writes the graph's `[databases: <graph>]` section, deletes the
vizitig graph and a build's k-mer index once `sqlite` succeeded (`delete
vizitig graph`: nothing else reads them), and runs `csv` (`databases.csv` and the plots need the
CSV size). Exports are made engine by engine, so that a graph's peak disk
is about its largest engine's database plus `.sqlite` and the CSV rather
than every export at once (3B, 2026-10-18: 119 GB on a 356 GB local disk).
`run.py` calls `before_engine` and `after_engine` around the block of each
engine that has queries on the graph (`engine_has_queries`); an engine
without any gets no export. `before_engine` runs the `STAGES` of the
engine's `ENGINE_STAGE` and those it reads (`stage_closure`) not attempted
yet, in `export_all.sh`'s order (`signed graph`: `export_signed_sqlite.py`;
`duckdb`: `export_parquet.sh`, whose unused `_parquet/` is deleted at once;
`lbug`: `export_pg.sh <g> lbug`, `kuzu` disabled; `neo4j`; `virtuoso`), then
`sync`, a step of its own before every block: freshly written pages are
dirty, `posix_fadvise(DONTNEED)` does not drop dirty pages, and writeback
would overlap the first queries. The order is written twice, there and in
`export_all.sh`. `after_engine` deletes each export that no later engine
reads, directly or through a stage still to make (`delete <stage>`), and
`after_graph` empties what is left of the local root (`LocalRoot.remove`
refuses any path outside it); `benchmark_full.py` removes it in a `finally`,
however the run ends. A stage that writes into the vizitig data directory
(`sqlite`, `signed graph`, `csv`, `duckdb`) has its outputs moved into
`dbs/` once it succeeds; `.sqlite` is hard-linked instead, since the
exports made from it later read it there. Each export's file gets its line
in `[databases: <graph>]` once made, the section reopened if another came
after it. A failed stage's outputs are removed and the stages that need it
are `SKIPPED`; the engines still run and record `ERROR` for a missing
database. Each block thus starts right after its own export, its database
in the page cache: its first runs are cold only through the eviction before
each query. With `--no-evict`, or where eviction fails, every engine's first
query now runs warm; when all exports came before the first block, the later
ones had pushed most earlier ones out.

Each step's command runs in its own session, its output in
`export_logs/<graph>/<step>.log`, under `utils/peak_rss.py`, which writes
the peak RSS of the largest process among the command and its reaped
descendants (`os.wait4`; not a sum) and exits as the command did (same code,
or the same signal re-raised on itself); it ignores SIGTERM/SIGINT/SIGHUP so
that a stopped step is still reaped. A process whose parent died first is
reparented to init and not counted, so a stopped (`TIMEOUT`) step's peak can
miss its heaviest process when it ran under a wrapper (QLever's covid 32768
export: 56 MB, its `qlever` wrapper alone). `export.csv` has it as `peak rss (MB)`,
and `oom kills`: the change, over the step, of the `oom_kill` counter of the
job's memory cgroup (`oom_kills()`: cgroup v1 `memory.oom_control`, as on
grappe, where OAR puts each job in `/sys/fs/cgroup/memory/oar/<user>_<job>`
with about the node's RAM as limit; v2 `memory.events`); blank without a
readable memory cgroup (macOS). `dmesg` is forbidden to users on grappe
(`dmesg_restrict`), so this counter is the only sign of the OOM killer. A
failed step's `errors.log` entry says whether the counter moved. A step's
time includes the wrapper's Python start (some 30–50 ms) since 2026-10-26; a stopped step's group gets SIGTERM, then
SIGKILL once none of it is left or after `STOP_GRACE_S`, which must exceed
`Neo4jServer.stop_timeout_s`: the Neo4j export's server runs in its own
session, outside the group, and only `neo4j_server.py` (in the group) can
stop it. `LocalRoot.remove` unlinks a symlink rather than following it. Status (`failure_status`): `DISKFULL` when the log
matches `ENGINE_FAILURES`' disk pattern, else `OOM` if the job's OOM-kill
counter moved during the step, or, without a counter, for a SIGKILL (on a
whole node, the OOM killer: the lbug export of covid_032768g, 818 M
colourings, took the node down to 3.4 GiB free on 2026-10-18), else
`MEMLIMIT` if the log matches its memory pattern (DuckDB's `Out of Memory
Error` on barley's colours, QLever's `Insufficient memory for merging` on
barley's index, 2026-11-12), else `ERROR`, with the log's tail in `errors.log` (`BUILD` header). An engine whose database such
a failure left missing (its stage in `ENGINE_STAGE`, through `SKIPPED`
stages to the one that failed) is in
`STATE.lost_exports` (cleared for the graph at each `before_graph`, set at
its `before_engine`):
`run_spec` gives each of its queries that status, unrun (blank
`repetition`), and its block logs one `errors.log` entry and neither starts
Neo4j nor evicts. `utils/neo4j_server.py`'s command line stops its server
on SIGTERM, so an export stopped mid-way does not leave one running;
`export_virtuoso.py` does the same (SIGTERM/SIGHUP → `sys.exit`, so `with
server:` and its work directory's cleanup run; a second signal is then
ignored, so that cleanup finishes).
Each export stage (not the copy or build of the vizitig graph, `sync` or the
deletes) is capped at `[full] export_timeout_min` (none when absent): past it,
`_run_step` stops the group and records `TIMEOUT` with the time at the cap,
not including the stop (a Ctrl-C during that stop is re-raised once
recorded). A failed stage's work directories (`dbs/.<graph><suffix>.*`, e.g.
the Neo4j and Virtuoso exports') are removed with its outputs, in case the
stop's SIGKILL cut their own cleanup short. Its engine's queries get the
export's `TIMEOUT` (`lost_query_value`: `OOM`/`MEMLIMIT`/`DISKFULL`/`TIMEOUT` pass
through, anything else is `ERROR`); their blank `repetition` keeps the plots
from drawing them in the query timeout band, and the console summary shows
them red and ranks them as an `ERROR` (`QueryRuns.export_timed_out`), not
as a query's timeout. Runs before 2026-11-13 wrote
`ERROR` for an export's `TIMEOUT`. A Python step (`_timed`) that
raises any `Exception` is `ERROR`, its traceback in `errors.log` (only
`BaseException` is `INTERRUPTED`); a
stage that exits 0 without its main output (first suffix), or whose outputs
cannot be moved into `dbs/` for any reason, becomes `ERROR`.

`benchmark_full.py` turns SIGTERM, SIGHUP and SIGUSR2 into `KeyboardInterrupt`
from its first line (`run.handle_stop_signals()`), so the local root is removed even when stopped during the
start-up checks or the warm-up. `benchmark_g5k.oar` runs it with `exec`, so OAR's
checkpoint signal (SIGUSR2, `--checkpoint 600`: 10 minutes before the
walltime, per the Grid'5000 docs) reaches Python, which treats it as Ctrl-C.
Without a terminal, an interrupted run is kept and committed.

`benchmark_g5k.oar` turns on Kwollect's node monitoring
(`#OAR -t monitor=prom_.*default_metrics`; not automatic on Abaca's p3
queue): its agent runs on the node throughout, timed queries included. The
load is the same for every engine, but times are not comparable with runs
made without it.

With `-S`, an `-l` given to `oarsub` does not override the script's
`#OAR -l`: OAR keeps both as alternatives of a moldable job and may run the
script's (a 48 h build got 12 h, job 6987258 on nancy, 2026-10-23).
Without `-S` the `#OAR` lines are ignored, hence the by-hand form in
`docs/benchmark.md`. Whether `-p` or `--checkpoint` given with `-S` override
their `#OAR` line is unchecked.

Not yet checked on Grid'5000: the OAR script, the checkpoint signal, the
whole-node check, the `/proc/mounts` check, and eviction right after a fresh
export (`fincore`).

## Results branch

`results` is an orphan branch checked out as a worktree beside `code/`, so no
checkout on `code` can touch recorded runs, and nothing in the repo deletes
it. If the directory is absent or empty, a run creates the worktree
(`git worktree add --orphan` the first time); a non-empty directory is left
alone and the commit skipped.

A finished run commits only its own directory, as
`benchmark results <timestamp> (autocommit)` (`, interrupted` when stopped),
then runs `git push -u origin results`: never forced, never interactive
(`GIT_TERMINAL_PROMPT=0`, ssh `BatchMode=yes`), two-minute timeout. Full
runs of one campaign share the NFS home's results worktree, so each run
commits, then pushes, under an exclusive `fcntl` lock on
`<git dir>/benchmark-runs.lock` (`_runs_lock`; waits up to 5 min, then goes
on, well within OAR's 10-minute checkpoint margin): 12 jobs committing at once without it gave 11 `index.lock` failures
(2026-10-18), and a `pull --rebase` racing another job's commit could lose
it. A push rejected because `origin/results` moved on (a run pushed from
elsewhere) is `pull --rebase`d and retried, twice; the rebase cannot
conflict, each run adding only its own directory. `git add`/`commit` are
also retried on `index.lock` held by anything else. Git failures never fail
the run.
