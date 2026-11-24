# D: query-time resources and configuration per engine

STATUS: DONE — table and ranked findings F1–F8 at the end (Log section holds evidence)

## Sources read

## Per-engine settings (code)

## What the runs recorded (environment.log, errors.log)

## Table: engine x resources

## Experiments

## Findings (ranked)

### Log (chronological)
- Read: utils/engines.py, utils/resource_cap.py, configs/benchmark_full.toml, .agents/benchmark.md (Timeouts, Engines, RAM/disk, Resource cap, LadybugDB threads), utils/qlever_server.py, utils/virtuoso_server.py (settings), utils/neo4j_server.py (grep), utils/execution.py (run_cli, run_py, warm_up, ENGINE_FAILURES).
- Queries set NO engine setting themselves: grep of queries/{tips,simple_bubbles,bicoloured_bubbles,reachability_between_annotations} for PRAGMA/SET/CALL x= finds nothing; the runner adds only `CALL threads=`, `CALL var_length_extend_max_depth=` (lbug) and DuckDB's `-cmd SET memory_limit/threads`.
- chr01 run (oar7015183, grappe-2, 92.9 GB node, cap 64 GiB / 32 CPUs on NUMA node 0) environment.log [engine settings]:
  - sqlite3 3.53.4 compile options: DEFAULT_CACHE_SIZE=-2000 (2 MB page cache), DEFAULT_MMAP_SIZE=0, MAX_MMAP_SIZE=0x7fff0000 (2 GiB max), TEMP_STORE=1 (temp B-trees in files unless PRAGMA temp_store=MEMORY), DEFAULT_WORKER_THREADS=0, MAX_WORKER_THREADS=8. No PRAGMA anywhere -> sqlite runs on a 2 MB cache.
  - duckdb15/20/duckpgq: memory_limit=51.1 GiB, threads=32, temp_directory=<db>.duckdb.tmp on local SSD.
  - lbug: threads=32, buffer pool 43690 MiB, var_length_extend_max_depth=30 default (MAXDEPTH class overrides).
  - neo4j: heap=24600m pagecache=28700m (memory-recommendation for 65501 MB), tx total = 70% heap, db.transaction.timeout=7260 s.
  - virtuoso: NumberOfBuffers=5666329 (~43 GiB), MaxDirtyBuffers 4249746, MaxQueryMem=10480M, tn_max_memory=10480M (0.16 at the time; 0.25 since 11-13), ThreadsPerQuery=32.
  - qlever: -m 43667MB -j 8 -c 2G -e 1G -k 200 -s 3600s.
  - store sizes chr01: .neo4j 3.5 GB (page cache 28.7 GB -> ~25 GB of it can never be used), .virtuoso 3.1 GB, .qlever 1.3 GB, .lbug 1.4 GB, .duckdb 2.8 GB.
- Statuses per run tabulated (time.csv non-numeric), runs predate MEMLIMIT/OOM split (11-13): "OOM" may be engine limit. See errors.log next.
- errors.log of all 10 full runs summarised (first message line per entry). Engine-side failure causes:
  - lbug bicoloured_bubbles: "Buffer manager exception: ... buffer pool is full" on EVERY graph incl. covid 128 (7.9 MB db) with a 43 GiB pool -> query blow-up, not sizing. lbug simple_bubbles same on wheat 2D/3B.
  - virtuoso reachability: "Exceeded 10989076480 bytes in transitive temp memory" (tn_max_memory 0.16 = 10.5 GB then) on chr21/chr01/wheat/covid2048; "Lost connection" + server death with no log line (SIGKILL by cgroup) on covid 128/512/2048/8192 (db 64 MB..6.3 GB, so buffers cannot explain it: Virtuoso exceeds its own MaxQueryMem+tn limits). covid128 log: "* Monitor: Low query memory limit, try to increase MaxQueryMem". Query is a path enumeration (T_STEP('path_id'), T_NO_CYCLES, GROUP BY ?path) -> algorithm, not sizing.
  - neo4j wheat 2D reachability _all: "MemoryPoolOutOfMemoryError: allocation of extra 2.0 MiB would use more than the limit 16.8 GiB" = dbms.memory.transaction.total.max (70% of 24.6g heap). CONFIG-BOUND cell.
  - neo4j barley reachability _gds (long, no_path): Java heap OOM (24.6g) during the Cypher-aggregation projection, which had reached only 12% after ~25 min (single-threaded Cypher aggregation; would need ~3.5 h anyway).
  - duckpgq simple_bubbles chr21 + chr01: SIGKILL (cgroup OOM), no DuckDB message: memory outside memory_limit (CSR) + memory_limit 51 GiB.
  - nx_sqlite_signed_ram: SIGKILL on all of wheat 3B and barley (copy of graph into dicts > 64 GiB); nx_sqlite_signed (on disk) SIGKILL on barley reachability long/no_path.
  - qlever wheat 3B simple_bubbles: HTTP 500 (classified OOM) -> check message.
  - Exports: covid32768 lbug OOM / virtuoso+qlever TIMEOUT; barley duckdb/lbug/virtuoso/qlever export failures (not query failures).
