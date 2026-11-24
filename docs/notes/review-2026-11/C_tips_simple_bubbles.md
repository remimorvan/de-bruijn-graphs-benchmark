# Review C: tips and simple_bubbles

STATUS: DONE (ranking written; summary sent to team-lead)

## 1. Spec (docs/queries.md)
- tips: all unitigs with a unique neighbour (docs/queries.md:9-10). SQL/Cypher/.py count *edges* (degree 1 in the symmetric `edges` table, = sum of the 2 states' out-degrees); SPARQL counts DISTINCT neighbour unitigs (UNION of both directions). Not the same definition when a node has 2 edges to the same neighbour (different signs) -> potential semantic difference, see 4.
- simple_bubbles: x->y->z, x->y'->z in the signed graph, |y|=|y'|=2k-1, y<y', x<=z (node ids), x,y,y',z pairwise distinct signed nodes.
- `edges` is symmetric (covid 2048: 58,633 rows, only 1 without its reverse = a self-loop). RDF: one `:successor` triple per `edges` row, so also symmetric. IRIs zero-padded (`unitig_00001`), so STR() comparisons = numeric order (current encoding since 2026-11-12, f2c8dad; the 11-11 runs used BIND(xsd:integer(STRAFTER(...))) instead).

## 2. Query files per engine (current vs as-run in 11-11 runs)

## 3. Failures observed (time.csv / errors.log)
Timeouts: tips 900 s, simple_bubbles 3600 s. Machines: wheat 2D/3B, human, covid on grvingt (Xeon Gold 6130, 2017); barley on granite-9 (EPYC 9355): cross-graph comparisons confounded by machine.
Graph sizes: wheat 3B 39.6 M nodes / 122.8 M edges (rows of symmetric `edges`); barley 105.8 M / 331 M; human chr21 0.7 M / 2.2 M.

| graph | tips fails | simple_bubbles fails |
|---|---|---|
| wheat 3B (oar7015185) | neo4j TIMEOUT, virtuoso TIMEOUT, nx_ram OOM (SIGKILL) | duckpgq TIMEOUT, neo4j TIMEOUT, lbug OOM (buffer pool full), nx_ram OOM, qlever OOM ("Tried to allocate 1.6 GB, but only 1.3 GB were available") |
| wheat 2D (oar7015186) | neo4j TIMEOUT (virtuoso 445 s, ok) | duckpgq TIMEOUT, lbug OOM (buffer pool full); neo4j 3349 s (just under 3600), qlever 2075 s |
| human chr21 / chr01 | - | duckpgq OOM (SIGKILL, no message) |
| barley (granite) | export failures for duckdb*/duckpgq/lbug/virtuoso/qlever; neo4j tips 718 s ok, nx_ram OOM | neo4j TIMEOUT, nx_ram OOM |

Reference times wheat 3B: tips duckdb20 1.8 s, sqlite 37.5 s, lbug 43 s, qlever 107 s, nx 163 s; simple_bubbles duckdb 29 s, nx 144 s, sqlite 688 s, virtuoso 889 s.
As-run query diffs vs current: only simple_bubbles.{qlever,virtuoso}.sparql changed (11-12: BIND(xsd:integer(STRAFTER(STR(?x),'_'))) -> STR(?x) comparisons on zero-padded IRIs). The qlever OOM above was with the old BIND version.

## 4. Per-engine analysis
### tips
**Disk confounder (environment.log).** wheat runs: db dir on `/dev/sda5`, `media rotational` (grvingt HDD, oar7015186 environment.log:164-166); barley: `/dev/nvme0n1p5` (granite). Neo4j tips: chr01 (3.8 M nodes, store 3.7 GB) 46 s; wheat 2D (20.9 M nodes, store 17.3 GB) TIMEOUT 900 s; barley (105.8 M nodes, store 351 GB, 5x wheat 2D) 718 s on NVMe. So the wheat Neo4j tips timeouts are mostly cold random reads on a spinning disk, not the formulation. Engines whose plans do random record access (Neo4j, Virtuoso, on-disk networkx) pay this; DuckDB's sequential column scans do not. Store sizes: Neo4j wheat 3B 31.8 GB > pagecache 28.7 GB.

**Neo4j tips plan (PROFILE, covid 2048, C_exp/neo_tips.out).** Current `tips.cypher`: NodeByLabelScan Unitigs -> Expand Of -> Filter States -> Expand(All) To -> **Filter anon_3:States (one target-node record read per edge, 58,633 db hits)** -> OrderedAggregation. 437,795 db hits. Variant `MATCH (x:Unitigs)<-[:Of]-(s:States) WITH x, sum(COUNT { (s)-[:To]->() }) AS degree`: planner uses `getDegree`, no target-node read: 221,449 db hits (-49%), same 60 rows. Variant from `States` only (`WITH s.node AS n, sum(COUNT{(s)-[:To]->()})`): 121,345 db hits, but EagerAggregation keyed by property (2.2 MB here, would be ~GBs on wheat). The saving that matters on HDD: no random read of the *target* node record per edge (the source side is already in chain order). Same output (counts edges, as now). Expressible in Cypher 5 / Neo4j 5.26. Semantics: identical (same edge count; `()` target vs `(:States)` target is equivalent since To only links States) -> plan-only, but per guardrail it changes the "algorithm" of the query text, so ask user.
Neo4j Community runs SLOTTED runtime, single-threaded (parallel runtime is Enterprise-only): 1 of 32 threads. Known limitation of the edition, worth stating in the paper.
### simple_bubbles
**Neo4j (PROFILE covid 2048, C_exp/neo_sb.out; 548 rows in all three variants).** Current `simple_bubbles.cypher`: `(g:GraphInfo)` is a disconnected pattern, planned as a **CartesianProduct at the top of the plan**, so the length filter `SIZE(y1u.sequence) = 2*g.k-1` runs *last*, after every 2-hop diamond has been enumerated: 19,732 rows at the y1/y2 pairing stage, 17,096 into Expand(Into), 550 before the length filter; 1,304,901 db hits; also expands Of -> Unitigs for both middles to read `node` and `sequence`.
Variant A (k bound first, length via the existing `To.weight` = target length - (k-1), so `weight = k` <=> |y| = 2k-1; ids from `States.node`): `MATCH (g:GraphInfo) WITH g.k AS k MATCH (x:States)-[e1:To]->(y1:States)-[:To]->(z:States), (x)-[e2:To]->(y2:States)-[:To]->(z) WHERE e1.weight = k AND e2.weight = k AND ...`: 441,956 db hits (3x fewer), 971 rows at the pairing stage (20x fewer), 1,171 into the z expand (vs 30,488), no Unitigs/sequence reads at all. Variant B (same, split into three MATCH clauses): 470,463, same shape.
On covid the reduction is ~20-30x on intermediate rows; the ratio grows with the share of unitigs that are not 2k-1 long. Needs the user's OK: reads `To.weight` and `States.node` instead of `Unitigs.sequence`/`Unitigs.node` (same output by the schema's definition of weight). A milder variant keeping sequence: just bind `k` first (`MATCH (g:GraphInfo) WITH g.k AS k`) so the planner can filter on SIZE early (not profiled).

