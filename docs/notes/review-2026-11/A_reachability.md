# A — reachability_between_annotations across engines

STATUS: DONE (ranked findings below; experiments E1-E6 above; scratch files in A_exp/).

## Sources read
- docs/queries.md, docs/engines.md, .agents/queries.md (reachability gotchas, DuckPGQ section), all query files in queries/reachability_between_annotations/, .params.
- results time.csv of 2026-11-10/11/12 full runs + 2026-11-13/16 laptop runs (reachability rows only).

## Results overview (failures per engine/graph)
One instance per group in 11-10/11-11/11-12 runs (timeouts: long/no_path 7200 s, short 900 s in 11-11; 300 s in 11-10).
Patterns (11-11 full runs, grvingt-ish, capped):
- lbug: covid 128 long 247 s / short 173 s; covid 512 short TIMEOUT, long 1416 s; covid 2048 short+long TIMEOUT, no_path 4353 s; covid 8192 all TIMEOUT; covid 32768 OOM = export OOM (caveat). Human chr21/chr01: 0.6-34 s (fine!). Wheat 2D no_path 4896 s, 3B long 2211 s. => lbug is bad exactly where :LEFT has many states (covid genes), fine where :LEFT is one exon.
- virtuoso: OOM ("Exceeded 10989076480 bytes in transitive temp memory") on every non-trivial instance on every graph; covid 512 short/no_path took ~530 s; covid 32768 ERROR = export TIMEOUT.
- qlever: covid short TIMEOUT (512 s: 130 s; 2048/8192? TIMEOUT/47 s), long/no_path 1.3-214 s, wheat 535-1081 s, short 3B TIMEOUT. BUT the 11-11 runs ran an OLD .qlever.sparql with `pathSearch:maxDepth 10` (hard-coded) and no materialized view; e.g. covid 2048 long: qlever 0 rows vs 1 row for all others (mismatches.log). 11-11 QLever numbers are not those of the current query.
- neo4j _all: TIMEOUT almost everywhere except trivial no_path (expected: path enumeration). _gds: covid 3-41 s (flat across instances = projection-dominated), chr01 122-130 s, wheat 2000-3900 s and short TIMEOUT at 900 s (projection alone exceeds the short group timeout), barley OOM/TIMEOUT.
- duckpgq: covid short SLOWER than long (32768: short 362 s vs long 137 s vs duckdb20 0.6 s; 8192: 70 s vs 23 s; 2048: 9.4 s vs 4.2 s). Wheat 900-2270 s. barley OOM = export (caveat).
- duckdb15: wheat long/no_path TIMEOUT (7200 s), duckdb20 470-1010 s. barley = export OOM.
- sqlite3: TIMEOUT on all long and most big graphs (walk enumeration, documented).
- nx_sqlite_signed_ram: OOM wheat 3B, barley (copy of graph in RAM); nx_sqlite_signed OOM on barley long/no_path. 11-11/11-12 .py predates the bidirectional Dijkstra (11-13).

## Per engine (summary; details in Experiments)
- sqlite3: walk enumeration, documented in .agents/queries.md (no meeting test, no key aggregation in SQLite 3.53.4); known, decided. Nothing new.
- duckdb15/20: multi-source Bellman-Ford with pruning (one search from all :LEFT states) + two-sided variant on trial: good formulation. barley duckdb* OOM cells = export OOM (keyed export); the keyless export (5a5c8ec, e1da762: barley export 7 min 44 s, 12 GiB) should flip them on a rerun without query change. duckdb15 wheat TIMEOUT = 1.5 lacks payload aggregates in USING KEY (known).
- duckpgq: one cheapest_path_length lane per :RIGHT vertex, all lanes from the same virtual source => work x |:RIGHT states|. Fix: virtual sink (E1).
- lbug: one WSHORTEST per :LEFT state. Fix: backward search from the single :RIGHT Annotations node, needs weight 0 on Of/HasAnnotation (E2). No SSSP procedure in 0.22.0.
- neo4j _gds: right algorithm (Dijkstra virtual source->sink); cost = per-query single-threaded Cypher projection of the whole graph; barley OOM = server heap (24.6 GB of 64) (E4). _all: path enumeration, expected TIMEOUTs; Neo4j 5.26 Cypher SHORTEST counts hops only, so no weighted alternative in Cypher.
- .py: bidirectional Dijkstra, good; per-node unbounded cache of Python sets ~1 KB/node is the likely barley OOM driver (E5).
- virtuoso: exact SPARQL = simple-path enumeration (no weighted transitive option); a T_DISTINCT reachability guard flips no_path OOMs (E6).
- qlever: 0.6.0 PathSearch = allPaths only; the current file was never run in a recorded run; long instances OOM on covid 256 already; missing trivial path (E3).

