# G5K LadybugDB thread sweep (4/8/16/32 threads)

STATUS: DONE 18:21Z (job 7047675 ended via queue/DONE, before lead asked to keep it). Covid 2048 reachability NOT RUN, awaiting user choice; new job needed if B/C.

## Setup
(to fill: node, NUMA layout, env vars, how runs are launched)

## Job
(to fill: job id, submission, queue)

## Exports
(to fill: per graph, timings)

## Measurements
(to fill: per thread count)

## Hash agreement

## Failures / surprises

## Summary

## Log
- 2026-11-18: G5K clone at f40083c (same as local). Graphs on NFS: human_chr01_k31_f1.db.gz (1.29 GB), covid_002048g_k31_f1.db.gz (343 MB). Other jobs of user: 7047537 (twosided-incr, R), 7047670 (vt-threads, W) -- not mine, don't touch.
- Prior grvingt numbers (results/, 32 threads, cap, 1 rep, first .params row only):
  chr01 (oar7015183): tips 1.4 s, simple_bubbles 25.6 s, reach short 2.2 s, no_path 34.2 s, long 33.6 s; lbug export 19.7 s.
  covid 2048 (oar7015180): tips 0.17 s, sb 0.7 s, reach short TIMEOUT@15min, no_path 4353 s (73 min), long TIMEOUT@2h.
  => covid 2048 reachability at 15 min timeout: likely all 18 instances TIMEOUT -> 18 x 15 min = 4.5 h at 32 thr, + 4.5 h rerun at 8 thr. Over the ~6 h budget. Asked lead (see below).
- Plan: export once on local disk by hand (pigz -dc; export_sqlite.py; hard link .sqlite into dbs; export_csv.sh; mv csv; export_pg.sh lbug), all under numactl node 0, DBG_DUCKDB_SETTINGS as cap, DBG_LBUG_EXPORT_BUFFER_MB=32768, DBG_LBUG_THREADS=32.
  Then benchmark_test.py --config <scratch toml> <graphs> --results-dir <local> per thread count, from a scratch COPY of the code dir on local disk (so .params can be trimmed for the 8-thread timeout reruns), DBG_DBS_DIR=local dbs.
- 12:25 local: scripts in ~/lbug-thr-scratch/ on Nancy (local copies: scratchpad/lbug-thr/): driver.sh, cfg_light.toml (tips+simple_bubbles), cfg_reach.toml (reach, repeat 3), cfg_reach1.toml (reach, repeat 1); all engines=["lbug"], timeout_min=15, evict=true, no class_timeout_min.
  driver.sh: copies code dir (no .git/tools/venv; tools+venv symlinked) to /tmp/lbug-thr-$JOB/code, exports both graphs (times in ~/lbug-thr-scratch/job-$JOB/export_times.csv), then for t in 32 16 8 4: light run on both graphs + reach run on chr01; then a queue (~/lbug-thr-scratch/queue/NN.env: NAME THREADS CONFIG PARAMS_FILE GRAPHS_Q; ends at queue/DONE) for covid reach. Everything under numactl --cpunodebind=0 --membind=0; DBG_LBUG_BUFFER_MB=43690, export pool 32768, DBG_DUCKDB_SETTINGS = cap's (memory_limit 52428MiB, threads 32). Results rsynced to ~/lbug-thr-scratch/job-$JOB/results/ after each run; driver.log there.
  Kwollect monitor type added, as benchmark_g5k.oar.