**LadybugDB 0.22 (PROFILE covid 2048, C_exp/lbug_sb*.out, parser C_exp/parse_lbug.py; 548 rows each).**
- Current `.cypher` (lbug_sb1): same problem as Neo4j: `CROSS_PRODUCT` with GraphInfo then `FILTER SIZE(y?u.sequence) = 2*g.k-1` at the top. Below it: HASH_JOIN_BUILD of 141,895 rows (2.4x |To|, payloads x,y1u,y1,z,z.node), another of 88,412, 58,557, and two `QUERY_PRIMARY_KEY_LOOKUP` on Unitigs fetching `sequence` for 44,205 rows each. All 2-hop diamonds are materialised in hash tables before the length filter. Scaled to wheat 3B (|To| = 122.8 M) the largest build alone is ~300 M rows x 6 ids: consistent with "buffer pool is full" (pool 43,690 MiB) on wheat 2D and 3B.
- Variant A (bind `WITH g.k AS k`, filter on `e.weight = k`; lbug_sb2): LadybugDB turns `e1.weight = k` into a hash join on k at the *top* of the plan, so nothing is filtered early: still HASH_JOIN_BUILD 98,097 rows. No gain.
- Variant with literal `31` (lbug_sb3): `FILTER EQUALS(e1.weight, 31)` pushed onto the To scans: largest build 17,856 rows (8x smaller than now), no Unitigs lookups, no sequences read.
- Split MATCH clauses with `WITH ..., k` (lbug_sb4): the last pattern `(y1)->(z)<-(y2)` is planned on its own and builds 98,097 rows. Worse than sb3.
=> For LadybugDB, k must be a constant at plan time for the length filter to be pushed down. Options: a `:K` parameter in `simple_bubbles.params` (one row per graph, k = 31 everywhere today), or a literal. Either changes the query text of every engine sharing the file (user decision); semantics unchanged as long as `:K` equals graph_info.k.