## Experiments

## Ranked findings

## Experiments
### E1 DuckPGQ: one lane per :RIGHT vertex vs a virtual sink (laptop, covid 2048, in progress)
Covid annotation sizes (unitigs): 2048: gp01 7179 (of 20224 nodes => 14358 states), gp02 1283, gp03 443, gp10 609, gp11 45; 256: gp01 1868 of 5232.
Current query calls cheapest_path_length(source, idx) once per :RIGHT vertex (lanes all with the SAME source => identical Bellman-Ford work per lane).
Variant A_exp/duckpgq_sink.sql: add edges r -> sink (weight 0) for every :RIGHT vertex, call cheapest_path_length(source, sink) once.
RESULT (laptop, covid 2048, single run each, wall incl. CLI+extension load):
| instance | orig (one lane per :RIGHT vertex) | sink (one lane) | output |
|---|---|---|---|
| gp01>gp02 [Gene] | 7.95 s | 0.15 s | 73 both |
| gp02>gp01 [Gene] | 11.22 s | 0.14 s | 73 both |
| gp01>gp11 [None] | 2.32 s | 0.36 s | 7765 both |
| gp11>gp01 [None] (14358 :RIGHT vertices) | 193.55 s | 0.30 s | 7765 both |
| gp01>gp11 [Gene] (no path) | 0.30 s | 0.13 s | empty both |
| gp01>gp01 [Gene] (trivial) | 2.37 s | 0.12 s | 31 both |
=> cost of the current DuckPGQ query is ~proportional to |:RIGHT states|; explains covid 32768 short 362 s (vs duckdb20 0.6 s) and the "short slower than long" pattern. Variant: A_exp/duckpgq_sink.sql.