- JOB SUBMITTED: OAR 7047675 (grvingt, walltime 8 h, queue p3).
- Queue item format (IMPORTANT): variables NAME, THREADS, CONFIG, PARAMS_FILE, GRAPHS_Q only (NOT PARAMS/GRAPHS: driver globals). Absolute NFS paths. Write as NN.tmp then mv to NN.env; lexical order = run order; DONE last. Never edit driver.sh while job runs. Trimmed .params: keep all header lines (# file list, <output>, <dbname>, <symmetric>, # <group> markers); for one-direction reruns drop <symmetric> and list swapped row explicitly.
- Waiting for job 7047675 to start (background poll).
- Job 7047675 STARTED 11:44Z on grvingt-11 (Xeon Gold 6130, 2 sockets x 16 cores x 2 SMT). NUMA node0 = CPUs 0,2,...,62 (32 logical = 16 cores x 2), 95 GB; numactl present. /tmp 809 GB free.
- Oversight: driver's rsync of the code dir did not exclude code/data/ (16 GB, read-only copy from NFS); costs a few minutes, no harm; left running.
- Lead (12:30 local): asking user about A/B/C; proceed with exports + chr01 sweep; covid reach last.
- EXPORT chr01 (numactl node0, 32 thr, lbug export pool 32768 MiB): decompress 13 s, sqlite 236 s, csv 22 s, lbug 36 s (prior capped benchmark oar7015183: lbug 19.7 s).
- CORRECTION of the "prior grvingt numbers" above: oar7015180 (covid 2048) and oar7015183 (chr01) ran on GRAPPE (grappe-3, grappe-2), capped. The grvingt ones are oar7013879 (grvingt-21, covid 2048: all reach TIMEOUT at 5 min) and oar7013880 (grvingt-46, chr01, capped 64G/32 CPUs node 0, 1 rep cold: tips 6.2 s, sb 81.4 s, reach short 8.5 s, no_path 52.5 s, long 53.2 s). Budget estimate for covid reach unchanged (grvingt slower than grappe).
- EXPORT covid 2048: decompress 4 s, sqlite 62 s, csv 7 s, lbug 12 s.
- RUN light_t32 (11:58-12:01Z, 216 s): environment.log OK: lbug threads=32, buffer pool 43690 MiB (-d), export 32768, eviction posix_fadvise, "git not a git checkout" (code copy; = commit f40083c). errors.log empty.
  chr01 tips 6380 / 1169 / 1108 ms; sb 82345 / 36983 / 37058 ms. covid tips 333/132/132; sb 1084/952/953.
  (cold rep 1 matches oar7013880 on grvingt-46: tips 6.2 s, sb 81.4 s.)
- Staged (NOT queued) option-B params: ~/lbug-thr-scratch/params/covid_{short,long,no_path}.params (headers verbatim + <symmetric> + group marker + first covid 2048 row of the group). Summary script: ~/lbug-thr-scratch/summarize.py <results dir> (local copy scratchpad/lbug-thr/summarize.py).
- 12:01Z reach_chr01_t32 running.
- 12:13Z: reach_chr01_t32 slower than expected: 5 instances recorded in 12 min, one lbug query at ~9 min elapsed. Some chr01 instances beyond each group's first row may be much slower / TIMEOUT at 15 min -> chr01 sweep budget at risk (worst 18 x 15 min per thread count). Monitoring (time.csv only written at run end).
- chr01 reach t32 progress (from query/ dir mtimes): short NM_001350785 7->8 3 reps ~13 s total, swap ~12 s; no_path NM_001375627 25->26 ~2 min/3 reps, swap ~11 s; short NM_001385417 11->12: ran 15 min -> presumably TIMEOUT (a SHORT pair!).
- To follow the spec (TIMEOUTs at 32 are not swept), the driver would otherwise rerun them at 16/8/4. Fix without touching driver.sh: watcher trim_params.py (pid 24280 on grvingt-11, log job-7047675/trim_params.log) waits for reach_chr01_t32's time.csv, then rewrites the node-local /tmp/lbug-thr-7047675/reach.params.orig (which the driver copies into the code copy before each non-queue run) to the chr01 instances that did NOT fail, listed explicitly (no <symmetric>, group markers kept; validated with utils.query_specs.combo_groups), and writes the failed ones to ~/lbug-thr-scratch/params/chr01_failed_t32.params for the once-at-8 rerun (queue item, cfg_reach1). Window: during light_t16 (~4 min).
  Consequence: at 16/8/4 the "swap of" column is blank (instances explicit); hashes are per instance, unaffected.
- RUN reach_chr01_t32 12:01-13:09Z (4079 s). Medians of 3 (cold rep 1 in brackets), s; all hashes agree across reps:
  short 1350785 7->8 1.7 [9.1]; 8->7 1.7 [8.7]; 1385417 11->12 TIMEOUT (15 min); 12->11 309.4 [329.7]; 014458 2->3 74.0 [93.7]; 3->2 34.4 [52.3]
  long 1393955->024603 33.6 [51.4]; 024603->1393955 200.9 [213.4]; NR_173244->NM_052998 31.6 [49.5]; reverse 38.0 [56.2]; XM_011544031->XR_001737795 35.1 [53.6]; reverse 69.7 [88.9]
  no_path 1375627 25->26 34.8 [53.4]; 26->25 1.4 [8.3]; XM_011541447 4->5 68.0 [83.5]; 5->4 1.4 [8.5]; XM_047438283 1->2 35.5 [53.6]; 2->1 1.3 [8.5]
  Strong direction asymmetry (e.g. 11->12 TIMEOUT vs 12->11 5 min; no_path forward ~35-68 s vs backward 1.4 s).
- trim_params watcher worked: 1 failed instance (1385417 11->12); reach.params.orig now 17 chr01 instances; failed one in ~/lbug-thr-scratch/params/chr01_failed_t32.params.
- oarwalltime +2h: REFUSED (possible increase 0). Job ends 19:44Z. Estimate: sweep 16/8/4 ends ~16:40Z if per-thread times ~ t32; leaves ~3 h for chr01 rerun at 8 (<=15 min) + covid.
- RUN light_t16 13:09-13:12Z (160 s), env threads=16 OK. chr01 sb 19.1 warm [76.2 cold] vs t32 37.1 [82.3] -> 16 threads ~2x faster warm; tips 1.3 [6.2] ~ same; covid same as t32. Hashes agree with t32.
- reach_chr01_t16 started 13:12Z.
- Runs (driver.log): light_t16 13:09-13:12Z; reach_chr01_t16 13:12-14:00Z (2862 s); light_t8 14:00-14:02Z (163 s); reach_chr01_t8 14:02-14:44Z (2506 s); light_t4 14:44-14:47Z (188 s); reach_chr01_t4 14:47-15:32Z (2707 s). environment.log of every run shows lbug threads= the intended count. errors.log empty in all runs; no mismatches.log.
- Driver idle in queue 15:32-16:02Z (I was rate-limited). 16:02Z queued 01.env = reach_chr01_failed_t8 (NM_001385417 11->12 once at 8 threads, cfg_reach1); started 16:02:46Z.
- Lead: do NOT queue any covid 2048 reachability without the user's answer (not even B).

## SWEEP TABLE (grvingt-11, numactl node 0, lbug 0.22.0, pool 43690 MiB, cold start per query via fadvise, 3 reps)
Median of 3 (Q1-Q3 inclusive) in s; [rep1 cold]. "=" hash: ONE (rows, sha256) per instance across ALL reps and ALL thread counts.
| graph | query | t32 | t16 | t8 | t4 | rows |
|---|---|---|---|---|---|---|
| covid2048 | tips | 0.13 [0.3] | 0.15 [0.3] | 0.13 [0.4] | 0.13 [0.3] | 60 = |
| covid2048 | simple_bubbles | 1.0 [1.1] | 1.0 [1.1] | 0.9 [1.0] | 0.8 [1.0] | 548 = |
| chr01 | tips | 1.2 (1.1-3.8) [6.4] | 1.3 [6.2] | 1.7 [6.5] | 2.6 [6.8] | 2338 = |
| chr01 | simple_bubbles | 37.1 (37.0-59.7) [82.3] | 19.1 (19.1-47.7) [76.2] | 19.2 (18.9-49.6) [80.1] | 26.9 (26.9-58.0) [89.1] | 190017 = |
| chr01 | short 1350785 7->8 | 1.7 [9.1] | 1.8 [8.7] | 2.1 [9.6] | 2.6 [9.7] | 1 = |
| chr01 | short 1350785 8->7 | 1.7 [8.7] | 1.8 [8.7] | 2.1 [9.2] | 2.6 [9.6] | 1 = |
| chr01 | short 1385417 11->12 | TIMEOUT 15 min | - | (once at 8: pending) | - | |
| chr01 | short 1385417 12->11 | 309.4 (307.9-319.6) | 277.6 (273.5-287.4) | 234.9 (233.3-240.9) | 249.3 (249.2-259.0) | 1 = |
| chr01 | short 014458 2->3 | 74.0 [93.7] | 65.8 [88.0] | 56.2 [76.9] | 60.6 [81.3] | 1 = |
| chr01 | short 014458 3->2 | 34.4 [52.3] | 31.2 [48.1] | 26.8 [46.4] | 29.5 [48.9] | 1 = |
| chr01 | long 1393955->024603 | 33.6 [51.4] | 30.4 [47.6] | 25.6 [45.7] | 28.6 [48.2] | 1 = |
| chr01 | long 024603->1393955 | 200.9 (196.7-207.1) | 171.5 (170.0-179.8) | 147.9 (147.1-159.1) | 159.5 (159.0-169.1) | 1 = |
| chr01 | long NM_052998->NR_173244 | 38.0 [56.2] | 34.3 [53.1] | 29.3 [49.7] | 31.9 [52.6] | 1 = |
| chr01 | long NR_173244->NM_052998 | 31.6 [49.5] | 28.8 [47.2] | 24.3 [44.5] | 27.4 [47.2] | 1 = |
| chr01 | long XM_011544031->XR_001737795 | 35.1 [53.6] | 31.5 [50.1] | 27.0 [47.5] | 29.8 [50.0] | 1 = |
| chr01 | long XR_001737795->XM_011544031 | 69.7 [88.9] | 63.9 [82.1] | 53.8 [72.4] | 59.2 [79.2] | 1 = |
| chr01 | no_path 1375627 25->26 | 34.8 [53.4] | 32.3 [49.7] | 27.0 [47.8] | 29.5 [50.2] | 0 = |
| chr01 | no_path 1375627 26->25 | 1.4 [8.3] | 1.4 [8.0] | 1.6 [8.8] | 2.2 [9.2] | 0 = |
| chr01 | no_path XM_011541447 4->5 | 68.0 [83.5] | 58.7 [75.9] | 49.6 [70.3] | 55.6 [74.7] | 0 = |
| chr01 | no_path XM_011541447 5->4 | 1.4 [8.5] | 1.4 [8.1] | 1.7 [8.5] | 2.2 [9.0] | 0 = |
| chr01 | no_path XM_047438283 1->2 | 35.5 [53.6] | 32.6 [52.0] | 27.4 [47.1] | 30.4 [50.4] | 0 = |
| chr01 | no_path XM_047438283 2->1 | 1.3 [8.5] | 1.4 [8.3] | 1.6 [8.5] | 2.2 [9.1] | 0 = |
Findings: (1) reachability: 8 threads fastest on every non-trivial instance, 1.24-1.36x faster than 32 (e.g. 200.9 -> 147.9 s; 309 -> 235 s); 16 in between; 4 ~8-10% slower than 8. (2) simple_bubbles: 16 and 8 threads ~1.9x faster warm than 32 (37 -> 19 s); 32 = 16 cores x 2 SMT, so the SMT siblings hurt. (3) trivial (<3 s) queries: more threads slightly faster. (4) cold rep 1 costs ~+15-20 s on chr01 queries regardless of threads (loading the 1.4 GB DB): thread count is not the grappe/laptop gap. (5) strong direction asymmetry in reachability (11->12 TIMEOUT vs 12->11 5 min; no_path 35-68 s vs 1.4 s).
- RUN reach_chr01_failed_t8 16:02-16:18Z (928 s): short NM_001385417 11->12 at 8 threads: TIMEOUT again (15 min). threads=8 confirmed in environment.log. Fewer threads do not flip it.
- 16:18Z: driver idle in queue (polls ~/lbug-thr-scratch/queue every 30 s). Nothing else queued. Waiting for user's covid answer via lead. If none: write queue/DONE, oardel 7047675.
- 17:36Z still idle, no covid answer; told lead at 16:48Z that B's worst case no longer fits (B@32 + partial 8, or C, still fit).
- 18:20Z: no covid answer by the deadline announced to the lead; wrote queue/DONE; driver "queue done", exit 0, EXIT trap removed /tmp/lbug-thr-7047675; job 7047675 ended by itself (no oardel needed). Results kept on NFS: ~/lbug-thr-scratch/job-7047675/results/{light,reach_chr01}_t{32,16,8,4}, reach_chr01_failed_t8; driver.log, export_times.csv, trim_params.log there.
- Covid 2048 reachability: NOT run (awaiting user decision); staged params ~/lbug-thr-scratch/params/covid_{short,long,no_path}.params and the driver's queue mechanism can be reused in a new job.

## Summary
Sweep complete for chr01 (tips, simple_bubbles, 17 reachability instances) and covid 2048 (tips, simple_bubbles) at 32/16/8/4 threads, 3 reps, cold start per query; one (rows, sha256) per instance across all reps and thread counts. Reachability: 8 threads fastest (1.24-1.36x vs 32), 4 slightly slower than 8. simple_bubbles: 16/8 ~1.9x faster than 32 (SMT siblings hurt). Trivial queries: more threads marginally faster. One chr01 TIMEOUT (short 1385417 11->12) at 32 and again at 8. Cold-start penalty ~15-20 s per chr01 query, independent of threads. Exports: chr01 sqlite 236 s / csv 22 s / lbug 36 s; covid 62 / 7 / 12 s.
- 18:2xZ lead asked NOT to release the node (releasing it is one of the user's options) -- arrived after the job had already ended at 18:21Z through my queue/DONE. Told lead. Covid 2048 reachability: NOT RUN, AWAITING USER CHOICE (A/B/C or none); rerunnable in a new grvingt job (covid export ~1.5 min) with the staged params and driver.
