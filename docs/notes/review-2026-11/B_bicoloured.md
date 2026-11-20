# Review B: bicoloured_bubbles, every engine

STATUS: DONE (ranked findings in section 4)

## 0. Spec and implementations (what each engine runs)

## 0bis. Notes on spec/implementations
- Spec docs/queries.md:26-37. Output = EVERY simple (state-)path of each colour between endpoint pairs (s<t) that
  have both a top and a down path, one of them longer than an edge. Output size is itself unbounded a priori
  (exponential in cycles of single-coloured nodes). Disjointness is automatic (internal nodes top-only vs down-only).
- Every implementation (sql/py/lbug/neo4j) is a one-sided DFS/BFS from each endpoint state through single-coloured
  states, stopping at any endpoint. Paths in single-coloured region are short in practice (.agents/queries.md:186:
  covid 256 paths <= 10 edges).
- Engines at 11-11/12 runs: sqlite3/duckdb ran the TWO-SIDED SQL (diffed run query/ vs current: differs, bidirectional_search CTE;
  current one-sided since a1dd239, 11-16/17). lbug, neo4j _all/_gds and .py identical to current (diff empty).
- Runs had only ONE param instance per graph (hand-picked, gp02 etc.), repetition 1.

## 1. Results: status per run/graph/engine (time.csv, errors.log, export.csv)
Full runs 11-11/12 (64 GiB/32 thr), ms:
| graph | sqlite3 | duck15 | duck20 | lbug | nx | nx_ram | neo4j_all | neo4j_gds |
|---|---|---|---|---|---|---|---|---|
| covid128 | 1153 | 617 | 467 | OOM | 301 | 351 | 3239 | 5444 |
| covid512 | 6799 | 784 | 301 | OOM | 517 | 1636 | 4461 | 14626 |
| covid2048 | 29535 | 3163 | 813 | OOM | 2035 | 13240 | 14093 | 98853 |
| covid8192 | 100470 | 9114 | 2038 | OOM | 9407 | 96805 | 81106 | 851973 |
| covid32768 | 300772 | 23768 | 8293 | OOM(export) | 59969 | 551093 | 1055983 | TIMEOUT |
| chr21 | 47742 | 1927 | 1007 | OOM | 79960 | 13687 | 6321 | 49652 |
| chr01 | 35353 | 1264 | 885 | OOM | 1003 | 23617 | 5683 | 273133 |
| wheat2D | 49771 | 18915 | 12911 | OOM | 7444 | 147498 | 51420 | 2220807 |
| wheat3B | 78006 | 27949 | 28451 | OOM | 7331 | OOM | 51820 | 4088865 |
| barley1H | 233280 | OOM(export) | OOM(export) | OOM(export) | 2120 | OOM | 4988 | TIMEOUT |
- barley duckdb OOM: INHERITED (export.csv: duckdb export OOM 57398 MB peak; rows have empty repetition). Verified.
- lbug OOM is a REAL query failure on 8 graphs (covid 128-8192, chr21, chr01, wheat 2D/3B); covid32768 AND barley are
  export OOMs (export.csv barley: `lbug,200493,OOM,,65226,1`). Same subtraction for virtuoso/qlever: their exports
  failed on covid32768 (TIMEOUT) and barley (OOM), so at most 8 of their 10 cells each are reachable. errors.log covid128:
  "Buffer manager exception: Unable to allocate memory! The buffer pool is full" with buffer pool 43690 MiB (-d),
  environment.log:136. covid 128 .lbug file is 7.9 MB -> 43 GiB filled by a 7.9 MB graph = algorithmic.
- virtuoso/qlever NOT_IMPLEMENTED, duckpgq NOT_EXPRESSIBLE everywhere.

## 2-3. Per-engine analysis and experiments (ranked summary in section 4 at the end)

## 3. Experiments (scratch B_exp/, covid 256 copy of dbs/*.lbug, LadybugDB 0.22.0, -d 4096)
- covid 256: 10464 states, 5232 unitigs, 2814 bicoloured, 305 endpoints (gp02), only 232 nodes with exactly one of
  the two colours (i.e. the union of both colour subgraphs has 232 nodes = 464 states).