### E2 LadybugDB: one WSHORTEST search from the single :RIGHT Annotations node, backward (laptop, covid 256 + 2048)
Problem: current .lbug.cypher starts `WSHORTEST` at every :LEFT state `s` (one search per source, .agents/queries.md gotcha); covid gp01 = 3,736 states (256) / 14,358 (2048), each search explores the whole unblocked reachable region (target t is not bound per search). Orig on covid 256 gp01>gp02 [Gene]: > 60 s (killed); laptop run 2026-11-16 shows lbug TIMEOUT/77-254 s on short covid 256.
Tried in current schema (toy DB in A_exp/): virtual source impossible (read-only DB). Backward pattern over several rel tables `(:Annotations {fullname: :RIGHT})<-[p:HasAnnotation|Of|To* WSHORTEST(weight) ...]-(s:States)` starts ONE search at the single Annotations node (backward: Annotations <- Unitigs <- States <- States ...; no other backward edges can be taken). It FAILS on the current schema: `Error: unordered_map::at: key not found` because `Of` and `HasAnnotation` have no `weight` property (toy2.lbug).
With a `weight` = 0 property (INT32, like To.weight) on `Of` and `HasAnnotation` it works (toy3.lbug).
GOTCHA found: with `weight INT64` on Of/HasAnnotation and `To.weight INT32`, LadybugDB 0.22.0 silently returns garbage costs (e.g. 73014444117 = 17*2^32+85, and 94 instead of 134). Types must match.
Experiment: copies of dbs/covid_000256g / 002048g .lbug into A_exp/c*_w.lbug (dbs/ untouched), `ALTER TABLE Of/HasAnnotation ADD weight INT32 DEFAULT 0` + SET 0. Query A_exp/lbug_back.cypher (same filter as current; bound `3..:MAXDEPTH` because the first two hops are HasAnnotation and Of; trivial-path part unchanged).
RESULT: all 19 instances x 2 graphs (short/long/no_path x both orientations + trivial gp01>gp01) give the same output as duckdb20 (A_exp/ref256.txt, ref2048.txt vs back256.txt, back2048.txt). Times 0.11-0.68 s (covid 256), 0.12-2.95 s (covid 2048). Current query: covid 2048 TIMEOUT (900/7200 s) on short and long in 11-11 run.
Note: it is still a one-sided full search (no early stop, explores everything reachable backward from :RIGHT), but ONE search instead of |:LEFT states| searches.
Proposal needs: an export/schema change (weight 0 on Of and HasAnnotation in the LadybugDB export; or a dedicated Annotations->States rel with weight len(unitig) for a forward version) => user decision; the query's output does not change. Expressible in LadybugDB's own Cypher (WSHORTEST over a rel-table union).
Option without schema change: none found (undirected multi-table pattern would allow To backwards; rel filter can't see direction).
E2 addenda:
- LadybugDB 0.22.0 built-in algorithms (strings on tools/lbug-0.22.0/lbug): PROJECT_GRAPH, PROJECT_GRAPH_CYPHER, PAGE_RANK, WEAKLY/STRONGLY_CONNECTED_COMPONENTS(_KOSARAJU), K_CORE_DECOMPOSITION; path modes SHORTEST, ALL SHORTEST, WSHORTEST, ALL WEIGHTED SHORTEST. No SSSP/Dijkstra procedure => no GDS-like route; WSHORTEST is the only weighted tool.
- SCOPE: E2 flips the covid lbug TIMEOUTs (:LEFT gene = thousands of states). It does NOT help human/wheat/barley, where :LEFT/:RIGHT are single exons (few states): cost there is one full WSHORTEST exploration (wheat 2D no_path 4,896 s, 3B long 2,211 s stay). barley/covid 32768 lbug = export OOM.
- Separate finding: LadybugDB silently returns wrong costs when the rel tables of a WSHORTEST union have weight properties of different integer types (INT32 vs INT64): engine bug, worth an upstream report; relevant if the export adds weights.
E1 addendum: sink variant on all 19 instances (inst.txt) x covid 256 and 2048: identical outputs to duckdb20 (A_exp/sink000256.txt, sink002048.txt vs ref*.txt), 0.11-1.3 s each.
Causal link: current cost ~ |:RIGHT states| (one lane each, same source). Short covid pairs have big :RIGHT (gp02 1,283 unitigs, gp05 187, gp03 443 at 2048; symmetric orientation puts gp01 = 7,179 unitigs on the right) while the 11-11 long pair gp01>gp11 had 45 => "short slower than long". With <symmetric> (since 11-13) the long group also gets gp11>gp01 (14,358 lanes: 194 s on laptop covid 2048).

### Mismatch sweep (all 2026-11-1* runs' mismatches.log)
Every reachability mismatch is QLever returning 0 rows (old maxDepth-10 file) on long pairs and on covid 8192 short; all other engines agree with one another in every block. No wrong answer from lbug/neo4j/duckpgq/duckdb/.py.

### E3 QLever, CURRENT .qlever.sparql (never measured in a recorded run), laptop covid 256, -m 4014 MB, 30 s timeout
- Index has the materialized view `directannot` (viewinfo: ?annotfullname ?port from port :unitig/:annotation/:annotationFullname), built by export_dbs/export_qlever.sh:71.
- QLever 0.6.0 PathSearch supports ONLY `allPaths` (binary string ". Supported Algorithms: <allPaths>."; args source, target, start, end, pathColumn, edgeColumn, edgeProperty, algorithm, cartesian, numPathsPerTarget, maxDepth). No weighted/unweighted shortest algorithm => the query must enumerate paths and take MIN.
- Results (A_exp/qlever256.txt): short [Gene] 6/6 correct, 0.13-0.18 s; no_path [Gene] 6/6 correct (empty), 0.12-0.15 s; long [None] 6/6 FAIL: 5 x "Tried to allocate 42768 B, but only 8712 B were available" (QLever memory limit, ~1 s) and 1 x timeout (gp10>gp04, 30 s). trivial gp01>gp01 returns EMPTY but the answer is 31 (all other engines 31): the QLever query has no trivial-path branch (other files have `trivial`). Not in the .params (pairs sharing a unitig avoided), so no recorded mismatch, but it is a semantic gap.
- Consequence: the 11-11 QLever cells (maxDepth 10) are stale in both directions: with MAXDEPTH, long/unblocked instances blow up (all simple paths), likely OOM on every graph; human no_path pairs (giant exon-free component reachable) probably too.

### E4 Neo4j _gds, laptop covid 2048 (heap 3.7 GB, pc 2.3 GB), A_exp/neo4j_exp.py, A_exp/neo4j2048.txt
- Index `annotations_fullname` on Annotations(fullname) exists (also _id, _type): the :LEFT/:RIGHT lookup is indexed. OK.
- Blocked states (Gene) on covid 2048: 20,508 of 40,448.
- Cold first query: full _gds 1.84 s; projection only (filtered Cypher aggregation + drop) 0.75 s (projectMillis 218); unfiltered Cypher aggregation 0.27 s; native projection 1.98 s (first call, GDS warm-up); full _gds again 0.26 s. Covid 2048 is too small to separate costs; on the cluster, _gds times are flat across instances of a graph (covid 2048 4.1-4.2 s, chr01 122-130 s, wheat 2D 2,005-2,010 s, 3B 3,854-3,896 s) => cost is the per-query whole-graph Cypher projection (every To edge with two EXISTS subqueries, Community Cypher runtime = single-threaded), not Dijkstra. Inference, not measured at scale.
- Dijkstra source->sink from a virtual source/sink in the projection is the right algorithm (one search, stops at sink). Nothing better in GDS 2.13 for weighted s-t (A* needs coordinates; Yen = k paths; delta-stepping = all targets).
- Failures: wheat 2D/3B short = TIMEOUT because the short group timeout (15 min in 11-11, 30 min in configs/benchmark_full.toml now) is below the projection time (33-65 min); same effect for qlever(old) wheat short and nx_sqlite_signed_ram's whole-graph copy. A per-graph fixed cost meets a group timeout sized for "short paths".
- barley _gds long/no_path OOM: server died (errors.log of 2026-11-12-03-07-52-UTC-oar7015937: "the Neo4j server died", -XX:+ExitOnOutOfMemoryError). environment.log: heap=24600m pagecache=28700m (neo4j-admin recommendation for 65.5 GB). The GDS projection (211M states, ~660M To rels + weights, plus Cypher-aggregation buffers) lives on the HEAP; the page cache gets more than the heap. For GDS queries a larger heap (31g max for compressed oops; or above) and a smaller page cache would be the GDS-recommended split. => sizing/fairness proposal (user decision; .agents/benchmark.md:192-215 records the recommendation rule but no GDS-specific reasoning). Confidence medium-low that it flips barley (projection size estimate ~15-25 GB, close to 24.6 GB).
- Possible cheaper Cypher projection (compute the blocked/RIGHT state sets once, test membership instead of 2 EXISTS per edge): not measurable at laptop scale; speculative, not proposed strongly.

### DuckPGQ functions (9c11bc192a on DuckDB 2.0.0, duckdb_functions())
Path-related: cheapest_path_length (weighted, batched Bellman-Ford), shortestpath (unweighted), reachability, create_csr_*, get_csr_*, delete_csr, pagerank, weakly_connected_component. cheapest_path_length is the only weighted one: no bidirectional/early-stop variant. So the sink fix (E1) is the whole improvement available; the BF runs to fixpoint (no pruning by best-so-far), which on human/wheat makes it a full one-sided exploration (wheat 900-2270 s).

### E5 .py (nx_sqlite_signed / _ram) memory
- 11-11/11-12 cells (wheat, barley) ran the .py from before 36b5dce (2026-11-13 18:51, bidirectional Dijkstra): stale. Laptop runs since are all fine (covid 256/2048).
- Current .py caches `unitig(node)` with an unbounded functools.cache: value = (set of labels, set of types, int). sys.getsizeof: ~956 B per entry (two sets of 216 B each + tuple + dict slot), strings shared. Measured (A_exp/py_mem.py) on covid 2048 gp11>gp01 [None]: cache holds 18,503 of 20,224 nodes; max RSS 50 MB (nx_sqlite) / 94 MB (_ram).
- Extrapolation (inference): a long/no_path instance on barley (105.8M nodes, giant exon-free component = most of it) touches tens of millions of nodes => cache alone ~1 KB x 50-100M = 50-100 GB, over the 64 GiB cap; dists/seen dicts add ~100 B per state (x2 dicts, ~2 states per node). So barley's .py OOM (and possibly wheat 3B's under the current .py) is plausibly due to the per-node Python-set cache, not to networkx's algorithm. Proposal: cache only (is_right, is_blocked, length) as a small tuple of bools/int, or bytearray/array per node id (same semantics, pure implementation). Even then dicts of ~200M states ~40 GB: borderline on barley. Confidence: medium (memory model), not run at scale.
- nx_sqlite_signed_ram OOM on wheat 3B/barley = full copy of the graph into Python dicts (engine definition; known), not a formulation issue of this query.