**DuckPGQ simple_bubbles: a cross product of the middles (EXPLAIN ANALYZE, C_exp/pgq_sb_256.txt).** On covid 256 the plan joins the length-filtered `y` vertices with the length-filtered `yp` vertices on `secondpath > firstpath` **alone** (no equi-condition): 3,252 x 3,252 states -> **5,284,500 rows**, then 5,572,134 after joining an edge table, for a 130-row answer. Peak RSS 680 MB on covid 256 vs 38 MB for DuckDB's `simple_bubbles.sql` on the same graph. On covid 2048 the optimiser happens to pick the x-first order (57 MB). The pair (y, y') is linked by an equality only through x and two edge tables, but by the inequality `firstpath < secondpath` directly; with small estimates after the length filter, DuckDB takes the inequality join. Quadratic in the number of (2k-1)-long states: explains duckpgq OOM on human chr21/chr01 (DuckDB 0.45 s / 1.4 s) and TIMEOUT on wheat. Not a DuckPGQ limitation; a join-order trap of this formulation.

DuckPGQ rewrites tested (C_exp/pgq_v*.sql; sorted-output sha identical to the current query on both graphs; wall time / peak RSS):

| file | covid 256 | covid 2048 |
|---|---|---|
| current `simple_bubbles.duckpgq.sql` | 0.41 s / 679 MB | 0.10 s / 56 MB |
| v1: length test inside `MATCH ... WHERE y.length = 61` | 0.38 s / 678 MB | **5.1 s / 6,225 MB** |
| v2: one path pattern x->y->z (length + distinctness filtered) in a CTE, self-joined on (xid, zid), `p.mid < q.mid` | **0.10 s / 52 MB** | 0.10 s / 55 MB |
| v3: same two patterns, reordered from y | 0.41 s / 680 MB | 0.10 s / 56 MB |

v2 is the only robust one: the pairing is an equi-join on (x, z), so no plan can pair middles without x. It still matches in SQL/PGQ (a single 2-edge path pattern); the pairing moves into SQL, as the current filters already are. Caveat: the user dropped a "hybrid" bicoloured query because it measured DuckDB rather than DuckPGQ (.agents/queries.md:510-514); here the graph pattern is still matched by GRAPH_TABLE, but the user should decide whether a self-join outside GRAPH_TABLE is acceptable. Semantics unchanged (same rows); query text changes -> user decision.