- Current lbug query, d = 10 / 20 / 40: 2.3 s / 4.6 s / 13.7 s, RSS 113-147 MB, same 11 rows at every d
  (paths are short). Gotcha .agents/queries.md:178-188 (0.21.0) still holds on 0.22.0: cost grows with d although
  the answer is reached at d=10.
- Variant V1 (endpoints bound first in a separate MATCH, then recursive MATCH from srcsgn): d=10 2.4 s, d=40 17.2 s
  -> not a planner/source-choice problem; the recursive extend itself scales with d.
- Current query d=80: 65 s, d=160: 223 s (RSS 123-133 MB), same 11 rows. Time ~ d^2 (10:2.3, 40:13.7, 80:65, 160:223).
  Extrapolated d=10464 (the .params value): hopeless; memory grows too (OOM at d=6590 on covid 128 with 43 GiB).
- Node predicate (n.id < 0, only 1-edge paths survive): d=10 1.3 s, d=40 16.9 s (ACYCLIC), 13.0 s (WALK); 962 rows.
  => node predicates do NOT stop the iterations even when nothing survives. (Memory stays small though: walks
  through filtered nodes are not kept; a TRUE node predicate at d=40 OOMs in a 4 GiB pool after 124 s.)
- REL predicates are pushed into the traversal AND stop it when the frontier empties: (r,_ | WHERE r.weight > 40)
  4 rows in 0.23 s at d=40 AND d=400; weight>60: 0.23/0.24 s; weight<-1000: 0.26 s. True rel predicate at d=40:
  OOM (walk explosion, as expected).
- A rel predicate cannot reference the edge's endpoints: `EXISTS { MATCH (a)-[r]->(b) ... }` inside (r,_|...) ->
  "Binder exception: Bind relationship r to relationship with same name is not supported." Docs: "Complex predicates
  that involve both node and relationship" unsupported. To has only `weight`.
- LadybugDB algo extension (docs.ladybugdb.com/extensions/algo): PROJECT_GRAPH (filtered projections, predicates on
  one table only) feeds only kcore/louvain/pagerank/scc/wcc/shortest paths; no MATCH over a projection, no path
  enumeration. So no projected-subgraph route to all simple paths.
- Valid smaller bound (math): a simple state path whose internal states all lie in the colour-c-only subgraph has
  at most 2*|nodes with c and not c'| internal states, so 2*|single-coloured nodes|+1 edges bounds it. covid 256: 232
  single-coloured nodes -> d <= 465 instead of 10464; extrapolated ~30 min (both patterns) on covid 256 (2 h timeout),
  would flip covid 128/256(/512?) at best; big graphs have many single-coloured nodes -> no help. Needs a
  per-(graph, colour pair) :MAXDEPTH (or a second placeholder) = a .params/doc-rule change -> USER DECISION; and it is
  data knowledge handed to the query (the bound must be computed outside lbug since Cypher bounds are literals).

### Neo4j experiments (copy of dbs/covid_002048g.neo4j in B_exp/, heap 4g, pagecache 4g, Neo4j 5.26.31, laptop)
- `_all` as is: 9.5 s cold, 5.2 s warm, 10 rows. PROFILE (B_exp/neo/all_prof.cypher.out): 38.5 M DB hits; every colour
  test is `Expand(All) (u)-[:HasColour]->(c)` + `Filter c.name = ...`: it walks ALL colours of the unitig (no index on
  Colours.name, and even with one, the EXISTS is planned from the unitig side). Ops 42/43: 3.94 M rows for 2599 target
  states (~1500 colours/unitig on covid 2048); op 25/26: 1.52 M rows for 1597 intermediate states; ops 36/38: 1.8 M
  each for the src checks, which are applied AFTER the trail search (Repeat(Trail) starts from all 2566 states of
  the 1283 :REGION-tagged unitigs, NodeUniqueIndexSeek on Annotations.fullname).
  => per colour test cost = #colours of the unitig: x16 on covid 32768 (32768 colours) - consistent with _all's
  1056 s on covid 32768 vs DuckDB 8 s. Same pattern in `_gds`'s projection: 4 EXISTS per To edge of the WHOLE graph.