- Store sizes per graph (environment.log): neo4j store 22 MB (covid128) .. 29.6 GB (wheat3B), 57.9 GB (covid32768), 326.8 GB (barley); Neo4j page cache always 28.7 GB, heap 24.6 GB, on all runs.
- Docs: Neo4j Community (Enterprise ruled out, memory neo4j-integration-decisions). Community Cypher = slotted runtime, single-threaded per query (pipelined/parallel runtimes are Enterprise). GDS Community caps concurrency at 4 (GDS docs). Yen's set to concurrency 1 on purpose (.agents/queries.md:214: estimate concurrency x (8 B x k + 56 B/node); at default 4 GDS refused wheat 2D/3B: 17.4 and 27.9 GB needed vs 14.5 and 19.9 GB free heap).

## Experiments
- E1 (laptop M-series, 16 GB, warm cache, sqlite 3.53.4 = same version as G5K): covid 2048 reachability, SQLite query as run, short (gp01->gp02, Block Gene) and no_path (gp01->gp11, Block Gene); timeout 300 s.
  default 7.55/6.11 s | cache_size 4 GB 7.03 s | temp_store=MEMORY 5.93 s | all three (+mmap 2 GiB) 5.93 s   (short)
  default 6.88/5.81 s | cache_size 4 GB 5.28 s | temp_store=MEMORY 4.05 s | all three 4.2 s                      (no_path)
  => PRAGMAs give <= ~1.4x here; not a cell flipper on covid (the 2 h timeouts are algorithmic: UNION over (node,sign,length,iter) never dedups). Possibly larger on 7-60 GB wheat/barley files where the temp B-tree and page reads are large; unmeasured.
- E2 (laptop): DuckDB 2.0 -readonly with memory_limit 200MB sorts 60M rows (~1 GB) fine, temp_directory=<db>.tmp, max_temp_directory_size "90% of available disk space", preserve_insertion_order=true => read-only DuckDB does spill. OK.

