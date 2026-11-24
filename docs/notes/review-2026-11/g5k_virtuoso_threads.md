# G5K Virtuoso AsyncQueueMaxThreads test

STATUS: job 7047670 running on grvingt-7 since 12:19:24 CET; export done (~10.6 min); bench.py: default, 32, 48 done; default-again running

## Question
Does raising AsyncQueueMaxThreads (10 -> 32, 48) with ThreadsPerQuery=32 speed up
Virtuoso tips / simple_bubbles on human_chr01_k31_f1, and does the server use >10 cores?

## Setup (repo reading)
- G5K clone at f40083c (same as local). tools/virtuoso-7.2.17. ~/.vizitig/data/human_chr01_k31_f1.db.gz (1.29 GB) present.
- Generated ini (utils/virtuoso_server.py settings()): NumberOfBuffers, MaxDirtyBuffers, MaxQueryMem, ThreadsPerQuery=usable_cpus(),
  CheckpointInterval=0, +no-checkpoint, tn_max_memory set via __dbf_set after start. No AsyncQueueMaxThreads -> default 10.
- Benchmark sizing for chr01 on grvingt (results oar7013880, grvingt-46): NumberOfBuffers=5664079 MaxDirtyBuffers=4248059
  MaxQueryMem=10476M tn_max_memory=10476M ThreadsPerQuery=32 (65475 MB available). Cap CPUs: 0,2,...,62 (NUMA node 0, HT siblings k,k+32).