- Indexes in export (export_dbs/export_neo4j.sh:77-83): Unitigs.node, States.id, Annotations.id/fullname, Annotations.type,
  Colours.id. NO index on Colours.name (Colours is small, but the issue is the expansion, not the lookup).
- v2 (B_exp/neo/v2.cypher: colour nodes bound in a preceding MATCH, QPP tests `(u)-[:HasColour]->(ctop)`): >600 s
  (timeout). EXPLAIN: consecutive MATCHes are planned together, ctop is not bound when the QPP runs, so the colour
  predicates are lifted OUT of the QPP into a post-filter `all(... IN range(0,size(intermsgn)-1) ...)` and the trail
  search runs unconstrained. TRAP: binding the colours needs a WITH barrier.
- v4 (= v2 + `WITH ... LIMIT` barriers): SAME 10 rows, 1.8 s warm (current 5.3 s), 18.8 M DB hits (current 38.5 M),
  ~1 MB memory. Colour tests become Expand(Into) to the bound colour node: no Colours.name read, but still O(#colours
  of the unitig) relationship hops.
- v3 (B_exp/neo/v3.cypher: collect top/down unitig ids from the colour side once, `intermsgn.node IN topn AND NOT
  intermsgn.node IN downn`, endpoints = region ∩ both, `tgtsgn.node IN ends`): SAME 10 rows (sorted cmp), 1.5 s warm,
  242 k DB hits (x160 fewer), 584 MB allocated (lists). Cost ∝ |top| + |down| unitigs instead of
  #visited states x #colours per unitig. Caveat: on wheat/barley a colour covers tens of millions of unitigs ->
  lists of that size on the heap (24.6 GB on G5K, tx memory 70%): may REGRESS there (barley _all = 5 s today).
  v4 is the safe default; v3 is best on many-colour graphs (covid 32768: _all 1056 s, plausibly seconds).
  Neither changes semantics (same output on covid 2048); only plans.
- `_gds` as is on covid 2048: 47.5 s warm, same 10 rows. Its projection's edge scan alone (B_exp/neo/gdsedges.cypher:
  every (a)-[:To]->(b) of the graph, 4 colour EXISTS each, 58,632 edges -> 20,982 top / 20,666 down kept): 45.0 s,
  i.e. ~95 % of the query. Yen's + the rest ~2.5 s. So `_gds`'s TIMEOUTs (covid 32768, barley) and 37-68 min on
  wheat are the Cypher projection (whole graph x per-unitig colour expansion), NOT Yen's.
- gds_v4 (B_exp/neo/gds_v4.cypher): same Yen's/k/guard/output part; projection built only from the colour side:
  tails = endpoint states ∪ states of unitigs with colour c and not c' (from `(cin)<-[:HasColour]-(u)`), heads kept
  if coloured c and (single-coloured or an endpoint); colours bound behind a `WITH ... LIMIT 1` barrier. Drops only
  edges into/out of non-endpoint bicoloured states, which the current projection keeps but which lie on no
  source->sink path (in-copies are dead ends, out-copies unreachable). SAME 10 rows, 3.9 s warm (vs 47.5 s).
  Cost now ∝ |unitigs of c| x deg + local edges instead of |E| x 4 x #colours/unitig.
  Remaining whole-graph step: `MATCH (state:States) WITH max(state.id)+1` (O(|V|), cheap relative; could come from
  GraphInfo/a count if exported).

### SQL (B_exp/sql/, covid 2048 sqlite, laptop)
- Current one-sided SQLite: 0.72 s cold / 0.09 s warm; variant v2 (B_exp/sql/v2.sql: endpoints from the :REGION's
  annotation rows with two PK probes `colors(node, colorid)`; per step `EXISTS colors(target, c)` and
  `NOT EXISTS colors(target, c')` instead of `filtered_colors` join + `NOT IN bicoloured_nodes`): 0.03-0.04 s, SAME
  output (md5 of sorted rows).