### NUMA finding (important)
- Cluster per run (environment.log): grappe (2x Xeon Gold 5218R, 92.9 GB, i.e. ~46 GB per socket) for covid 128/512/2048/8192, chr21, chr01; grvingt (2x Gold 6130, 187.5 GB, ~94 GB/socket) for wheat 2D/3B, covid 32768; granite (EPYC 9355, 377 GB) for barley. ALL runs: "NUMA nodes 0" in the resource cap line.
- resource_cap.apply_cap writes cpuset.mems = the nodes of the chosen CPUs (resource_cap.py:96-97,144) = node 0 only. In cgroup v1, cpuset.mems is a hard constraint on user page allocations; when node 0 is exhausted the kernel OOM-kills inside the cpuset (CONSTRAINT_CPUSET) without touching memcg's oom_kill counter. So on grappe the effective memory was ~46 GB (minus OS on node 0), NOT the 64 GiB cap, while engines were sized for 64 GiB: DuckDB memory_limit 51.1 GiB (> node memory: it cannot spill before the kernel kills it), lbug pool 42.7 GiB, Neo4j heap+pc 53.3 GB, Virtuoso buffers 43 GiB+10.5+10.5, QLever -m 43.7 GB.
- .agents/benchmark.md:454-457 already says "the memory usable is also that of those nodes (about half the node's per socket on granite in NPS1; to check)"; docs/benchmark.md:182 "(one node if it has enough)" -- but the code does not check node memory (choose_cpus only counts CPUs).
- Circumstantial evidence: duckpgq simple_bubbles SIGKILLed on chr21+chr01 on grappe (11-11); same query file (diff identical) on grvingt 11-10 was TIMEOUT at 5 min (not discriminating). covid-8192 Virtuoso export peaked 40.3 GB RSS on grappe without kill (consistent, < 46 GB). Not verified directly; no memcg/cpuset OOM evidence recorded for queries.
- benchmark_g5k.oar now pins `-p grvingt` (node 0 = ~94 GB >= 64 GiB), so future default runs are fine; the six grappe result sets are not.
- (Correction, advisor) I do NOT claim that a cpuset-constrained OOM kill leaves memcg's oom_kill counter unchanged; unverified either way, and not needed.
- E3 (laptop): EXPLAIN of simple_bubbles.duckpgq.sql on covid 2048: plain DuckDB hash joins on pgq_vertices/pgq_edges + a materialized CTE, NO CSR / path function. So its memory is DuckDB-tracked, not the CSR exception.
- E4 (laptop): DuckDB 2.0 + duckpgq loaded, -readonly, materialized CTE of 50M/200M rows self-joined: memory_limit 500MB -> max RSS 785 MB (1.57x); memory_limit 2GB -> max RSS 2.50 GB (1.25x); base RSS 35 MB. DuckDB spills but overshoots its limit by ~25% + a few hundred MB. => at memory_limit 51.1 GiB, a 25% overshoot is ~64 GiB: the 80% share leaves no margin under the 64 GiB cgroup even on grvingt; on grappe (node 0 ~46 GB) the limit itself is above the physical memory allowed. Either way DuckDB's spill mechanism cannot engage before the kernel kills it. Consistent with chr21/chr01 duckpgq simple_bubbles SIGKILLs on grappe; not proof which of the two limits was hit.
- E5: Virtuoso deaths are query-driven, NOT NUMA: covid 2048 on grvingt (11-10, oar7013879) and on grappe (11-11, oar7015180): same pattern, the same pair dies in both (gp01->gp11, BLOCK 'None', "Lost connection"), the two others hit tn_max_memory in both.
- Temp/spill dirs in full mode: full_pipeline.py:135-141 sets TMPDIR (and tempfile.tempdir) to <local root>/tmp, local SSD (checked local filesystem); server work dirs (Virtuoso TempDatabase, Neo4j logs/run, QLever logs) under STATE.scratch_dir = <local root>/scratch (execution.py:808,831,859); DuckDB temp_directory <db>.duckdb.tmp in dbs/ (local). SQLite temp files follow TMPDIR. All local SSD. OK.
- Neo4j: no page-cache warmup profiles in dbs/*.neo4j (active warmup is Enterprise); restarts are cold. OK.
- Virtuoso threads: generated virtuoso.ini sets ThreadsPerQuery=32 but not AsyncQueueMaxThreads (shipped default ini: AsyncQueueMaxThreads = 10, ServerThreads = 10, AdjustVectorSize = 0). OpenLink docs (docs.openlinksw.com/virtuoso/vexqrparlconfp/): ThreadsPerQuery = "maximum number of threads that can be claimed from the thread pool by a single query"; AsyncQueueMaxThreads = size of that pool, advice "cores + a few" / 1.5 x cores. So Virtuoso gets at most ~10 worker threads per query, not 32. Boundary cells: virtuoso tips wheat 2D 445 s, wheat 3B TIMEOUT (15 min); simple_bubbles wheat 3B 889 s.
- LadybugDB: no custom allocator strings in the binary (macOS build); .agents/benchmark.md:511-530: 80 vs 8 threads 1.55-1.7x slower; grappe 7.4-9x slower than laptop at equal threads, cause unknown, no thread sweep done; grappe test uncapped over 2 sockets. Full runs use 32 threads. lbug reachability TIMEOUTs: covid 512 short; covid 2048 short+long; covid 8192 short+long+no_path (6 cells).
- Timeouts (uniform across engines, checked in .agents/benchmark.md "Timeouts" and environment.log): recorded runs 11-11/12: default 15 min (tips), simple_bubbles 60, bicoloured 120, reach short 15, long 120, no_path 120. Current configs/benchmark_full.toml: simple 60, bicoloured 180, short 30, long 180, no_path 180, tips not run. Server runaway: Neo4j db.transaction.timeout = max timeout + 60 s backstop and tx ends when client drops; Virtuoso and QLever restarted after a TIMEOUT; QLever carries timeout+60 s. Fine.
STATUS: checks done; writing table and ranked findings

## TABLE: query-time resources per engine (full runs 11-11/12, cap 64 GiB / 32 CPUs; values from environment.log)

Physical memory actually allowed: cpuset.mems = NUMA node 0 on every run => grappe runs (covid 128-8192, chr21, chr01): ~46 GB; grvingt (wheat, covid 32768): ~94 GB node, so the 64 GiB cgroup binds; granite (barley): ~188 GB node, cgroup binds.

| engine | memory at query time | threads | caches / pools | spill | timeout | other knobs |
|---|---|---|---|---|---|---|
| sqlite3 | unbounded by SQLite; page cache 2 MB (DEFAULT_CACHE_SIZE=-2000), mmap 0, no PRAGMA set anywhere | 1 (WORKER_THREADS=0) | OS page cache only | temp B-trees to files under TMPDIR (local SSD), TEMP_STORE=1 | per class, same for all | E1: PRAGMAs give <=1.4x on covid 2048 |
| duckdb15/20 | memory_limit 51.1 GiB (80%); real RSS overshoots ~25% (E4) | 32 | buffer manager | yes, <db>.duckdb.tmp local SSD, max 90% free disk; works with -readonly (E2) | same | preserve_insertion_order default true (irrelevant: small outputs) |
| duckpgq | memory_limit 51.1 GiB + CSR outside it (docs/engines.md:59) | 32 | same | yes for joins; no for CSR | same | simple_bubbles.duckpgq is plain joins (E3) |
| lbug | buffer pool 42.7 GiB (2/3), + allocations outside | 32 (CALL threads=) | buffer pool | no (-r; LadybugDB spills only in COPY) | same | var_length_extend_max_depth=30 default, :MAXDEPTH class sets it; sparse_frontier_threshold default |
| neo4j | heap 24.6g (Xms=Xmx) + page cache 28.7g; tx memory cap 70% heap = 17.2 GB | Cypher: 1 per query (Community = slotted runtime); GDS: <=4 (Community), Yen's set to 1 | page cache 28.7 GB (store 22 MB..29.6 GB; barley 327 GB) | no | same + server backstop | -XX:+ExitOnOutOfMemoryError; restarted per query; plan cache cleared |
| virtuoso | buffers 5.67M x 8 KiB = 43 GiB (fill up to db size), MaxQueryMem 10.5 GB, tn_max_memory 10.5 GB (0.16; 0.25 = 16 GB since 11-13): sum 1.0 then, 1.09 now | ThreadsPerQuery 32 but AsyncQueueMaxThreads unset = 10 => <= ~10 | buffers kept within a server; restarted per query | TempDatabase in local scratch | same; restart after timeout | AdjustVectorSize 0 (default) |
| qlever | -m 43.7 GB (2/3) incl. cache | -j 8 = simultaneous queries; per-query parallelism engine-internal (few ops) | -c 2G cache (cleared before each run, so not binding), -e 1G, -k 200 | no | same; query carries timeout+60 s; restart after timeout | |
| nx_sqlite_signed | Python, only the cgroup | 1 | none | no | same | |
| nx_sqlite_signed_ram | copy into dicts, ~600 B/state (chr01 4.5 GB for 7.56M states) => wheat 3B ~48 GB+, barley ~127 GB: killed | 1 | | no | | not in current configs/benchmark_full.toml (known, decided) |

## FINDINGS (ranked by unfairness / cells they could flip)

### F1. The resource cap is not 64 GiB on 6 of the 10 recorded graphs: cpuset.mems pins memory to NUMA node 0, ~46 GB on grappe. [validity; high confidence on mechanism, medium on effect]
- Evidence: resource_cap.py:96-97,144 (mems = nodes of the chosen CPUs; choose_cpus checks only CPU counts, never node memory). environment.log of covid 128/512/2048/8192, chr21, chr01: grappe-*, "ram 92.9 GB", "NUMA nodes 0" (2 sockets -> ~46 GB on node 0). docs/benchmark.md:182 promises "(one node if it has enough)"; .agents/benchmark.md:454-457 says "to check".
- Consequence: on those graphs every engine was sized for 64 GiB on ~46 GB of usable RAM: DuckDB memory_limit 51.1 GiB is above the physical limit (cannot spill before the kernel kills), lbug pool 42.7 GiB, Neo4j 53 GB, Virtuoso 43 GiB buffers + 21 GB, QLever 43.7 GB. Most of these never fill on small graphs, so most cells are unaffected; plausibly affected: duckpgq simple_bubbles chr21/chr01 SIGKILL (grappe). Note: with a correct cap those likely become TIMEOUT, not a result (wheat duckpgq simple_bubbles TIMEOUT at 60 min).
- Not affected: Virtuoso covid deaths (E5: same pair dies on grvingt).
- Proposal (config/benchmark code, no query semantics): in apply_cap, sum /sys/devices/system/node/node*/meminfo MemTotal over the chosen mems and either add nodes to cpuset.mems until >= memory_gib (CPUs stay on node 0; remote memory is slower) or refuse to start; record per-node memory in environment.log. benchmark_g5k.oar already pins -p grvingt (node 0 ~94 GB), so new runs are OK; grappe results should be rerun or footnoted. Optional verification on grappe: allocate 55 GB in the capped job and see it killed.