- Recorded grvingt times (oar7013880, 1 rep, cold start of block): tips 62.5 s, simple_bubbles 78.4 s.
  Reference outputs: tips 2338 rows sha 7c5d07b3...; simple_bubbles 190017 rows sha 08433492... (benchmark's CSV hash; mine will be sha of sorted raw isql stdout, compared across my runs).
- Recorded export on grvingt: decompress 20 s, sqlite 177 s, virtuoso 400 s -> ~10 min expected.
- Plan: export_sqlite.py + export_virtuoso.py directly (VIZITIG_DIR, DBG_DBS_DIR on node /tmp), then my own ini copies.

## Job
- Scripts (copies, outside repo): local scratchpad vt/{job.sh,export.sh,bench.py}; on G5K ~/vt-threads-20261118/.
  job.sh: export.sh (unpinned: pigz -> export_sqlite.py -> export_virtuoso.py, VIZITIG_DIR/DBG_DBS_DIR=/tmp/vt-threads-<job>),
  then `numactl --cpunodebind=0 --membind=0 venv/bin/python bench.py OUT default,32,48,default`, trap rm -rf /tmp/vt-threads-<job>.
  bench.py: subclass of VirtuosoServer adding AsyncQueueMaxThreads to [Parameters] (absent for 'default'), memory_for(65475)
  (current code: buffers 5664079, dirty 4248059, MaxQueryMem 10476M, tn_max_memory 16368M, ThreadsPerQuery=usable_cpus() -> 32 under numactl),
  +no-checkpoint; per setting: warm-up + 3 runs per query, isql client timed, 900 s timeout; /proc sampling every 1 s
  (cores = CPU ticks/s, threads >50% busy, threads active). Results -> ~/vt-threads-20261118/out-<job>/runs.jsonl, ini and log copies.
  OAR stdout: ~/vt-threads-20261118/OAR.<job>.out
- 2026-11-18 12:20 CET: submitted OAR_JOB_ID=7047670 (`oarsub -p grvingt -l host=1,walltime=3:00:00`, routed to queue p3).
- OpenLink page checked: both keys in [Parameters]; no runtime sys_stat documented (bench.py tries a few sys_stat names).

## Export
- Node grvingt-7: 64 logical CPUs, NUMA node 0 = even CPUs 0..62 (32 logical = 16 cores x 2 HT), node 0 95 GB, total 187 GB.
- decompress 17 s; export_sqlite.py 198 s (compact 104.8 s) [grvingt-46 recorded: 20 s, 177 s].
- export_virtuoso.py 423 s (unpinned, buffers sized from whole node; grvingt-46 recorded under cap: 400 s). Total export ~638 s = 10.6 min.
  Sizes: .sqlite 975M, .virtuoso 3.1G.
- bench.py affinity: 32 CPUs = 0,2,...,62 (matches benchmark cap). memory_for(65475): buffers 5664079, dirty 4248059,
  MaxQueryMem 10476M, threads 32, tn_max 16368M.

## Measurements
(raw: G5K ~/vt-threads-20261118/out-7047670/runs.jsonl; OAR.7047670.out)
- KEY: `sys_stat('aq_max_threads')` = **64** with AsyncQueueMaxThreads absent (default on this 64-CPU node, NOT 10);
  = 32 with AsyncQueueMaxThreads=32 -> the key is read. `enable_qp` = 32 (ThreadsPerQuery), qp_thread_min_usec 5000.
  So the premise "pool capped at 10" is false on grvingt: default pool is 64 (seems = CPU count of the machine, not the affinity mask).
- Idle server: 8 threads.
- default: tips warm-up 58.5, runs 57.6 / 57.3 / 57.8 s; simple_bubbles warm-up 20.3, runs 19.2 / 19.2 / 19.0 s.
  avg CPU = 1.00 logical CPU (tips), 0.86 (simple_bubbles); max 1-s sample 1.03; max threads >50% busy = 1; max threads active = 2.
  => both queries run SINGLE-THREADED; no intra-query parallelism at all.
- 32: tips warm-up 59.1, runs 57.6 / 58.1 / 57.9 s; same 1.0 CPU, 1 busy thread.
- 32 (cont.): simple_bubbles warm-up 20.0, runs 19.3 / 19.6 / 19.6 s; 0.86 CPU, 1 busy thread.
- 48: aq_max_threads=48 (read). tips warm-up 59.1, runs 58.0 / 57.7 / 57.9 s, 1.0 CPU;
  simple_bubbles warm-up 17.8, runs 16.6 / 16.9 / 17.4 s, 0.92 CPU, 1 busy thread. (sb ~2.5 s faster, but still 1 thread:
  probably not the pool; the default-again block checks drift.)
- default again: aq_max_threads=64; tips warm-up 58.6, runs 57.8 / 57.2 / 57.6 s; simple_bubbles warm-up 17.9, runs 16.6 / 16.9 / 16.9 s.
  => the 48 block's faster simple_bubbles was DRIFT (later blocks faster), not the setting.
- inis: identical except paths/port and the AsyncQueueMaxThreads line (diffed). virtuoso.log: no warnings.
- Local copies: scratchpad vt/out-7047670/ (runs.jsonl, inis, logs), vt/OAR.7047670.out.

### Table (warm, median of 3 (min-max); 1 warm-up before; server restarted per block; order top to bottom)
| block (aq_max_threads) | query | median s (min-max) | warm-up s | avg CPUs | max 1-s CPUs | max threads >50% busy |
|---|---|---|---|---|---|---|
| default, 1st (64) | tips | 57.6 (57.3-57.8) | 58.5 | 1.00 | 1.03 | 1 |
| default, 1st (64) | simple_bubbles | 19.2 (19.0-19.2) | 20.3 | 0.85-0.88 | 1.04 | 1 |
| 32 | tips | 57.9 (57.6-58.1) | 59.1 | 1.00 | 1.05 | 1 |
| 32 | simple_bubbles | 19.6 (19.3-19.6) | 20.0 | 0.86-0.87 | 1.03 | 1 |
| 48 | tips | 57.9 (57.7-58.0) | 59.1 | 1.00 | 1.06 | 1 |
| 48 | simple_bubbles | 16.9 (16.6-17.4) | 17.8 | 0.92 | 1.06 | 1 |
| default, 2nd (64) | tips | 57.6 (57.2-57.8) | 58.6 | 1.00 | 1.04 | 1 |
| default, 2nd (64) | simple_bubbles | 16.9 (16.6-16.9) | 17.9 | 0.92 | 1.04 | 1 |
(CPUs = logical CPUs; the 32 allowed are 16 physical cores x 2 HT.)
All 32 runs: tips 2338 rows, simple_bubbles 190017 rows (= benchmark's recorded counts), one sha each, no errors.
- Rows: tips 2338 (= recorded), simple_bubbles 190017 (= recorded); my sorted-stdout sha identical across all runs so far
  (tips a650f3c1afce4a3d, simple_bubbles aba960797482962a).
- Note: warm simple_bubbles 19 s vs benchmark-recorded 78 s on grvingt-46 (that one is the first query after server start, cold-ish buffers).

## Failures / surprises
- No failures. Premise wrong: default pool is 64 here, not 10 (observed via sys_stat('aq_max_threads'); that it follows the machine's
  CPU count is a guess: under the benchmark's cpuset it might follow the 32 allowed CPUs, still > 10).
- Both queries are single-threaded whatever the pool: avg CPU over the whole run (CPU-s / wall) = 1.00 for tips, 0.85-0.92 for
  simple_bubbles, which also rules out short parallel bursts.
- Warm simple_bubbles 17-19 s vs 78 s recorded on grvingt-46 (60-155 s on grappe): the benchmark restarts the server before each
  query but the first, so its simple_bubbles runs on cold buffers; tips 57-58 s matches recorded 55-62 s.
- Block-to-block drift ~2.5 s on simple_bubbles (48 and 2nd default both ~16.9 s vs ~19.3 s earlier).
- Not done: cold runs (optional); control query (e.g. full-scan COUNT(*) on RDF_QUAD) to see whether Virtuoso parallelizes anything
  on this setup (~15 min job on chr01, less on chr21): offered, not run.

## Summary
Raising AsyncQueueMaxThreads (32, 48) changes nothing: the default pool is already 64 on grvingt-7, and tips / simple_bubbles
run on one logical CPU in every setting. Times: tips 57.6-57.9 s median in all blocks; simple_bubbles 19.2-19.6 s in the
first two blocks, 16.9 s in the last two (drift, since default-again matches 48). Row counts and hashes agree on all 32 runs.
Export: 10.6 min (decompress 17 s, sqlite 198 s, virtuoso 423 s). Results on G5K: ~/vt-threads-20261118/out-7047670/.