- EXPLAIN QUERY PLAN of current: `MATERIALIZE bicoloured_nodes` = `SEARCH colors USING PRIMARY KEY (ANY(node) AND
  colorid=?)` (skip-scan over EVERY node, both colours) + temp B-tree GROUP BY: O(|V|) setup whatever :REGION.
  Explains .agents/queries.md:450 "one-sided times hardly vary with :REGION" (wheat 2D 22 s vs .py 7 s; barley
  two-sided 233 s vs .py 2.1 s). Same O(|V|)/O(|colours of 2 colours|) setup in DuckDB (hash GROUP BY over every
  node with either colour + NOT IN set of all bicoloured nodes); on barley that's ~1e8 rows (can't test locally).
- No SQLite/DuckDB failure on this class (barley DuckDB = export OOM), so this is a fairness/speed item, not a flip.
  Pure plan change, same semantics.

### Virtuoso / QLever / DuckPGQ expressibility
- QLever: `reachability_between_annotations.qlever.sparql` already uses `SERVICE pathSearch: { pathSearch:algorithm
  pathSearch:allPaths ; source/target (repeatable, cartesian) ; pathColumn/edgeColumn ; maxDepth ; {edge subquery
  with FILTER NOT EXISTS} }` (QLever 0.6.0, runs on every graph up to wheat). Same tool fits bicoloured_bubbles:
  sources/targets = endpoint states, edge subquery = To edges whose end is single-coloured c or an endpoint and whose
  start is single-coloured c or an endpoint; then drop paths with an internal endpoint, pair colours per (s,t) states.
  Open points (docs.qlever.dev/path-search does not say): whether allPaths enumerates simple paths or walks up to
  maxDepth (if walks: same blow-up risk as LadybugDB; can filter repeated states after, like Neo4j _all), and
  whether GROUP_CONCAT keeps edge order for the nodelist string. => NOT_IMPLEMENTED is accurate ("not written"),
  NOT a language limit.
- Virtuoso: reachability already enumerates every path with OPTION(TRANSITIVE, T_IN/T_OUT, T_STEP('path_id'),
  T_STEP('step_no'), T_NO_CYCLES), inner subquery with FILTER (NOT) EXISTS on the step's end. Same machinery
  expresses bicoloured (inner: successor edges into single-coloured c states; outer: last hop to an endpoint state).
  T_NO_CYCLES over RDF state nodes = no repeated state = spec's path rule. Open point: ordered nodelist string
  (GROUP_CONCAT order by step_no not guaranteed). Expressible -> NOT_IMPLEMENTED accurate; risk: Virtuoso OOMs
  (transitive temp memory) on most reachability cells already, so expected payoff is small graphs only.
- DuckPGQ NOT_EXPRESSIBLE: agree (.agents/queries.md DuckPGQ section: TRAIL/SIMPLE/ACYCLIC rejected, quantified part
  single edge, bounded quantifier = shortest-length test). Justified.

### nx_sqlite_signed(_ram)
- `_ram` OOMs on wheat 3B and barley for EVERY class incl. simple_bubbles/tips which drop colours
  (errors.log: SIGKILL). So the OOM is the networkx copy of the whole signed graph (wheat 3B: 39.6 M nodes, 122.8 M
  edges, 3 genomes; databases.csv), not bicoloured-specific. This query keeps colours (3 genomes -> 1 extra colour);
  dropping unused colours would save little. Structural item for the resources reviewer, not this class.
- `nx_sqlite_signed` (on-disk) is the fastest engine on barley (2.1 s) and wheat: it touches only endpoints and their
  single-coloured neighbourhoods. That is the yardstick the SQL/Neo4j setup costs above should be compared to.

### Follow-ups after advisor review
- LadybugDB, rel AND node predicate together `(r, n | WHERE r.weight > 0 AND n.id < 0)`: d=10 1.55 s, d=40 14.6 s,
  d=400 >150 s (timeout) -> a node predicate anywhere disables the early stop; no rewrite combining both helps.
  (The real colour EXISTS version would only be slower.) => the 8 real lbug OOM cells are an engine limit of 0.22.0.
- LadybugDB releases after 0.22.0 (github releases page): v0.22.1 (28 Oct), v0.22.3 (7 Nov); no changelog item on
  recursive extend / node predicates / early termination (0.22.3 = WAL torn-tail fix). 0.22.0 itself had #1080
  "grouped aggregate over var-length paths without materializing walks" and #1134 (closed walks + node predicate).
  So no version bump is known to fix it; an upstream issue (node predicate prevents early termination; cost ~d^2)
  is the only lever.