### F2. DuckDB's 80% memory_limit has no margin under the cgroup: measured RSS overshoot ~25% (E4). [medium confidence; could turn SIGKILL into spill/MEMLIMIT]
- Evidence: E4 (500MB -> 785 MB RSS; 2GB -> 2.5 GB). 51.1 GiB x 1.25 ~ 64 GiB. Also lbug-style pages + OS page cache of the .duckdb share the cgroup.
- Known and decided: "80% stays while no run records DuckDB killed by the kernel" (.agents/benchmark.md:395-397). New evidence: duckpgq (DuckDB 2.0, plain joins, E3) was SIGKILLed on chr21 and chr01 — this is a DuckDB process killed by the kernel. That condition of the decision is now met (whether by F1 or by overshoot).
- Proposal: memory_limit ~60-65% (about 40 GiB) for duckdb*/duckpgq queries, so DuckDB spills (it can: E2) instead of being killed; keep 80% only if a grvingt rerun shows no kill. Pure config. Effect on results: OOM -> TIMEOUT or result; costs little where queries fit.

### F3. Virtuoso runs with at most ~10 worker threads, not 32: AsyncQueueMaxThreads is left at its default 10. [medium-high confidence; 2-3x on scan-heavy queries]
- Evidence: virtuoso_server.py settings() writes ThreadsPerQuery only; tools/virtuoso/database/virtuoso.ini: AsyncQueueMaxThreads = 10. OpenLink docs (vexqrparlconfp): ThreadsPerQuery = max threads a query may claim from the pool; AsyncQueueMaxThreads = the pool size, advised cores + a few (or 1.5 x cores). environment.log reports "ThreadsPerQuery=32", which overstates it.
- Boundary cells: virtuoso tips wheat 3B TIMEOUT (15 min) vs wheat 2D 445 s; simple_bubbles wheat 3B 889 s (60 min limit). At most 1-2 cells, but an unfair default relative to DuckDB/lbug at 32.
- Proposal: AsyncQueueMaxThreads = usable_cpus() (or 1.5x), recorded in environment.log; check on covid 2048 with `top` that a scan uses >10 cores. Pure config.