**QLever simple_bubbles (wheat 3B OOM, oar7015185 errors.log:116ff, parsed into C_exp/qlever_3B_sb_err.json).** Runtime tree of the failed query (old BIND version, same join pattern as now): `Filter(STRLEN... && ...)` over `Cartesian Product Join` with `:GraphInfo :k ?k` at the **top**; below it the joins of all 2-hop diamonds without any length filter: Join on ?tgtport 368,252,819 rows x 9 cols, `Sort (internal order) on ?srcport ?secport` 368 M rows fully materialised, then the MultiColumnJoin failed allocating 1.6 GB with 1.3 GB left of `-m 43668MB`. So the 4-way diamond is fully enumerated (3x |successor|) before any length test.
Local test, covid 256 QLever (C_exp/ql/*.sparql, plans in C_exp/ql/plans_256.txt; all 130 rows, same sorted sha `d8da62bdf1`; covid 2048's local .qlever index is stale for QLever 0.6.0 and does not load):
- sb0 = current file: length filter at the top (after Cartesian with ?k), largest intermediate 30,210 rows (2.1x |successor|).
- sb1 = filters split into separate FILTERs, ?k kept: the non-length filters move down, but the two STRLEN filters still sit above the Cartesian product; largest 19,889.
- sb3 = split FILTERs and `61` literal (no GraphInfo triple): `Filter(STRLEN(?seq) = 61)` sits directly on the `:sequence` IndexScan; largest intermediate 7,080 (4.3x less than now; on covid 256, 31% of unitigs are 2k-1 long, so the gain grows when fewer are).
=> Same root cause as Neo4j and LadybugDB: k read from the GraphInfo node/triple is joined as a 1-row Cartesian product that the planner puts last, and the length filter that depends on it comes last too. With k a constant, the filter is pushed to the scan. Also: one FILTER with `&&` over everything is applied only when *all* its variables are bound; separate FILTERs let QLever place each one early (sb1 vs sb0). Splitting the FILTER is pure formulation (no semantic change); replacing ?k by a constant needs the user (a `:K` parameter in `.params`, checked = graph_info.k). Export-side alternative: a `:length` xsd:int triple per unitig (schema change, cheaper than STRLEN on vocabulary strings).

**QLever / Virtuoso tips.** Plans (covid 256): tips0 = current: `Union` of both successor directions (2x |successor| rows) joined with `:unitig` twice, then GroupBy with COUNT DISTINCT. tips1 = `?port_u :unitig ?unitig . ?port_u :successor ?port_n` GROUP BY ?unitig HAVING COUNT(?port_n) = 1: one join, |successor| rows, same 16 rows/sha. The UNION is redundant because `:successor` is symmetric (one triple per row of the symmetric `edges`). COUNT(DISTINCT ?neigh) vs COUNT(edges): both give the same rows on every recorded graph (all engines agree in result.csv for all 10 graphs), but they are different definitions (a node with two edges to one neighbour); a version keeping the DISTINCT-neighbour semantics without the UNION: `?port_u :unitig ?unitig . ?port_u :successor ?port_n . ?port_n :unitig ?neigh` + `COUNT(DISTINCT ?neigh) = 1` (same semantics as now, given the symmetric export). For Virtuoso (tips TIMEOUT 900 s on wheat 3B, 445 s on 2D) halving the rows and dropping one join plausibly flips 3B; not measured (Virtuoso not run locally, see STATUS).

## 5. Experiments (EXPLAIN on local covid exports)
All in C_exp/. Output equality (sorted rows, sha1 prefix) on covid 2048, simple_bubbles: LadybugDB current = LadybugDB literal-31 weight variant = Neo4j current = Neo4j weight variant (`WITH g.k AS k`, C_exp/sb_weight.cypher) = DuckPGQ current = DuckPGQ v2 = `2bd3caf9cdc2`. QLever covid 256: all variants `d8da62bdf1` (130 rows); tips0 = tips1 (16 rows).
Virtuoso: run on a scratch *copy* of `dbs/covid_000256g_k31_f1.virtuoso` (90 MB) in C_exp/virt/, never on dbs/. covid 2048 QLever not run (stale index).

**Virtuoso profile() on covid 256 (C_exp/virt/prof_all.out; all variants same rows/sha: tips 16 rows, bubbles 130 rows):**

| query | random lookups | sequential | time |
|---|---|---|---|
| tips0 = current (UNION + 2x `:unitig` + COUNT DISTINCT) | 54,698 | 28,574 | 24-28 ms |
| tips2 = no UNION, keeps COUNT(DISTINCT ?neigh) (same semantics given the symmetric export) | 24,733 | 14,287 | 16 ms |
| tips1 = no UNION, COUNT(edges) (SQL/Cypher/.py semantics) | 10,457 | 14,291 | 11-12 ms |
| sb0 = current simple_bubbles | 62,111 | 12,151 | 40 ms |
| sb3 = split FILTERs, literal 61 | 48,854 | 12,151 | 31 ms |

Random lookups are what a cold HDD pays for: tips2 halves them, tips1 divides them by 5.

**Hardware per graph (environment.log `hostname`, `media`):** covid and human on grappe (Xeon Gold 5218R, SSD); wheat 2D/3B on grvingt (Xeon Gold 6130, **rotational**); barley on granite (EPYC 9355, NVMe). Every graph size is thus confounded with a machine. chr01 (grappe, SSD) -> wheat 2D (grvingt, HDD), nodes x5.5, edges x5.4; tips time ratios: neo4j >19x (46.5 s -> TIMEOUT 900 s), lbug 15.6x, duckdb15 14x, duckpgq 9.8x, sqlite 8.5x, virtuoso 8.0x, qlever 6.6x, nx_ram 6.2x, nx 5.7x, duckdb20 4.3x. Neo4j (random record reads, single-threaded) is the most superlinear; consistent with HDD + cold cache, but CPU also differs, so not a clean measurement.


**nx_sqlite_signed_ram OOM (wheat 3B tips & bubbles, barley).** Not a query issue: the engine copies the whole signed graph into networkx dicts before the query (by design). From the 07b0e74 commit message, chr01 peak RSS ~4.5 GB for 7.6 M states / 12.1 M edges; wheat 3B is ~10x that (79 M states / 123 M edges) -> ~45-50 GB before dict-resizing peaks, at a 64 GiB cap: OOM is expected; wheat 2D (~5.5x) passed. The query (tips needs only degrees) cannot avoid the copy. Nothing to propose at query level; at most, sharing one empty edge-data dict across all edges in the copy (~8 GB less on 3B) -- engine change, not checked.

## 6. Ranked findings
Ranked by failure cells they could plausibly flip / unfairness. "Semantics" = does the output change. Every item is a proposal for the user; none applied.

### 1. DuckPGQ simple_bubbles pairs the middles by a cross product (4 cells: duckpgq OOM human chr21, chr01; TIMEOUT wheat 2D, 3B)
- Evidence: EXPLAIN ANALYZE covid 256 (C_exp/pgq_sb_256.txt): hash join on `secondpath > firstpath` only, 3,252 x 3,252 length-filtered states -> 5,284,500 rows, then 5,572,134, for 130 output rows; RSS 679 MB vs DuckDB `simple_bubbles.sql` 38 MB. DuckDB does chr21 in 0.45 s, chr01 1.4 s, where DuckPGQ is OOM (errors.log oar7015182:1 "killed by SIGKILL"). Quadratic in the number of (2k-1)-long states. Matches the DuckPGQ branch's own chr1 OOM/TIMEOUT (.agents/duckpgq.md).
- Proposal: `queries/simple_bubbles/simple_bubbles.duckpgq.sql` as one 2-edge path pattern x->y->z in GRAPH_TABLE (length and distinctness filtered), in a CTE self-joined on (xid, zid) with `p.mid < q.mid` (C_exp/pgq_v2.sql). Covid 256: 0.10 s / 52 MB (vs 0.41 s / 679 MB); covid 2048 unchanged; same sorted output on both. Moving the length test into MATCH ... WHERE (v1) made covid 2048 *worse* (6.2 GB).
- Expressible: yes, SQL/PGQ + SQL (the current query already filters outside GRAPH_TABLE). User decision: the pairing self-join is SQL outside GRAPH_TABLE; the user dropped a "hybrid" bicoloured query for measuring DuckDB rather than DuckPGQ (.agents/queries.md:510-514). Here the pattern match stays in PGQ.
- Semantics: unchanged (same rows). Confidence: high on the cause; high that v2 cannot hit the cross product (only equi-joins pair middles); not measured at scale.

### 2. k read from GraphInfo is a 1-row Cartesian product planned last, so the length filter runs after enumerating every 2-hop diamond (Neo4j, LadybugDB, QLever; 4-5 cells: lbug OOM wheat 2D, 3B; qlever OOM 3B; neo4j TIMEOUT 3B and barley; neo4j 2D at 3,349 s of 3,600)
- Evidence: QLever wheat 3B runtime tree (errors.log oar7015185:116ff): unfiltered diamond joins reach 368,252,819 rows x 9 cols, fully sorted, before `Filter(STRLEN ...)` over `Cartesian Product Join` with `:GraphInfo :k ?k` at the top; OOM at 42 of 43.7 GB. Same shape locally: Neo4j PROFILE (CartesianProduct with GraphInfo at the top, 19,732 rows at pairing, 1.30 M db hits); LadybugDB PROFILE (CROSS_PRODUCT at the top, hash builds of 141,895 / 88,412 rows = 2.4x / 1.5x |To|, plus Unitigs PK lookups fetching sequences for 44,205 rows x 2; extrapolated ~300 M-row build on wheat 3B vs a 43.7 GB pool -> "buffer pool is full").
- Proposals (per engine; outputs checked equal, sha `2bd3caf9cdc2` on covid 2048):
  - Neo4j: `MATCH (g:GraphInfo) WITH g.k AS k` first, then the diamond on States with `e1.weight = k AND e2.weight = k` (To.weight = target length - (k-1), so weight = k <=> length 2k-1) and `States.node` for ids (C_exp/sb_weight.cypher): 0.44 M db hits (3x fewer), 971 rows at pairing (20x fewer), no Unitigs/sequence reads.
  - LadybugDB: the `WITH g.k AS k` version does NOT help (k becomes a hash join at the top again, 98,097-row build). Only a constant k pushes `weight = 31` onto the To scans: largest build 17,856 (8x smaller), no sequence reads.
  - QLever (and Virtuoso): split the single `FILTER(... && ...)` into separate FILTERs (pure formulation; QLever applies a FILTER only when all its variables are bound) and make k a constant: `Filter(STRLEN(?seq) = 61)` lands on the `:sequence` scan; covid 256 max intermediate 30,210 -> 7,080 rows. Virtuoso: 62 k -> 49 k random lookups (it did not fail).
  - Uniform option for all: a `:K` parameter in `simple_bubbles.params` (one row per graph, = graph_info.k = 31 today) replacing the GraphInfo read in every file; or (see 3) a stored length.
- Expressible: yes in each engine. Semantics: unchanged if `:K` = graph_info.k (and weight is defined as now); but it changes what the queries read (guardrail: user decision).
- Confidence: high on the mechanism (seen at scale in QLever, profiled on all three); medium that it flips the wheat cells: the gain is the share of non-(2k-1) unitigs, 70% on covid 2048 (6,041 of 20,224 are 61-long), not measured on wheat.

### 3. The length test is given unevenly across engines (direct question of the lead)
- SQLite: covering index `nodes_length` on `(node, length(sequence))`, plan starts with it (EXPLAIN QUERY PLAN: `SCAN nodesabove USING COVERING INDEX nodes_length`). DuckPGQ: a stored `pgq_vertices.length` column (export_dbs/templates/duckdb_to_duckpgq.sql). DuckDB: `LENGTH(sequence)` on a column scan (cheap). Property graphs: an equivalent integer is stored (`To.weight`) but the Cypher ignores it, expands Of -> Unitigs and computes `SIZE(sequence)` on full strings. RDF: no length at all, `STRLEN` on vocabulary literals.
- Proposal: either (a) use what is there (To.weight in Cypher, item 2) and add a `:length` xsd:int triple per unitig in the RDF export (schema change, export_dbs/export_rdf.py) so SPARQL filters on an integer, or (b) state in the paper that SQLite/DuckPGQ get a precomputed length. Semantics: unchanged. Confidence: high (fact about the files).

### 4. Hardware confound: the wheat graphs ran on spinning disks (for rev-resources; affects how unfair the setup is)
- Evidence: environment.log `media rotational` (`/dev/sda5`) for wheat 2D/3B on grvingt; SSD (grappe) for covid/human; NVMe (granite) for barley. chr01 -> wheat 2D (x5.5 nodes): Neo4j tips >19x (46 s -> TIMEOUT), lbug 15.6x, sqlite 8.5x, virtuoso 8x, qlever 6.6x, nx 5.7x. Random-access engines under a cold start pay most. CPU differs too (5218R vs 6130), so not clean. Memory index: default cluster is grvingt since 2026-11-10 -> future runs keep this bias.
- Also for rev-resources: wheat 3B Neo4j store 31.8 GB > page cache 28.7 GB; LadybugDB pool and QLever `-m` ~43.7 GB each.
- Proposal: run all graphs on SSD/NVMe nodes, or record disk media in the paper's setup per graph. Semantics: none. Confidence: medium on attribution, high on the fact.

### 5. Virtuoso/QLever tips: redundant UNION + second `:unitig` join + COUNT DISTINCT (1 cell: virtuoso tips TIMEOUT wheat 3B)
- Evidence: Virtuoso profile covid 256: 54,698 random lookups now; 24,733 without the UNION keeping COUNT(DISTINCT ?neigh) (tips2); 10,457 with COUNT of edges (tips1). QLever plan: Union = 2x |successor| rows, then two joins. `:successor` is symmetric (one triple per row of the symmetric `edges`), so the UNION only duplicates. Virtuoso 2D 445 s x 1.87 (edge ratio, same machine type) ~ 830 s vs 900 s timeout: marginal, a 2x cut likely flips it.
- Proposal: tips2 (no semantic change, relies on the export's symmetry) or tips1 (aligns with SQL/Cypher/.py, see 7). Expressible: yes. Confidence: medium-high.

### 6. Neo4j tips: degree by expansion instead of getDegree (cells: neo4j tips wheat 2D, 3B; low-medium, disk-dominated)
- Evidence: PROFILE covid 2048: current Expand(All) To then `Filter anon_3:States` reads every target node record (58,633 db hits); 437,795 db hits total. `sum(COUNT { (s)-[:To]->() })` -> `getDegree`, 221,449 db hits; from States only (`WITH s.node AS n, sum(COUNT{...})`) 121,345 (aggregation on ~40 M keys fits the 24.6 GB heap).
- Same output; text change -> user decision. Single-threaded Community runtime and HDD likely dominate, so it may not flip the cells alone.

### 7. tips: edge count (SQL, Cypher, .py) vs distinct neighbours (SPARQL)
- Different definitions for a node with two edges to one neighbour; no mismatch observed on any recorded graph (all engines agree in result.csv on all 10). docs/queries.md says "a unique neighbour". User decision which one is meant; then align the other files.

### 8. `tips_2.sparql`: not run (no engine suffix); it uses another RDF schema with a precomputed `ex:total_degree`. Do not adopt: it would hand SPARQL a precomputed answer the other engines compute. Candidate for `_archive/` (user decision).

### Known / by design (not re-proposed)
- nx_sqlite_signed_ram OOM on wheat 3B and barley: the engine copies the whole graph into networkx dicts (chr01 ~4.5 GB peak -> ~45-50 GB on 3B, plus dict-resize peaks, at 64 GiB). Not a query issue.
- Neo4j Community: SLOTTED runtime, one thread per query (parallel runtime is Enterprise-only). Worth stating in the paper.
- covid 32768 lbug/virtuoso/qlever and barley duckdb*/duckpgq/lbug/virtuoso/qlever: export failures, not query failures.