- CORRECTION to .agents/queries.md:178-188 ("the traversal ignores the node filter"): on 0.22.0 the node filter IS
  applied during traversal (node-filtered d=160: 133 MB RSS; TRUE filter d=40: OOM in a 4 GiB pool), it just does not
  end the iterations: d iterations with growing per-iteration cost (time ~ d^2) and growing memory (43 GiB at d=6590).
- DuckDB 2.0 with the SQLite-style rewrite (B_exp/sql/v2_duck.sql, covid 2048 copy): SAME output, but SLOWER
  0.55 s vs 0.06 s warm (keyless export since 5a5c8ec: no PK to probe). => the setup rewrite is SQLite-only.
- NEW RISK: e1da762 says the keyless barley DuckDB export now succeeds; the next run will execute
  bicoloured_bubbles.duckdb.sql on barley for the first time (never run there: 11-12 run had export OOM). Its setup
  (GROUP BY over every node with either colour, NOT IN all bicoloured nodes) is O(10^8) rows; untested. Not a
  closed item. (pick_params' chr21 U2AF1 DuckDB OOM was on the two-sided SQL, per .agents/queries.md.)
- QLever probe (B_exp/ql/q.rq, covid 256 index, read-only server via utils/qlever_server.py): allPaths from
  unitig_port_0000_pos to every state (bound outside the SERVICE), maxDepth 12, unrestricted successor edges:
  446 paths, up to 12 edges, NONE repeats a state or a node. Every prefix ending at a target is its own path (paths
  continue past targets). Suggestive of simple-path (or at least no short cycles nearby) semantics, NOT conclusive
  (no short cycle need lie within 12 hops of that source). A bicoloured QLever query would need to drop paths with an
  internal endpoint (or exclude endpoints from the edge subquery's interior, as the SQL does).
- Neo4j _gds on wheat (37/68 min, 3 genomes): estimate, not measured: wheat 3B has 122.8 M DBG edges (x2 To
  relationships between states, presumably); per edge 2 Of expands + 4 EXISTS x ~3 HasColour + Colours.name reads
  ≈ 5e9 DB hits; at 1-2 M DB hits/s single-threaded Cypher, ≈ 40-80 min. So wheat is ALSO the whole-graph scan, but
  gds_v4 helps less there (a colour covers most of the chromosome; the scan becomes |unitigs of c| with 1 Expand(Into)
  each instead of |E| with 4 EXISTS: maybe 2-5x, not 10x). Barley (2.7x wheat 3B's size) TIMEOUT at 2 h: uncertain.
  A further, untested idea: project only the part reachable from the endpoints through single-coloured states (Neo4j
  5.26 `ANY SHORTEST` QPP from each endpoint state gives the reachable set without enumerating trails), making the
  projection local like nx_sqlite_signed's search.

### Neo4j multi-instance check (B_exp/neo/multi/, cold server per graph, files run in sequence)
- covid 256 and covid 2048, regions gp02/gp07/gp03, both colour orientations (12 instances): v3, v4, gds (current)
  and gds_v4 give the SAME sorted rows as current _all on all 12 (10/2/4 rows).
- covid 2048 times (s): _all 9.1 (first, cold)/5.1/2.3/1.9/3.6/2.7; v3 1.4-2.8; v4 1.4-2.2; _gds 49-55 every
  instance; gds_v4 2.5-4.1. covid 256: _gds 3.2-4.1 vs gds_v4 1.5-2.0; _all/v3/v4 all ~1.4 s (client startup floor).

## 4. Ranked findings (by cells plausibly flipped / unfairness; NOT by % speedup)

F1. Neo4j `_gds`: the cost is the Cypher projection, not Yen's. [flips: covid 32768 TIMEOUT likely; barley TIMEOUT
    uncertain; wheat 37-68 min -> shorter; x3 instances x2 orientations in the next runs]
  - Evidence: covid 2048 laptop: _gds 47.5 s warm; the projection's edge scan alone (B_exp/neo/gdsedges.cypher) 45.0 s
    (95 %). queries/bicoloured_bubbles/bicoloured_bubbles_gds.neo4j.cypher:16-25 scans EVERY (a)-[:To]->(b) with 4 colour
    EXISTS, each walking all HasColour of the unitig (no Colours.name index, export_dbs/export_neo4j.sh:77-83; PROFILE
    of the same tests in _all: Expand(All) HasColour + Filter c.name). Runs: 11-11 oar7015187 covid32768 TIMEOUT,
    oar7015937 barley TIMEOUT, oar7015185/6 wheat 4,088,865 / 2,220,807 ms.
  - Proposal: build the projection from the colour side (B_exp/neo/gds_v4.cypher): tails = endpoint states ∪ states of
    unitigs with c and not c'; heads coloured c and (single-coloured or endpoint); colour nodes bound behind a
    `WITH ... LIMIT 1` barrier. Covid 2048 gp02: same 10 rows, 3.9 s vs 47.5 s. Further (untested): project only the
    part reachable from the endpoints (ANY SHORTEST QPP), which would also fix wheat/barley where a colour covers most
    of the graph.
  - Expressible: yes, plain Cypher + GDS. Semantics: unchanged (only edges on no source->sink path are dropped);
    multi-instance check: same rows on 12 instances (covid 256/2048 x 3 regions x 2 orientations); covid 2048
    _gds 49-55 s -> gds_v4 2.5-4.1 s. Yen's itself (k=1e7, concurrency 1) is known,
    decided; Yen's is the only GDS proc listing several paths, so it is the right GDS tool.
  - Confidence: high on cause (covid), medium on covid 32768 flip, low on barley.

F2. Virtuoso and QLever `NOT_IMPLEMENTED` is "not written", not "not expressible". [up to 8 cells each = 16;
    covid 32768 and barley are export failures]
  - Evidence: both engines already enumerate every path in reachability_between_annotations:
    QLever `SERVICE pathSearch: { pathSearch:algorithm pathSearch:allPaths ... {edge subquery with FILTER NOT EXISTS} }`
    (queries/reachability_between_annotations/reachability_between_annotations.qlever.sparql:15-38); Virtuoso
    `OPTION(TRANSITIVE, T_STEP('path_id'), T_STEP('step_no'), T_NO_CYCLES, ...)` (…virtuoso.sparql:26-31).
    QLever probe (B_exp/ql): 446 allPaths results up to 12 edges, none repeats a state (not conclusive on cycles).
  - Proposal: write bicoloured_bubbles.{virtuoso,qlever}.sparql with the same one-sided scheme: sources = endpoint
    states, steps restricted to single-coloured-c states, last hop to an endpoint state, pair colours per
    (s state, t state). Open points: ordered nodelist string (GROUP_CONCAT order by step_no/edge index not
    guaranteed in either engine); QLever walk-vs-simple semantics; Virtuoso transitive temp memory (it OOMs on most
    reachability cells already, so expect results on small graphs only).
  - Expressible: yes (engine extensions both already used in the repo). Semantics: none if the nodelist can be
    ordered; else needs a user decision on output format. DuckPGQ NOT_EXPRESSIBLE: justified (known, decided).
  - Confidence: high that it is expressible; medium on how many cells it fills.

F3. LadybugDB OOM on 8 graphs is an engine limit of 0.22.0, not a formulation problem. [8 cells; no Cypher rewrite
    found; covid 32768 and barley are export OOMs]
  - Evidence (B_exp, covid 256): current query d=10/20/40/80/160: 2.3/4.6/13.7/65/223 s, same 11 rows at every d (paths
    are <= 10 edges); time ~ d^2; :MAXDEPTH = 10464. Binding endpoints first: same. Node predicate `n.id < 0`: still
    grows with d (1.3 s -> 16.9 s). Rel predicate alone (`r.weight > 40`): 0.23 s at d=40 AND d=400 (iterations stop
    when the frontier empties). Rel AND node predicate: grows again (1.55 / 14.6 / >150 s at d=10/40/400). A rel
    predicate cannot read the edge's endpoints ("Bind relationship r to relationship with same name is not
    supported"); PROJECT_GRAPH feeds only algorithms, not MATCH. Releases after 0.22.0 (0.22.1, 0.22.3) list no fix.
    errors.log oar7015178: "Buffer manager exception ... buffer pool is full" with a 43,690 MiB pool.
  - Proposal: (a) keep OOM, document it as LadybugDB's (a node predicate in a recursive pattern never ends the
    iterations; cost ~ d^2, memory grows with d); optionally report upstream with the covid 256 numbers.
    (b) Correct .agents/queries.md:178-188: the node filter IS applied during traversal on 0.22.0 (filtered d=160:
    133 MB; TRUE filter d=40: OOM in 4 GiB); what fails is the early stop. (c) USER DECISION, low payoff: a smaller
    valid bound 2 x |nodes with exactly one of the two colours| + 1 (covid 256: 465 instead of 10464; ~30 min
    extrapolated) is data knowledge passed as a parameter and would flip at most covid 128/256.
  - Expressible: no better formulation found in LadybugDB Cypher. Semantics: (c) changes the :MAXDEPTH rule.
  - Confidence: high.

F4. Neo4j `_all`: every colour test walks all colours of the unitig. [no failure today; covid 32768 1,056 s vs DuckDB
    8 s, sqlite 300 s: unfair on many-colour graphs]
  - Evidence: PROFILE covid 2048 (B_exp/neo/all_prof.cypher.out): 38.5 M DB hits, e.g. 3.94 M HasColour rows for 2,599
    target checks; src colour checks run AFTER the trail search (from all 2,566 :REGION states).
  - Proposal: v4 (colours bound behind a WITH barrier, Expand(Into)): same rows, 1.8 s vs 5.3 s, 18.8 M hits; v3 (top/
    down unitig id lists collected once from the colour side, `IN` tests): same rows, 1.5 s, 242 k hits, but lists of
    tens of millions on wheat/barley (heap, tx memory; and `IN` on a runtime list may cost O(n) per check unless
    Neo4j caches it) -> may regress there (barley _all = 5 s today). TRAP: binding the colour nodes in a MATCH not
    separated by WITH lifts the QPP predicates out of the QPP (unconstrained trails, >600 s).
  - Expressible: yes. Semantics: unchanged. Confidence: high on cause; medium on the size of the covid 32768 gain.

F5. SQLite setup is O(|V|) whatever :REGION (bicoloured_nodes over all nodes). [no failure; .py 2.1 s vs SQLite
    233 s (two-sided) on barley; one-sided wheat 2D 22 s vs .py 7 s]
  - Evidence: EXPLAIN QUERY PLAN: `MATERIALIZE bicoloured_nodes / SEARCH colors USING PRIMARY KEY (ANY(node) AND
    colorid=?)` + temp B-tree GROUP BY. Rewrite B_exp/sql/v2.sql (endpoints from the :REGION's annotations with PK
    probes; per step EXISTS/NOT EXISTS on colors(node, colorid)): same output, covid 2048 0.04 s vs 0.09 s warm (gain
    grows with |V|; not measured on large graphs).
  - DuckDB: the same rewrite is SLOWER (0.55 vs 0.06 s; keyless export, no PK). SQLite-only.
  - Expressible: yes. Semantics: unchanged. Confidence: medium (large-graph gain inferred from the plan).

F6. DuckDB on barley: new, untested risk. The 11-12 barley OOM was the export (export.csv duckdb OOM 57,398 MB).
    e1da762 makes the export pass; the next run will execute the DuckDB query on barley for the first time, with an
    O(10^8)-row setup (GROUP BY over every node with either colour). Check it before reading a barley OOM as a query
    failure. Confidence: n/a (flag).

F7. nx_sqlite_signed_ram OOM on wheat 3B and barley: not bicoloured-specific (every class OOMs there, incl. those
    dropping colours; SIGKILL). The networkx copy of the whole signed graph is the cost; this query keeps 3 genomes'
    colours, dropping the unused one saves little. For the resources reviewer. Confidence: high.

F8. Bookkeeping: the 11-11/12 runs ran the TWO-SIDED SQL for sqlite3/duckdb (diff of run query/ vs current); one-sided
    since a1dd239 (known, decided). lbug/neo4j/.py files are unchanged since those runs. Barley duckdb*/lbug and
    covid 32768 lbug cells are export failures.