### F4. LadybugDB thread count unexplored; 32 threads chosen without a sweep while 8 beat 80 and the platform gap is 7-9x unexplained. [medium; up to 6 cells]
- Evidence: .agents/benchmark.md:511-530; lbug reachability TIMEOUTs covid 512 short, covid 2048 short+long, covid 8192 short+long+no_path (all grappe, i.e. also under F1's NUMA pinning). Single-socket pinning already removes the cross-socket suspect; grappe 8-thread test was uncapped across 2 sockets.
- Proposal (user decision): a 1/4/8/16/32-thread sweep on covid 2048 reachability short under the cap on grvingt; if fewer threads win, set LBUG_THREADS separately from DuckDB's. Also try glibc malloc tuning (MALLOC_ARENA_MAX / MALLOC_MMAP_THRESHOLD_ / LD_PRELOAD jemalloc) as a hypothesis for the Linux-vs-macOS gap (per-iteration |V|-sized allocations hitting mmap/page faults on glibc) — speculative, unverified. Pure config.

### F5. Virtuoso memory: limits overcommit (0.676 + 0.16 + 0.25 = 1.09 since 11-13) and are not what kills it; kernel kills are not distinguishable from engine errors in records. [medium]
- Evidence: covid 128/512/2048/8192 Virtuoso died with no log line ("Lost connection"), DBs 64 MB-6.3 GB, so buffers cannot explain it: the query exceeded MaxQueryMem + tn on its own (covid 128 log: "Monitor: Low query memory limit, try to increase MaxQueryMem"). The query is a path enumeration (T_STEP('path_id'), GROUP BY ?path) -> fix belongs to the query review, not to sizing: raising tn_max_memory will not flip these, and the 11-13 raise to 0.25 adds kernel-kill risk for DBs > ~35 GB (wheat 3B is 23 GB, OK).
- Known, decided: sizing (user decisions 11-04, 11-13). New: the kills happened at tn 0.16 already.
- Proposal: record the memcg oom_kill delta for every SIGKILLed query/server (only exports and Neo4j have it) so OOM (kernel) vs MEMLIMIT is evidenced; otherwise keep sizing.

### F6. Neo4j heap/page-cache split: page cache 28.7 GB is mostly idle on stores <= 16 GB while the heap (24.6g, tx cap 17.2 GB) is what fails. [low cell-flip; fairness of memory use]
- Evidence: wheat 2D reachability _all: "MemoryPoolOutOfMemoryError ... limit 16.8 GiB" (tx cap); barley _gds: "java.lang.OutOfMemoryError: Java heap space" during the Cypher-aggregation projection, at 12% after ~25 min; GDS Yen's needs concurrency 1 because of heap (.agents/queries.md:214). Stores: chr01 3.5 GB, wheat 2D 16.1 GB vs page cache 28.7 GB.
- Limits on the gain: _all is a walk enumeration (algorithmic), _gds already answers that wheat cell; barley projection would need ~3.5 h (timeout-bound). Heap capped at 31g with compressed oops; GDS structures are mostly primitive arrays, so a larger heap without compressed oops (~40g) costs little for GDS.
- Proposal (user decision): page cache = min(recommended, store size + 10%), heap = rest up to ~31g (or ~40g), dbms.memory.transaction.total.max ~90% of heap. Pure config.

### F7. QLever -m 2/3 (43.7 GB) vs DuckDB 80%. [low]
- wheat 3B simple_bubbles "Tried to allocate 1.6 GB, but only 1.3 GB were available"; but 2D took 2075 s, 3B ~2x larger => ~4150 s > 3600 s timeout: more memory trades OOM for TIMEOUT. The 2G cache is cleared before each run and is not binding. Root cause is the plan (STRLEN filter applied after the 4-way join) -> query review.

### F8. SQLite runs on a 2 MB page cache, temp B-trees in files, no mmap. [low; measured <=1.4x]
- E1: covid 2048 reachability short 6-7.5 s -> 5.9 s, no_path 5.8-6.9 s -> 4.1 s with temp_store=MEMORY + cache_size 4 GB + mmap 2 GiB. SQLite TIMEOUTs are algorithmic (UNION over (node,sign,length,iter)). Proposal if wanted: `PRAGMA temp_store=MEMORY; PRAGMA cache_size=-<GiB>; PRAGMA mmap_size=...` via the runner (like cap_prefix), stated as engine tuning. Unmeasured on 7-60 GB wheat/barley files.

### Known, decided, stated (not re-proposed)
- Neo4j Community: Cypher single-threaded per query, GDS <= 4 threads, Yen's concurrency 1 for heap (Enterprise ruled out).
- LadybugDB -r, no spill at query time; pool 2/3; lbug bicoloured_bubbles "buffer pool is full" on every graph down to covid 128 (7.9 MB DB, 43 GiB pool) = query blow-up, not sizing.
- sqlite3 and .py engines single-threaded.
- nx_sqlite_signed_ram: in-memory copy ~600 B/state, killed on wheat 3B and barley; no longer in configs/benchmark_full.toml.
- Cold start: per-query restart + fadvise; Virtuoso/Neo4j/QLever startup reads (untimed) leave some data in server memory (documented). No Neo4j warmup profiles. Timeouts uniform across engines; server-side runaways handled (Neo4j backstop, Virtuoso/QLever restart after timeout).
- Temp/spill dirs all on local SSD (TMPDIR = local root tmp; scratch on local root).
STATUS: DONE (findings F1-F8 ranked; table written)