### E6 Virtuoso (copies of the .virtuoso dirs in A_exp/, since the server has no read-only mode; laptop tn_max_memory ~2.4 GB)
Options checked (Virtuoso docs knowledge, not re-fetched): OPTION(TRANSITIVE) has T_SHORTEST_ONLY (fewest STEPS), T_DISTINCT (one row per reached node, BFS-like), T_MIN/T_MAX (step bounds), T_DIRECTION 1/2/3 (3 = both directions, i.e. bidirectional meet, still in steps), T_STEP('step_no'/'path_id'/var), T_NO_CYCLES, T_END_FLAG. None minimises a SUM of a per-node weight => enumeration of simple paths is the only exact SPARQL formulation; it grows exponentially, so raising tn_max_memory (known, decided: 0.25 of RAM) cannot flip long/unblocked instances.
Idea tested: guard = a T_DISTINCT reachability subquery (:LEFT ports -> any :RIGHT port under the same edge filter) joined first, FILTER (?reach > 0), so that no_path instances can return early (A_exp/virt_guard.sparql). Covid 256 (A_exp/virt256.txt): same outputs on 6 instances (no_path empty, short 74/134); no_path already fast in orig (0.04-1.4 s) so no gain visible; long [None]: orig OOM at 47 s, guard runs to 60 s timeout (enumeration still runs after a positive guard, as expected).
Covid 2048 (A_exp/virt2048.txt, 120 s timeout, tn_max_memory ~2.2 GB on the laptop):
| instance | orig | guard |
|---|---|---|
| gp01>gp11 [Gene] no_path | OOM (transitive temp memory) 18.6 s | empty, 0.14 s |
| gp11>gp01 [Gene] no_path | empty, 67.9 s | empty, 0.10 s |
| gp04>gp10 [Gene] no_path | empty, 0.06 s | empty, 0.06 s |
| gp01>gp02 [Gene] short (path exists) | OOM 17.8 s | OOM 17.1 s |
=> The guard makes Virtuoso answer no_path instances (exact, same output: empty) by one T_DISTINCT reachability search; Virtuoso evaluates it first and skips the enumeration. It cannot help instances with a path. Pure formulation change, same output; expressible in SPARQL + Virtuoso's TRANSITIVE option. Not tested at human/wheat scale (no exports locally): there T_DISTINCT over the giant exon-free component (1.26M states on chr21, tens of millions on wheat) must fit in tn_max_memory (10.5 GB on the cluster); plausible for human, unknown for wheat/barley.
Other option (user decision; "engine's own language"?): a Virtuoso/PL stored procedure running Dijkstra over the RDF quads (procedures are Virtuoso's SQL dialect, not SPARQL).

## Ranked findings
Ranking criterion: number of failure/timeout cells plausibly flipped (or wrong/misleading recorded cells), then unfairness size.

1. LadybugDB: one WSHORTEST search per :LEFT state; can be ONE backward search from the :RIGHT Annotations node. [flips cells]
   - Evidence: queries/reachability_between_annotations/reachability_between_annotations.lbug.cypher:6 starts `WSHORTEST` at `(s:States)` = every :LEFT state (covid 2048 gp01: 14,358 states); .agents/queries.md gotcha "WSHORTEST runs one search per source node". 11-11 runs: lbug TIMEOUT on covid 512 short, 2048 short+long, 8192 all three; 2048 no_path 4,353 s; covid 128 120-247 s; laptop 2026-11-16 covid 256: several TIMEOUT (300 s). Human (single-exon :LEFT) fine: 0.6-34 s.
   - Proposal: `(:Annotations {fullname: :RIGHT})<-[path:HasAnnotation|Of|To* WSHORTEST(weight) 3..:MAXDEPTH (r, n | WHERE <same filter>)]-(s:States)-[:Of]->(su:Unitigs)-[:HasAnnotation]->(:Annotations {fullname: :LEFT})`, answer len(su) + cost(path) (A_exp/lbug_back.cypher). Requires `weight` (INT32, = 0) on `Of` and `HasAnnotation` in the LadybugDB export (without it: `unordered_map::at: key not found`).
   - Verified: covid 256 + 2048, 19 instances each (both orientations, all groups, trivial): 38/38 outputs equal duckdb20's; 0.11-2.95 s (orig > 60 s on covid 256 gp01>gp02).
   - Expressible in LadybugDB Cypher: yes. Semantics/output: unchanged. Needs: export/schema change (user decision); Neo4j shares the property-graph schema (adding a property to two rel types is harmless there).
   - Caveat (depth bound): `3..:MAXDEPTH` spends two hops on HasAnnotation and Of, so the cap on To hops becomes MAXDEPTH-2, while a simple signed path can have MAXDEPTH-1 To edges; `3..:MAXDEPTH+2` would hit the binder error since the runner sets var_length_extend_max_depth to exactly MAXDEPTH (utils/execution.py:366). So adoption also needs a runner change for this file (user decision). No measured instance is affected. Untested on human (expected same cost as now: single-exon :RIGHT).
   - Scope: covid (gene annotations with thousands of states). Does not help human/wheat (wheat 2D no_path 4,896 s, 3B long 2,211 s stay: one full exploration). Confidence: high.

2. Virtuoso: a T_DISTINCT reachability guard answers no_path instances instead of OOM. [flips cells]
   - Evidence: reachability_between_annotations.virtuoso.sparql:26 (OPTION(TRANSITIVE ... T_STEP('path_id') ... T_NO_CYCLES)); errors.log "Exceeded 10989076480 bytes in transitive temp memory" on every non-trivial instance (covid 2048/8192 incl. no_path, human chr21/chr01 no_path, wheat no_path). Query enumerates simple paths (`T_STEP('path_id')`, T_NO_CYCLES) even when no path exists.
   - Proposal: A_exp/virt_guard.sparql: a first conjunct `{SELECT (COUNT(*) AS ?reach) ... OPTION(TRANSITIVE, T_IN(?gs), T_OUT(?go), T_DISTINCT, T_MIN(0), T_DIRECTION 1) FILTER EXISTS {?go ... :RIGHT}} FILTER(?reach > 0)`.
   - Verified: covid 2048 gp01>gp11 [Gene]: OOM -> empty in 0.14 s; gp11>gp01: 67.9 s -> 0.10 s; matches the original (and duckdb20) on every instance both versions completed (6 on covid 256, 2 on covid 2048), and completed one the original OOMed on (empty, as duckdb20); instances with a path unchanged (still OOM).
   - Expressible: yes, SPARQL + Virtuoso TRANSITIVE. Semantics: unchanged. Confidence: high on covid; medium on human/wheat (T_DISTINCT over the giant component must fit tn_max_memory).
   - Long/short instances with a path cannot be fixed in SPARQL (no weighted transitive option; T_SHORTEST_ONLY counts steps). Only exact alternative: a Virtuoso/PL Dijkstra procedure (user decision whether that counts as the engine's language). Raising tn_max_memory cannot help (exponential).

3. QLever: recorded cells are of an old query, and the current one enumerates all paths (OOM on long) and misses the trivial path. [misleading cells / wrong answers]
   - Evidence: 11-11 runs ran a file with `pathSearch:maxDepth 10` (results/.../query/...qlever.sparql) => 0 rows on every long pair and covid 8192 short (all reachability mismatches in all mismatches.log are QLever's 0 rows; every other engine agrees everywhere). The current file (view:directannot-port, maxDepth :MAXDEPTH) was never run in a recorded run. QLever 0.6.0 PathSearch accepts only `allPaths` (binary string). Laptop covid 256 (A_exp/qlever256.txt): short and no_path correct and fast (0.12-0.18 s); long [None] 6/6 fail ("Tried to allocate ... B, but only ... B were available" in ~1 s, one 30 s timeout); gp01>gp01 returns empty vs 31 elsewhere (no trivial branch).
   - Proposal: rerun QLever with the current file before drawing conclusions; record that weighted shortest paths are not expressible in QLever 0.6.0 SPARQL (enumeration only) - candidate for `# <not_expressible>`-like treatment of the long group or a note (user decision); add a trivial-path branch (changes the file's output to match the spec: user decision under the query-semantics guardrail). A reachability guard like Virtuoso's needs a transitive path over a filtered relation, which QLever property paths cannot express (untested idea: pathSearch with numPathsPerTarget 1).
   - QLever's `-j 8` is the number of simultaneous queries (qlever-server --help), not a thread cap: no uneven thread limit there.
   - Confidence: high (facts), the at-scale outcome of a rerun is a prediction (OOM on long everywhere).

4. DuckPGQ: one Bellman-Ford lane per :RIGHT vertex, all from the same source; a virtual sink gives one lane. [unfairness ~10-650x; likely flips cells in the next full run]
   - Evidence: reachability_between_annotations.duckpgq.sql:38-46 (`cheapest_path_length(..., source, idx) ... FROM query_vertices WHERE is_right`). 11-11: covid 32768 short 362 s (duckdb20 0.6 s), 8192 short 70 s vs long 23 s ("short slower than long" because short :RIGHT genes are big: gp02 1,283 unitigs at 2048 vs gp11 45). Since <symmetric>, long also runs gp11>gp01 (:RIGHT = gp01): laptop covid 2048 194 s; at covid 32768 that may exceed the 3 h long timeout.
   - Proposal: A_exp/duckpgq_sink.sql (edges r -> sink weight 0 for :RIGHT vertices; one call source->sink).
   - Verified: covid 256 + 2048, 19 instances each: 38/38 equal duckdb20's; gp11>gp01 [None] 193.6 s -> 0.30 s, gp02>gp01 11.2 s -> 0.14 s.
   - Scope: measured cost ~1 unit per 22-48 lanes (2,566 :RIGHT states -> 53x, 14,358 -> 645x), so the sink matters only when |:RIGHT states| is in the hundreds or more: covid genes. Single-exon :RIGHT (human, wheat) gains about nothing; wheat DuckPGQ times (900-2,270 s) will not drop.
   - Expressible: yes, same DuckPGQ functions. Semantics: unchanged. Confidence: high. (DuckPGQ has no other weighted path function: cheapest_path_length only; no early stop/bidirectional.)

5. Neo4j _gds: per-query whole-graph Cypher projection + memory split. [barley 2 OOM + wheat/barley short TIMEOUTs]
   - Evidence: _gds times flat per graph (projection-dominated): chr01 122-130 s, wheat 2D 2,005-2,010 s, 3B 3,854-3,896 s; wheat short TIMEOUT only because the short group timeout (15 min then, 30 min now: configs/benchmark_full.toml) < the projection. barley long/no_path: "the Neo4j server died" (ExitOnOutOfMemoryError) with heap=24600m, pagecache=28700m (environment.log): the projection lives on the heap, which gets less than the page cache.
   - Proposals (user decisions): (a) for GDS, size the heap up (31g or more) and the page cache down; (b) acknowledge that a group timeout sized for short paths fails engines with a per-query whole-graph setup (Neo4j GDS projection, nx_sqlite_signed_ram copy) regardless of path length, or time those setups separately; (c) speculative: a cheaper projection (blocked/:RIGHT state sets computed once instead of two EXISTS per edge), unmeasured at scale.
   - Edition limits (not benchmark config): Neo4j Community's Cypher runtime is single-threaded (it builds the Cypher-aggregation projection) and GDS Community caps concurrency at 4; they explain the projection times.
   - Index on Annotations(fullname) exists (checked). Dijkstra virtual source->sink is the right GDS algorithm. Confidence: medium (memory), high (timeout mechanism).

6. .py: unbounded per-node cache of Python sets (~1 KB/node) likely drives barley's OOM. [barley 2 OOM cells]
   - Evidence: reachability_between_annotations.py:24 `@cache def unitig` returns (set, set, int), ~956 B per entry; covid 2048 unblocked caches 18,503/20,224 nodes. Barley 105.8M nodes, giant exon-free component => tens of GB of cache alone. 11-12 barley cells predate the bidirectional Dijkstra (stale anyway).
   - Proposal: cache (is_right, is_blocked, length) compactly (tuple of bools/int or arrays by node id). Pure implementation, same output. Confidence: medium (extrapolated, not run at scale); dists/seen dicts (~40 GB for 200M states) may still OOM.

7. DuckDB: the two-sided variant (on trial) is the candidate to flip duckdb15's wheat long/no_path TIMEOUTs (7200 s); unmeasured on wheat, the next full run will show it.
   Export failures, not query failures (from CONTEXT caveat, checked): barley duckdb15/20/duckpgq (keyless export since: should flip on rerun), barley lbug/virtuoso/qlever, covid 32768 lbug/virtuoso/qlever.

8. LadybugDB 0.22.0 bug: WSHORTEST over rel tables whose weight properties have different integer types (INT32 and INT64) returns wrong costs silently (e.g. 73014444117 = 17*2^32+85; 94 instead of 134). Relevant if finding 1 is adopted (use INT32 like To.weight); worth an upstream report. Confidence: high (reproduced).

9. Known, decided, nothing new: SQLite walk enumeration; Neo4j _all path enumeration; DuckDB Dijkstra variants archived; .py alternation vs smaller-side archived; Virtuoso tn_max_memory sizing.
