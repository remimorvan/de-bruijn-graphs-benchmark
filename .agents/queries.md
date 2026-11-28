# Writing queries

Read before adding or changing anything under `queries/`. The basics and the
semantics of each class are in `docs/queries.md`.

## `.params` syntax

- `# <output>  name:int  name:str …`: one token per output column, mandatory
  in every class (even `tips/`); checked before anything runs.
- `# <dbname>  :A  :B …` then one row per (graph, parameter instance).
  A numeric value may be a union of ranges and values, `start:stop:step`
  with step defaulting to 1 and both ends inclusive, e.g. `1:20:1,20:30:2`.
  Ranges are of integers; a non-integer, zero-step or empty one (`10:1`)
  stops the run before any graph.
  Text in single quotes is a literal: `:` and `,` inside it are not
  delimiters.
- `# <group> NAME` (optional; `NAME` of `a-z`, `0-9`, `_`): the data rows below
  it, up to the next `<group>` line, are in group `NAME`; rows above the first
  are in none (`""`). A name may head several blocks. A group can get its own
  timeout (`class_timeout_min`, see `.agents/benchmark.md`) and gets its own
  plot; a parameter instance that rows of two groups give stops the run.
- `:MAXDEPTH` bounds a class's recursions: write `*1..:MAXDEPTH` in LadybugDB
  files, `iter < :MAXDEPTH` in SQLite ones. Its value must be 2 × |nodes|
  (the signed graph's order; no smaller bound is known to be valid, see the
  paper's scratchpad): the runner checks it per graph against the `.sqlite`
  and warns loudly otherwise, then runs the given value anyway. Before a
  LadybugDB query of such a class it runs
  `CALL var_length_extend_max_depth=<value>;`, without which a bound above 30
  is an error. A `.py` query receives the value as an argument like any other.
- Substitution into `.sql` is plain text (`sql.replace`); the `:NAME` sigil
  only keeps SQL formatters from mangling placeholders. Values never reach an
  engine as bound parameters.
- `# <symmetric>  :A  :B` (optional): each instance also runs with the values
  of `:A` and `:B` swapped (see `.agents/benchmark.md`, "`--repeat N`", for
  how it runs and is checked).

## Parameter instances

`reachability_between_annotations` and `bicoloured_bubbles` have three
instances per graph and group (user decision, 2026-11-13): the hand-picked
one, and two drawn by `utils/pick_params.py`, seeded by graph (or `covid`) and
group, among the candidates that pass an exact check:

- covid (the same pairs and regions on every covid graph, checked on each):
  short = adjacent genes `gp_i → gp_{i+1}`, `:BLOCK` Gene, a path; long =
  `gp_i → gp_j` with at least 5 genes in between, `:BLOCK` None, a path;
  no_path = the long pairs with `:BLOCK` Gene and no path; bicoloured = the
  same colour pair, a gene with a non-empty answer.
- human, wheat, barley (per graph): short = consecutive exons of one
  transcript (`Exon(exon-<transcript>-<rank>)`) sharing no unitig (user
  decision, 2026-11-24), `:BLOCK` Exon, a path; long =
  exons of different genes (disjoint `Gene` annotations on their unitigs;
  different transcripts on a graph without `Gene` annotations), a path;
  no_path = consecutive exons, no path, and more than half of the unitigs
  reachable from `:LEFT` by the query's paths; bicoloured = the same colour
  pair, a region of the hand-picked one's type with a non-empty answer.

Paths are checked by a BFS on the signed graph in memory (numpy), with the
query's rules (no step out of a `:RIGHT` unitig, onto a `:BLOCK` one unless
it is `:RIGHT`): it decides the same existence as the queries, much faster
than the `.py` one on barley. Bicoloured bubbles run the class's DuckDB
query on DuckDB 2.0 (`dbs/<graph>.duckdb`; user decision, 2026-11-14, for its
speed: a candidate rejected because NetworkX could not decide it within the
timeout would shape the instances by an engine's limits). A candidate still
undecided after 3 h, or whose check fails, is set aside, neither kept nor
rejected, and printed as a `# set aside` line for the user; the draw stops
after 3 of them. Set aside so far: chr21's `Gene(gene-U2AF1)` (DuckDB out
of memory after 2.5 h, uncapped grappe node, 2026-11-14; NetworkX also
undecided after 3 h), recorded as rejected by the script of that run, which
gave the same picks. The
covid, wheat and barley regions were drawn with the `.py` query before that
change, none undecided, so the choice is the same.
The script reads `dbs/<graph>_signed.sqlite` and `dbs/<graph>.duckdb`. In
the `.params` files, a graph's first row in a group is the hand-picked one,
the drawn ones follow it: the script reads only the first, so it draws the
same rows again. In `reachability_between_annotations.params`, each graph's
third row in a group (its second drawn one) is commented out since 2026-11-28
(user decision): two pairs instead of three cut about a third of the class's
time, nearly all of a job's query time (covid 32768, human chr01 and barley
chr1H, 11-24 to 11-27). Those runs still hold the third pair's times. `pick_params_g5k.oar` runs it on a Grid'5000 node (one job per
graph, the covid graphs in one, since they share their pairs). The rows of graphs
outside the benchmark (human chr08, covid 1024, 4096 and 16384), which had
only their hand-picked instance, are commented out (user decision,
2026-11-16).

## Query files

TigerGraph was removed on 2026-11-10: its licence forbids benchmarks
(`docs/notes/tigergraph-integration.md`); its `.gsql` files are in
`queries/_archive/<class>/`, and `.gsql` is no longer a query file type.

- `.py` queries load one graph, `utils/graph_backend.py`'s
  `get_signed_data_graph(name, drop)` → `(H, meta)`: the signed graph
  (`dbs/<graph>_signed.sqlite`, read by `utils.vzgraph.SignedSqliteGraph`),
  whose two states of a node both carry its data. Results over states are collapsed back to node ids with
  `decode_state` or `utils/signed_graph.py`'s `collapse_*`; a node's data is
  `H.nodes[node_states(n)[0]]`, and a node-level loop over `H.nodes(...)`
  keeps the `'+'` states.
- Node data keys are `"sequence"` and, for a metadata, its int id, named by
  `meta.metadata_names` (`"Type(id)"`, `"Color(<name>)"` for colours) and
  typed by `meta.metadata_types` (`"Color"` for colours). Ids number the
  colours (`color_names.id` order), then the annotations (`annotation_names.id`
  order), so they differ from vizitig's offsets; a colour's value is its
  abundance, an annotation's `True`. `meta.tagged(id)` gives the nodes
  carrying one, and `meta.k` the graph's k. `drop=` (kinds in
  `utils.vzgraph.NODE_DATA_KINDS`) is what a query does not read: both
  engines leave it out. Occurrences are not stored; dropping
  `"occurrences"` is accepted and does nothing.
- The DBG's degree of a node is the sum of its two states' degrees in the
  signed graph (`tips`).
- `nx_sqlite_signed` hands queries a `utils.vzgraph.SignedSqliteGraph`, which
  has only part of networkx's read API: `nodes[n]`, `nodes(data=…)`,
  `degree()`, `successors`/`predecessors`, `_succ`/`_pred`/`_adj`, `in`,
  `len`, `tagged()`. No `adj`/`succ`/`pred`, `G[u]`, `edges`, `in_degree`, so
  `nx.has_path`, `nx.single_source_shortest_path_length` or `nx.dfs_tree`
  fail on it; `nodes(…)` is a one-shot iterator. A query needing more extends
  `utils/vzgraph.py`, checked with `python utils/check_vzgraph.py <graph>`.
- SQL mirrors the signed graph by seeding recursion with both
  `(:SOURCE, 1)` and `(:SOURCE, -1)`.
- A file naming its engine (`<q>.sqlite.sql`, `<q>.lbug.cypher`, …) takes
  that engine away from `<q>.sql` / `<q>.cypher`, which keeps the others
  (`discover_queries`); a generic file left with no engine is not run, and
  a warning names it when the run starts.
- `<q>.duckdb.sql` runs on both `duckdb15` (DuckDB 1.5.5) and `duckdb20`
  (2.0.0), `<q>_15.duckdb.sql` on `duckdb15` only and `<q>_20.duckdb.sql` on
  `duckdb20` only, all as query `<q>` (`DUCKDB_VERSION_SUFFIX`). Two files
  giving one engine the same query (`<q>.duckdb.sql` beside
  `<q>_15.duckdb.sql` or `<q>_20.duckdb.sql`) stop the run (`ValueError` in
  `discover_queries`). On covid 256, `tips.sql`, `simple_bubbles.sql` and
  `bicoloured_bubbles.duckdb.sql` give 2.0 the same output as 1.5.5.
- Before 2026-10-27, `duckdb15` ran only `<q>_15.duckdb.sql`, and the engine
  now `duckdb20` was called `duckdb` (DuckDB 1.5.5 before 2026-10-25, 2.0.0
  from then): `plot_results/` no longer plots older runs' `duckdb` rows, and
  `load_config` refuses a run's `config.toml` that lists it.
- Kùzu is disabled (2026-10-12; see the gotchas). `<q>.kuzu.cypher` used to be
  both Kùzu's and LadybugDB's file; a leftover one now runs on `lbug` and
  `neo4j` as a generic `.cypher` query named `<q>.kuzu`.
- Several files of a class may run on one engine under different names, e.g.
  `<q>_gds.neo4j.cypher` and `<q>_all.neo4j.cypher`: each is its own query,
  compared with the others like any engine's; `plot_results/` draws Neo4j's
  `_gds`/`_all` as engines of their own.
- `<q>.virtuoso.sparql` files run on `virtuoso` (through `isql`, so they
  start with `SPARQL` and end with `;`), `<q>.qlever.sparql` files on
  `qlever`; other `.sparql` files are not run.
  `reachability_between_annotations` enumerates every path from `:LEFT`
  (`T_STEP('path_id')`) and takes the shortest, as `OPTION (TRANSITIVE …)`
  has no weighted search. Its gotchas (checked 2026-11-01 on covid 256):
  `T_DISTINCT` keeps one path per (start, end) pair; `T_STEP` rows include
  step 0, the start; it lists walks, cycles included, unless `T_NO_CYCLES`
  (the shortest walk has no cycle, so the minimum is unchanged); with both ends bound Virtuoso ran the search backwards
  (`T_DIRECTION` set to 2) and refused `T_STEP(?s)`, so the end is checked
  by a `FILTER EXISTS`; it refuses `HAVING` without `GROUP BY`. Its
  transitive temp memory is the server variable `tn_max_memory` (1 GB by
  default; no ini key, no per-query option: `T_MAX_MEMORY` is a SPARQL syntax
  error), which the benchmark raises at each server start (see
  `.agents/benchmark.md`); exceeding it is recorded as `OOM`.
- `.dl` files (Soufflé) start with `#include "schema.dl"` (`queries/schema.dl`,
  found through `-I queries/`) and have one `.output`, written to a file
  (not `IO=stdout`): a run writing zero or several files is `ERROR`.
  Placeholders are replaced as in `.sql`, but a value in single quotes
  becomes a Datalog string (`'Exon'` → `"Exon"`, `souffle_value()`). A
  program loads only the input relations it uses (checked on the generated
  C++, 2026-11-12), but loading `nodes` interns every sequence. The output
  is a set: a class whose SQL output can repeat a row would hash differently.
- `bicoloured_bubbles.dl` keeps a walk's states as text (`,n1+,n2-,…,`) and
  extends it only if `!contains(",v±,", states)`, as SQLite's `instr`. Ruled
  out: walks as records with a positive membership test (relations `ask` and
  `absent` over every suffix), quadratic in the walks' length. On human chr21,
  `Gene(gene-LOC124905002)` times out (5 min, laptop): 11.6 M walks with states
  up to 873 characters; Soufflé interns both strings of each walk, 6.4 GB RSS
  on 16 GB, little CPU used. Kept as Soufflé's result (user decision,
  2026-11-20); a C++ functor on record walks was not tried.
- `bicoloured_bubbles.dl` is the only Soufflé query reading `colors`, loaded
  whole into RAM at 24 bytes a tuple (64-bit domain). On barley chr1H (3.75 G
  colourings, about 90 GB raw) all 6 runs are `OOM` under the 64 GiB cap (oar
  7071994); covid 32768 (0.82 G, about 20 GB) passes. Kept as Soufflé's result
  (user decision, 2026-11-26). Not done: a 32-bit domain, `colors` without
  `abundance`, or filtering `colors` at export (untimed query work).
- `.cypher` query files take `:NAME` placeholders like `.sql`. A label or
  relationship type starting
  with a placeholder's name is substituted too (`:S` mangles `:Sequence`);
  the match is case-sensitive. One statement per file (see
  `.agents/benchmark.md`).

## Gotchas

- Kùzu/LadybugDB: an unbound `$param` raises nothing, and a `WHERE` on it
  matched every row (0.11.3). A recursive pattern with no upper bound
  (`-[:E*]->`, also under `SHORTEST`) silently stops at
  `var_length_extend_max_depth`, 30 by default, and an explicit bound above
  it is a binder error: use `*1..:MAXDEPTH`.
- Kùzu 0.11.3 / LadybugDB 0.21.0, with a node filter `(r, n | WHERE …)`:
  `WSHORTEST` in Kùzu ignores it and `SHORTEST` in Kùzu returns nothing
  (LadybugDB issue #680, fixed in LadybugDB 0.19.0; Kùzu is archived), hence
  Kùzu's removal. LadybugDB applies it to the endpoints too in both modes,
  unlike plain `*` (toy graph, 2026-10-06). A filter cannot reference a
  variable bound outside the pattern ("Variable … is not in scope"), but it
  can hold an `EXISTS { MATCH (n)-… }` subquery reading other tables, in
  every mode (2026-10-12).
- LadybugDB's `WSHORTEST` runs one search per source node, and keeps every
  path unless only `cost(path)` is read: `reachability_between_annotations`
  on `covid_000250g` from `Gene(gp01)` (3,710 states) to `Gene(gp02)` filled
  the buffer pool through `rels(path)`, and took 74 s with `cost(path)`
  (SQLite: 39 ms). Read in v0.22.0's source (`wsp_destinations.cpp`,
  `recursive_extend.cpp`, `gds_utils.cpp`, 2026-11-20): each source state
  gets its own frontier Bellman–Ford (nodes whose cost dropped relax their
  out-edges, in parallel, by compare-and-swap; the pattern's node filter is
  checked on each neighbour), until no cost drops or the iteration count
  reaches the upper bound, with no early stop at a target (unweighted
  `SHORTEST` has one). So the work scales with the `:LEFT` states: 14,358
  for covid 2048 `Gene(gp01)`, whose `→ gp11` `Gene` took 4,353 s (oar
  7015180). The iteration bound is a `uint16_t` (`continueNextIter`), so
  `:MAXDEPTH` counts modulo 65,536: 6,590–47,916 on the `.params` graphs,
  each ≥ 2.6× the graph's estimated diameter, so no output is cut today. A
  virtual source is not possible read-only (no temporary tables or views;
  projected graphs, allowed read-only, only select existing nodes and
  edges and do not feed `MATCH` patterns), and a schema change for it
  (start edges from `Annotations` to states) was declined (user decision,
  2026-11-20).
- LadybugDB 0.22.0, plain `*1..d` with a node filter: the filter is applied
  during the traversal (`n.id < 0`, d = 160: 133 MB; an always-true filter
  ran out of a 4 GiB pool at d = 40), but it never ends the iterations
  early: all d run, at a cost growing like d². On `covid_000256g`, the colour
  filter of `bicoloured_bubbles` took 2.3 / 4.6 / 13.7 / 65 / 223 s at
  d = 10 / 20 / 40 / 80 / 160, with the same 11 rows each time (its paths
  have ≤ 10 edges), and filled the buffer pool at d = 2 × |nodes| = 10,464.
  A relationship filter alone stops once the frontier is empty
  (`r.weight > 40`: 0.23 s at both d = 40 and 400), but cannot read the
  edge's endpoints, and with a node filter added the cost grows with d
  again (2026-11-19). Shortest-path modes visit each node once. No
  `SIMPLE`: `TRAIL`, `ACYCLIC`.
- Ruled out (2026-11-20, user decision): a two-sided LadybugDB
  `reachability_between_annotations`. Some instances are much harder in one
  orientation than in the other (a 15-min `TIMEOUT` against 235–309 s), but
  LadybugDB has no two-sided search, and a backward one would need the
  export to weight reversed edges, which the user rejected.
- Neo4j binds a relationship at most once per `MATCH`; LadybugDB (same
  `.cypher`), SQL joins, the `.py` loops and SPARQL patterns may reuse an
  edge. On barley chr 1H, `simple_bubbles` gave Neo4j 565,951 rows against
  565,954 (bubbles going through one edge twice). Requiring x, y, y′, z
  pairwise distinct (2026-10-26) makes the four edges distinct; barley was
  not rerun since.
- Neo4j 5.26: a quantified path pattern's `WHERE` can hold an `EXISTS {…}`
  subquery (2026-10-12). GDS 2.13 (`gds.graph.project`, Cypher aggregation)
  takes integer node ids, which must be positive: the virtual source and
  sink of `reachability_between_annotations_gds` get the ids above every
  `States.id`. They exist only in the projection, never in the database;
  `_neo4j_ready()` drops any projection left by a killed run. Dijkstra's
  `CALL` is `OPTIONAL`, or a graph with no path would end the statement
  before the projection is dropped.
- `bicoloured_bubbles_gds` lists paths with Yen's k-shortest paths (GDS has
  no all-paths procedure), one projection per colour: with
  m = max `States.id` + 1, a bicoloured state's out copy is its id, its in
  copy id + m, so it is only ever an endpoint; source 2m, sink 2m + 1.
  Yen's allocates for `k` paths up front (~32 bytes each): `k` = 2³¹ − 1 is
  refused (68.7 GB), and with `sudo: true` it crashed the server. Its time
  does not depend on `k` (15 s on `covid_000256g` from 10⁴ to 10⁷), so
  `k` = 10⁷, and the query fails with `/ by zero` (after dropping the
  projections) when a colour returns `k` paths, since its output may then be
  truncated; a `WHERE` reads the guard's column so that the planner cannot
  drop it (2026-10-25). The paths are all held in the heap before filtering.
  Yen's runs with `concurrency: 1`: its memory estimate is concurrency ×
  (8 bytes × `k` + ~56 bytes per projected node), and at the default 4 GDS
  refused wheat chr 2D and 3B (17.4 and 27.9 GB needed, 14.5 and 19.9 GB
  free; recorded `OOM`, 2026-10-25), which one thread brings to about a quarter.
  `bicoloured_bubbles_all` searches trails (Neo4j 5.26 has no mode without
  repeated nodes) and drops those repeating a state afterwards: a cycle of
  single-coloured states would make it list exponentially many trails.
- Both Neo4j `bicoloured_bubbles` files (2026-11-18, user decision; on the
  `HasColour` schema, replaced by the colour lists below) look up
  the two `Colours` nodes and the `:REGION` node first, behind
  `WITH … LIMIT 1`, so that a colour test is a `HasColour` edge to a bound
  node. Written `(u)-[:HasColour]->(:Colours {name: …})`, it walked every
  `HasColour` of the unitig and read each colour's name (~1,500 per unitig on
  covid 2048). Without the `LIMIT`, the planner lifted the colour tests out
  of `_all`'s path search, which then ran unconstrained (> 300 s on covid
  2048). `_gds` builds each colour's projection from that colour's node: the
  states of its unitigs without the other colour, plus the endpoints, and
  their edges into states of that colour that are single-coloured or
  endpoints; it used to scan every `To` edge of the graph with four colour
  tests each (95 % of its time on covid 2048). The edges left out (into or
  out of non-endpoint bicoloured states) lie on no source → sink path.
  Laptop, covid 256/2048, 12 instances, 3 runs, all outputs equal to the old
  files' and DuckDB's: covid 2048 `_gds` 43–46 s → 1.6–2.9 s, `_all`
  1.4–4.8 s → 0.8–1.2 s; covid 256 `_gds` 2.4–2.8 s → 0.7–0.9 s, `_all`
  about the same (0.9–1.3 s, client start-up). On wheat and barley a colour
  covers most of the graph, so `_gds` should gain less (not measured).
- Colours as lists (`colour-schema` branch, 2026-11-20, user decision): a
  colour test is `c.id IN u.colours` (Neo4j) or `list_contains(u.colours,
  c.id)` (LadybugDB), with `c` the `Colours` node looked up by name. `_gds`
  now finds "the unitigs of colour c" by scanning every `Unitigs` node: there
  is no index on list elements. LadybugDB 0.22 still refuses a variable bound
  outside a recursive node filter (`Variable … is not in scope`), so its
  filter looks both colours up by name in its `EXISTS` subquery, one
  subquery for "this colour and not the other" since a state has one
  unitig. Laptop, one run, covid 256/2048 and human chr21, 6 instances
  each: every output equal to the old schema's and to DuckDB's; Neo4j
  `_gds` covid 2048 4.2–8.3 s → 2.1–3.8 s, chr21 5.9–7.9 s → 4.6–6.4 s;
  `_all` 10–30 % faster, and one chr21 instance went from `TIMEOUT` (10 min)
  to 47 s. LadybugDB: `MEMLIMIT` on covid 256 with both schemas (its
  unbounded search, not the colours). Grvingt, capped, one run, base 5629d23
  against the branch (oar 7055709–7055714, `--no-commit`): every output
  equal; Neo4j `_gds` covid 8192 299–413 s → 19–38 s, covid 2048 44–57 s →
  8–13 s, chr21 67–73 s → 57–65 s; `_all` covid 8192 20–126 s → 5–17 s,
  covid 2048 6–21 s → 4–8 s, chr21 about the same except one instance,
  `TIMEOUT` (180 min) → 138 s; LadybugDB `MEMLIMIT` on all three graphs
  with both schemas.
- Ruled out (2026-11-24, user decision): binding the `:LEFT` and `:RIGHT`
  `Annotations` nodes first, behind `WITH … LIMIT 1`, in both Neo4j
  `reachability_between_annotations` files. Laptop, covid 256 and human
  chr21, 18 instances each: same outputs and the same failures, times within
  noise (`_gds` chr21 slightly slower, 9–10 s → 10–13 s). The `fullname`
  lookups already use the unique index, and a unitig has few annotations,
  unlike the ~1,500 colours that made the `bicoloured_bubbles` rewrite pay.
- `simple_bubbles.cypher` (2026-11-19, user decision) reads k first
  (`WITH g.k AS k`), tests the middles' length as `To.weight = k` (weight =
  target length − (k − 1)) and takes the ids from `States.node`. With
  `(g:GraphInfo)` in the pattern, both planners put it last, as a cross
  product: every two-step diamond was built before the length test, which
  read each middle's sequence (PROFILE, covid 2048). Laptop, one run, outputs
  equal to the old file's and sqlite3's on covid 256/2048 and human chr21:
  chr21 LadybugDB 8.3 → 1.5 s, Neo4j 10.5 → 4.7 s; covid 2048 0.54 → 0.25 s,
  1.7 → 0.8 s. LadybugDB still joins on k at the top of its plan: only a
  literal k would push the test onto the `To` scans (k stays read from the
  database, user decision).
- Recursive CTEs carrying a distance never reach a fixpoint under `UNION` on
  a cyclic region: each lap yields a new row. DuckDB's `USING KEY` fixes this.
  In 1.5 (`reachability_between_annotations_15.duckdb.sql`), only if the
  recursive step emits a key's row solely when it strictly improves on
  `recurring.<cte>`: `UNION` there is deprecated, runs as `UNION ALL` and
  prints a warning on stdout (`MISMATCH`). In 2.0 (`…_20.duckdb.sql`), a
  payload aggregate `USING KEY (…, MIN(length))` under `UNION`, which forwards
  only new or changed keys; aggregates are a parse error in 1.5.5. On covid
  256, `gp01 → gp11`: 0.29 s, against 0.65 s for `_15` on 2.0.0 and 1.07 s
  on 1.5.5 (2026-10-25). SQLite has neither, so its queries bound an
  iteration counter (see `reachability_between_annotations`).
- `reachability_between_annotations_15`/`_20` prune: an extension is emitted
  only if shorter than the shortest `:RIGHT` row of `recurring.reachable`
  so far (lengths only grow, so the minimum is unchanged); the recursion
  ends once none is. Written as a scalar `MIN` bound: a correlated
  `NOT EXISTS (… best.length <= …)` was slower on covid 256 `gp01 → gp11`
  unblocked (1.5: 3.4 s against 1.3 s; 2.0: 1.5 s against 0.24 s). Pruning
  took `gp07 → gp09` unblocked from 6.3 s to 0.08 s (1.5) and from 1.3 s to
  0.06 s (2.0) (2026-11-04).
- `reachability_between_annotations_twosided_15`/`_20` (2026-11-17, user
  request; on trial, to be kept or archived) meet in the middle. This
  paragraph, its measurements included, is about the first design, now
  `_twosided_15` and the archived `…_twosided_fulljoin_20`; the current
  `_twosided_20` is described further down. One CTE,
  key (dir, node, sign): dir 0 is `_15`/`_20`'s forward search (f, length up
  to and including the state); dir 1 starts at the `:RIGHT` states with 0
  and steps back over an edge y → z with b(y) = b(z) + len(z) − k + 1 (b, the
  nucleotides after the state), under the forward rule checked on the same
  edge (y not `:RIGHT`; z `:RIGHT` or not `:BLOCK`). μ, the least f + b over
  states holding both rows, is read from `recurring.reachable` in every
  iteration; a row extends only if 2 × its length < μ, an extension is kept
  only if shorter than μ, and while μ is unset (NULL) a side extends only if
  the working table still holds rows of the other side (no-path stop; on 2.0
  and 1.5 the step's `reachable` is the last iteration's rows only, checked
  on toy data: a side stops one hop after the other runs out). The
  answer is μ at the fixpoint. Exact (sketch): every f + b is a legal path's
  length, so μ* ≥ d*. Suppose μ* > d*, and let x_0 … x_n be a shortest path,
  F_i its prefix lengths, B_i = d* − F_i (μ only decreases, so every bound
  applied was ≥ μ*). If no j has 2F_j ≥ μ*, forward reaches x_n, a backward
  seed, so μ* ≤ d*. Otherwise take the least such j: forward reaches x_j
  with f ≤ F_j (earlier states are below the bound); for i > j, F_i > F_j,
  so 2B_i < 2d* − 2F_j ≤ 2d* − μ* < μ* (the last since d* < μ*), and
  backward reaches x_j with b ≤ B_j. So μ* ≤ d*, a contradiction.
  The no-path stop is exact because an exhausted side, with μ unset, holds
  the other side's seeds if a path exists. Both sides advance one hop per
  iteration, in lockstep: SQL cannot alternate by pops or pick the smaller
  side. SQLite cannot express it: its recursive step references the CTE once
  and cannot aggregate (both parse errors in 3.53.4), so it has no meeting
  test. Laptop, covid 256/2048, all 36 instances: same outputs as `_15`/`_20`
  and on `:LEFT` = `:RIGHT` (31, the shortest `gp01` unitig). On 2.0 it is
  slower (covid 2048 `gp01 → gp11` unblocked 0.70 s against 0.40 s), on 1.5
  faster (2.05 s against 2.92 s). Covid 2048 rows kept, one-sided → two-sided
  (forward + backward): `gp01 → gp11` unblocked 32,316 (to 7,884 nt) →
  28,536 (to 4,007) + 4,607; blocked, no path, 25,290 → 25,244 + 849. Most
  states near `:LEFT` lie within half the distance, so halving the radius
  saves little there. Grid'5000 (grappe, 64 GiB / 32 threads, repeat 1,
  30 min timeout, `--no-commit`; oar 7044599 chr01, 7044600 wheat 3B), all
  outputs equal to `_15`/`_20`'s. No path: two-sided takes about the time of
  the easier orientation in both orientations (chr01 1.5 582–588 s → 2–3 s,
  2.0 72 s → 1.5–1.7 s; 3B 1.5 TIMEOUT → 10–17 s, 2.0 704–893 s → 6 s).
  Path exists: slower. chr01's 8 slow instances, 1.4–3.3× on 1.5 (507–578 s
  → 755–1,752 s) and 1.5–2.6× on 2.0 (57–101 s → 99–208 s); 3B's 6 long ones
  on 2.0: 4 OOM (one-sided 1 OOM), 185 → 901 s, and one faster, 675 → 449 s
  (1.5 times out on all 12 runs). 3B short on 1.5 is mixed (TIMEOUT → 38 s,
  151 → 10 s, but 6.7 → 64 s).
- `reachability_between_annotations_twosided_incr_20` (2026-11-18, user
  request, on trial; 2.0 only, user decision) is `_twosided_20` with μ kept
  in a row (dir 2, node 0, sign 0) of the CTE: each iteration joins only
  the working table's dir 0/1 rows with the other side's rows in
  `recurring.reachable`, takes `LEAST` with the stored μ (`LEAST` ignores
  NULLs on 2.0), and emits the μ row only if that is shorter, so the
  recursion still ends. The same μ as recomputing it from all rows: a pair's
  current lengths meet when the later of its two rows is in the working
  table, and `recurring` holds the working table's rows. The answer is the
  μ row (none if the sides never met). Same outputs as `_20` and
  `_twosided_20` on covid 256/2048 (36 instances) and on `:LEFT` = `:RIGHT`
  (31). G5K test on 3B (oar 7047537, grappe, 64 GiB / 32 threads,
  duckdb20, repeat 1, 30 min, `--no-commit`), all outputs agreeing: it is
  killed by the kernel on the same 4 long runs as `_twosided_20` (`_20`: 1
  of them); on the 2 long
  runs it finishes, 0.76× and 0.92× `_twosided_20`'s time (901 → 685 s,
  451 → 416 s), still slower than `_20` on one (188 s) and faster on the
  other (672 s); short and no_path within 2% of `_twosided_20`. `_20` and
  `_twosided_20` within 7% of oar 7044600's times. Its plan explains the
  OOMs being unchanged: DuckDB still builds the join's hash table on
  `recurring.reachable` (the whole table, in every iteration) and probes it
  with the working table; profiled on covid 2048 `gp01 → gp11` unblocked,
  it reads 11.46 M rows of the ~33,000-row table twice (once more for the
  stored μ, read by `WHERE dir = 2`), against none for `_20`, whose `:RIGHT`
  bound is a `RECURSIVE_KEY_JOIN` into the CTE's own key table.
- Archived on 2026-11-19 (user decision) to
  `queries/_archive/reachability_between_annotations/`: the first
  `_twosided_20` (as `…_twosided_fulljoin_20.duckdb.sql`) and
  `_twosided_incr_20`. `_twosided_15` still runs the first design on 1.5, so
  query `…_twosided` is not the same algorithm on 1.5 and 2.0.
- Since 2026-11-19 (user request), `_20` and `_twosided_20` compute their
  node sets once, in `AS MATERIALIZED` CTEs before `reachable`
  (`rightnodes` and `blockednodes`, and `leftnodes` in `_twosided_20` only,
  for its backward rule; `:LEFT` is read once anyway, by the seeds),
  instead of correlated
  subqueries on `annotations` in the step: covid 2048 `gp01 → gp11`
  unblocked, `_20` read `annotations` 1.49 M times (37,294 rows) and now
  9,272 rows once; operator time 0.61 → 0.10–0.13 s. `_15` and SQLite were
  left unchanged then (user decision; `_15` got them later the same day, see
  below). `_20` still checks "not yet at `:RIGHT`" on
  the row's own node, before the join with `edges`.
- `_twosided_20` (since 2026-11-19, user request) is `_twosided_incr_20`
  with: the meeting written as an equality on the whole key (the working
  row's other dir, node, sign), and the stored μ looked up by its key
  (2, 0, 0): both are `RECURSIVE_KEY_JOIN`s, with no read of the whole table
  (a `1 - dir = dir` join condition was a `HASH_JOIN` built on
  `recurring`); and the user's backward rule, the forward one mirrored: a
  backward step from z onto y (edge y → z) needs z not `:LEFT`, and y
  `:LEFT` or not `:BLOCK` (the first design checked the forward rule on the
  same edge, so it kept blocked dead ends and went on through `:LEFT` when
  `:LEFT` is not `:BLOCK`). Still exact (sketch): every f + b is at least a
  legal path's length (a blocked meeting state is a seed of one side, so the
  walk's start or end; the backward rule does not stop at other `:RIGHT`
  states, so the walk may pass one, and then its prefix up to it is a
  legal, shorter path); and cutting a shortest path at its first `:RIGHT`
  state, then at its last `:LEFT` state before it, gives a legal path no
  longer, with no `:LEFT` or `:RIGHT` state inside, on which every forward
  and backward step passes both rules, so the halving argument above
  applies to it. Covid 256/2048, all 36 instances and `:LEFT` = `:RIGHT`
  (31, blocked or not): same outputs as `_15`, `_20`, `_twosided_15` and
  `_twosided_incr_20`; runner, 180 experiments agreeing. Covid 2048
  `gp01 → gp11` unblocked: 0.32–0.36 s against 0.11–0.16 s for the new
  `_20`; backward rows 849 → 838 on `gp01 → gp11` `Gene`-blocked.
  On no-path instances the no-path stop fires one iteration after the small
  side's last change, which includes length improvements long after its last
  new state (covid 2048 `gp01 → gp11` `Gene`: backward 849 rows, last new
  state at iteration 29, last change at 42; forward stops at 43 with 25,244
  rows, already 25,086 by iteration 30): in lockstep the large side finds
  most of its states meanwhile. Expanding only the smaller side would need a
  waiting side's rows carried over explicitly, since the working table holds
  only the rows changed in the last iteration.
- 3B, grappe-10, 64 GiB / 32 threads, duckdb20, repeat 1, 30 min,
  `--no-commit` (oar 7052663, commit 055a2cd), against oar 7047537 (grappe-5,
  the archived versions): every run finishes, no OOM, each instance one
  output hash across both jobs. Peak memory: Kwollect's node MemTotal −
  MemAvailable, 15 s samples, idle node ~1.8 GiB (in 7047537 every kill
  showed ~46.4 GiB: the cap pins one NUMA node, and grappe's has ~46 GB, so
  every grappe run in these notes was really capped at ~46 GB, not 64 GiB).
  New `_20` against the old: long 2.7–3.1× faster (852 → 278 s,
  188 → 64, 1,415 → 471, 896 → 304, 672 → 248, and the run the old one was
  killed on, 652 s), peaks 17–28 GiB against 19–41; no_path, slow
  orientation, 717–894 → 246–302 s. New `_twosided_20`: long 75–892 s at
  26–45 GiB, slower than the new `_20` on 5 of 6 (1.3–2.3×) and faster on 1
  (248 → 75 s); no_path 6 s in both orientations (new `_20`: 246–302 s or
  5 s); short 6 s (new `_20` 5–10 s).
- Since 2026-11-19 (user decision, after oar 7052663), the two-sided query
  described above is DuckDB 2.0's only reachability query, under the name
  `_20` (so query `reachability_between_annotations`, as `_15` on 1.5); the
  one-sided `_20` with node sets is archived as `…_onesided_20.duckdb.sql`.
  Until the 1.5 change below, query `reachability_between_annotations` ran
  one-sided on 1.5 and two-sided on 2.0, and query `…_twosided` on 1.5 only. The notes above that name `_twosided_20` (since
  2026-11-19) and "new `_twosided_20`" mean this file; "new `_20`" means
  `…_onesided_20`.
- Since 2026-11-19 (user decision), DuckDB 1.5 runs the same design: the
  first `_twosided_15`, renamed `_15`, with the node sets and the user's
  backward rule; the one-sided `_15`, given the node sets first, is archived
  as `…_onesided_15.duckdb.sql`. So query `…_twosided` no longer exists, and
  query `reachability_between_annotations` is two-sided on both versions.
  1.5 cannot use the 2.0 query's key lookups: its binary has no
  `RECURSIVE_KEY_JOIN`, and every join with `recurring.reachable` is a
  `HASH_JOIN` built on the whole table, in every iteration (the meeting
  self-join, and the strict-improvement `LEFT JOIN` that 1.5 needs without
  `MIN` in `USING KEY`). It also reads `edges` and `nodes` again in every
  iteration (covid 2048 `gp01 → gp11` unblocked: 38 M rows of the
  58,633-row `edges`), where 2.0 reads them once. Covid 256/2048: same
  outputs as `…_onesided_15` and `_20` on the 36 instances, 31 on
  `:LEFT` = `:RIGHT` (blocked or not); runner, 108 experiments agreeing.
  Profile, covid 2048 `gp01 → gp11` unblocked: `annotations` read 9,272
  rows instead of 29.2 M, latency 2.77 → 2.35 s; for the one-sided `_15`,
  the node sets took it from 3.70 to 2.89 s. In the notes above, written
  before this change, `_15` means the one-sided query (now
  `…_onesided_15`, without node sets then), and `_twosided_15` the first
  two-sided design, whose file is gone: the current `_15` is its successor,
  with the node sets and the new backward rule. Not run on Grid'5000 yet;
  the first design on 1.5 was 1.4–3.3× slower than one-sided on chr01's
  slow path-exists instances.
- First runs of the two-sided `_15`/`_20` on large graphs (commit 5629d23,
  grvingt, 64 GiB / 32 threads, repeat 1, 30 min, `--no-commit`; oar 7055281
  3B on grvingt-24, 7055282 chr01 on grvingt-63): no error, no OOM, 1.5 and
  2.0 agree on every instance. grvingt has rotational disks (grappe: SSD)
  and an older CPU: every query there pays a floor of ~30 s on 3B and
  ~7 s on chr01, likely cold reads (not checked), so the times below compare
  only roughly with grappe's (oar 7044599/7044600/7052663).
  2.0: chr01 long 23–33 s (grappe, one-sided before node sets: 62–101 s);
  3B long 108–973 s, peaks 27–51 GiB (grappe, one-sided with node sets:
  64–652 s); no_path and short at the floor. 1.5: chr01 long 575–1,307 s
  (grappe, one-sided before node sets: 513–578 s; first two-sided design:
  917–1,752 s), the short `NM_014458.4` pair 476–1,139 s (one-sided
  507–551 s), no_path 7–8 s in both orientations (one-sided: 582–588 s in
  the slow one); 3B long all TIMEOUT (as one-sided and the first design),
  no_path 33–41 s (one-sided: TIMEOUT in the slow one), short 32–94 s.
- Since 2026-11-20 (user request), the SQLite query also reads `:RIGHT` and
  `:BLOCK` unitigs from `AS MATERIALIZED` CTEs (`rightnodes`,
  `blockednodes`) instead of subqueries on `annotations`. Of the other
  DuckDB changes, none applies: no meeting test or best-length bound (one
  reference to the CTE per step, no aggregate on it), no keyed table. Time
  for the first 3 M rows (`LIMIT` on the outer query, which stops SQLite's
  recursion), unblocked: covid 256 `gp04 → gp10` 12.5 → 10.4 s, covid 2048
  `gp01 → gp11` 15.6 → 11.5 s (3.53.4, laptop). Instances still either
  finish in ~0.02 s or time out, since rows are walks. Covid 256/2048,
  30 s timeout: same outputs as before and as DuckDB `_20` on the 12
  `short` and 12 `no_path` instances; the 12 `long` ones time out in both.
- Archived on 2026-11-09 to `queries/_archive/reachability_between_annotations/`,
  never faster than the plain queries (measurements below):
  `…_dijkstra_15`/`_20.duckdb.sql` are Dijkstra: rows carry `settled`; each
  iteration takes the unsettled rows of minimum length from
  `recurring.reachable` (the working table holds only the last iteration's
  rows), settles them, emits their extensions, and stops once the working
  table holds a settled `:RIGHT` row (it holds the row's iteration, so this
  is the same as looking in `recurring.reachable`, without reading all of it).
  Extensions are cut by the same `:RIGHT` bound as in the plain
  `reachability_between_annotations_15`/`_20`. `_15`
  emits only the extensions that strictly improve on `recurring.reachable`
  (required: 1.5 has no aggregates in `USING KEY`, and without the filter
  covid 256 answers 85 instead of 74); `_20` emits all of them and its key
  aggregates `MIN(length), BOOL_OR(settled)` drop the others, so a settled
  row is never overwritten. On 2.0, `_15`'s filter is slower than the
  aggregates alone: covid 2048 `gp01 → gp11` unblocked 9.9 s against 7.6 s,
  no-path pair 0.95 s against 0.78 s (2026-11-07). One iteration per
  distinct distance, each scanning `recurring.reachable`: on covid 2048
  unblocked, 7.6 s (2.0) and 12 s (1.5) against 0.41 s for the pruned `_20`.
- Computing `_20`'s extension length once, in a subquery the bound filters
  on, was slower: 0.46 s against 0.41 s on covid 2048 `gp01 → gp11`
  unblocked, 0.31 s against 0.23 s on covid 256 (2026-11-07); on chr21
  (grappe) the same within noise, and on the laptop's chr01 10–15% faster.
- All DuckDB variants on chr21, grappe-4/-12 (80 threads), the `.params`
  pairs; plain: median of 3, Dijkstra: 1 run, 300 s timeout (2026-11-07,
  `~/params-pick/chr21/out/set-A.md`, `set-B.md` on Nancy):

  | pair | `_20` | `_20`, length once | `_15` on 2.0 | `_15` (1.5) |
  |---|---|---|---|---|
  | short (640 nt) | 0.24 s | 0.21 s | 0.23 s | 0.31 s |
  | long (1677 nt) | 10.6 s | 10.8 s | 17.2 s | 48.1 s |
  | no path | 14.6 s | 14.9 s | 30.1 s | 73.2 s |

  | pair | `_dijkstra_20` | `_dijkstra_20` + filter | `_dijkstra_15` on 2.0 | `_dijkstra_15` (1.5) |
  |---|---|---|---|---|
  | short | 0.19 s | 0.20 s | 0.19 s | 0.21 s |
  | long | 47.3 s | 66.7 s | 66.3 s | 226.6 s |
  | no path | > 300 s | > 300 s | > 300 s | > 300 s |

  Dijkstra settles one distance per iteration, each reading the whole table:
  with no path it settles every distance up to the farthest reachable state
  (21,377 nt on chr21), where the plain query needs one round per edge of
  depth (321).
  SQLite on the same pairs (3.53.4, 900 s timeout, `set-C.md`, `set-D.md`):
  short 0.03 s for both queries; long and no path time out for both, the
  Dijkstra variant included, though it stops at the first `:RIGHT` row.
  Its rows are (state, length, iter) and `UNION` merges only equal ones:
  counted with a script (`~/params-pick/rowcount/rowcount.py` on Nancy,
  2026-11-08), the rows it
  processes before d* pass 30M by length 1231 of 7984 on covid 256
  `gp01 → gp11` unblocked, 30M by 235 of 7765 on covid 2048, and 200M by 1089
  of 1677 on chr21's long pair. Dropping `iter` (rows (state, length), a
  length bound for termination) would leave 15.7M, 143M and 470M rows: too
  many as well, since SQLite cannot drop a longer path to a reached state.
- `…_dijkstra.sqlite.sql` (archived too) relies on how SQLite runs a recursive CTE: a
  queue from which one row is taken at a time (the recursive step sees only
  that row), in the order of the step's `ORDER BY` (documented), output
  lazily so that the outer `LIMIT 1` stops the recursion (not guaranteed by
  SQL; checked on 3.53.4). Rows leave by non-decreasing length, so the first
  `:RIGHT` one is the minimum. It still enumerates walks: the step cannot see
  which states were reached, so it cannot drop longer walks, and with no
  path it does all the plain query's work. Covid 256 `gp01 → gp11`
  unblocked still passes 300 s (2026-11-04).
- vizitig's own decoding of node data keys runs one SQL query per distinct
  metadata (~5 ms each, ~105 s for `chr21_k31_f1`'s 21,012), so
  `copy_to_networkx()` on a vizitig graph took 474 s on `chr21_k31_f1`.
  `utils/vzgraph.py` maps raw keys by arithmetic instead (`decode_key`).
- networkdisk rebuilds and hashes its query objects in Python on every call
  it has not cached. On `chr21_k31_f1` (warm OS cache, first access to each
  node): `n in G` 0.47 ms, `G.nodes[n]["sequence"]` 1.8 ms,
  `G.successors(n)` 2.7 ms, `dict(G.nodes[n])` 13.5 ms (one query per key),
  against 16–25 µs with `utils/vzgraph.py` (29–547×). Asked again about the
  same nodes, networkdisk answers from its cache: 3–20× only. Bulk calls
  (`G.degree()`, `G.nodes(data=…)`, iterating edges) are one query each.
- `Exon(transcript:X)` does not denote one exon. GFF exon lines have no
  `ID=`, so vizitig names them after their `Parent=` transcript, then merges
  all features sharing a `(type, id)` into one metadata spanning
  `[min start, max stop]`. The label covers the whole transcript, introns
  included: on `chr21_k31_f1`, its node set equals the transcript label's for
  5,581 of 5,586 transcripts. The same merge hits GFF3 CDS split over several
  lines (chr21 32–34 Mbp, RefSeq GFF: 9,189 of 9,391 CDS-labelled unitigs
  overlap no CDS segment), and every GTF input, since vizitig names GTF lines
  after their `transcript_id` (10,060 of 11,325 exon-labelled unitigs
  intronic, against none with GFF3 per-exon IDs). A feature of at most k
  bases (GFF/GTF length ≤ k+1) is never tagged.
- vizitig keeps the line's `\n` in an id read from a GFF line's last
  attribute: on `chr21_k31_f1`, every `Five_prime_UTR`/`Three_prime_UTR`
  label (1,662 labels, 633,445 rows) is `Type(transcript:X\n)`. Every engine
  sees the same string.
- In SQLite, `annotationid IN (SELECT id …)` against the `(node, annotationid)`
  primary key becomes one key probe per listed id, not one range scan over
  the node's rows: with integer annotation ids, the `:BLOCK` test of
  `reachability_between_annotations` written this way was ~15% slower on
  `covid_001000g_k31_f1` than the string prefix test. A correlated
  `EXISTS (… annotation_names.id = annotations.annotationid …)` keeps the
  range scan.
- `reachability_between_annotations` looks `:LEFT`/`:RIGHT` up inline, one
  scalar subquery per use. Resolving them once in CTEs instead was no faster
  in SQLite and 13–42% slower in DuckDB, `NOT MATERIALIZED` included
  (`covid_001000g_k31_f1`, 2026-10-05).
- `reachability_between_annotations`'s SQL enumerates walks, not states (a
  row is `(node, sign, length, iter)`), so on human graphs its cost explodes
  with the unblocked region reachable from `:LEFT`. On `chr21_k31_f1`
  (2026-10-05): pairs whose Dijkstra settles ≤ 43 (node, sign) states run
  instantly; one settling ~200 passes 180 s in SQLite; `NM_006585.4-2 → -3`
  (length 2756, region > 300 k states) passes 300 s in SQLite, takes 52 s on
  `nx_sqlite_signed` and passes 600 s on `networkdisk_signed`. State count
  alone does not predict the cost: covid pairs reaching ~6,000 states and a
  chr08 pair reaching 827 finish, a chr08 pair reaching 106 passes 60 s.
- On the human graphs, the exon-free unitigs reachable from an exon are
  either a few hundred (node, sign) states at most or one giant component:
  1.26 M of chr21's 1.42 M states, 3.64 M of chr08's 4.11 M, reached from
  ~80% of exons. Until 2026-11-13 the `.py` had no early exit, so any pair in
  it explored the whole component (`nx_sqlite_signed`: ~55 s on chr21,
  165–210 s on chr08). It now runs a bidirectional Dijkstra from a
  virtual source (weight-0 edges to the `:LEFT` states) to a virtual sink
  (an edge of weight len(r) from each `:RIGHT` state r), on the graph
  wrapped in `WithEnds` (`_succ`, `_pred`, `in` and `is_directed` only).
  The Dijkstra is a copy of networkx 2.8's `bidirectional_dijkstra` keeping
  only distances: networkx's builds the path to every node it relaxes
  (`paths[dir][w] = paths[dir][v] + [w]`). On covid 256/2048 it gives the
  old outputs.
  Its per-node cache `unitig()` holds (is `:RIGHT`, is blocked, length)
  since 2026-11-18 (user decision); it held the node's label and type sets,
  ~1 KB per node, tens of GB on barley's giant component (a likely cause of
  its `OOM`). An entry still costs ~150–200 B (unbounded cache), on top of
  the search's own dicts: whether barley now fits is not known. Same outputs
  on covid 256/2048 (36 instances); covid 2048 `gp11 → gp01` unblocked:
  peak RSS 62 → 52 MB.
  Exons of different genes are often linked through it by 1.5–9 kb paths.
  Consecutive exons often share a unitig (a trivial path): the params avoid
  such pairs.
- `reachability_between_annotations_smaller.py` (2026-11-17, user request;
  in `queries/_archive/reachability_between_annotations/` since the same
  day, user decision: no faster than the alternating `.py`, see below)
  is the same Dijkstra, but pops from the side with fewer reached, unsettled
  states (`len(seen[dir]) - len(dists[dir])`, forward on ties) instead of
  alternating, as `nx.bidirectional_shortest_path` does for BFS levels. When
  a heap empties it returns `finaldist` if set: under that schedule one side
  can settle the other's root before the other side pops it, so networkx's
  "settled from both sides" stop may never fire (alternation settles both
  roots in the first two pops). It is exact because each root starts in its
  side's `seen`: the emptied side, having settled everything it reaches,
  relaxed the other root if reachable, which set `finaldist` to the shortest
  length (every candidate being a real path's). Same outputs as the `.py` on covid 256/2048
  (18 instances each, both `nx_sqlite_signed` engines); times there are
  mostly startup (0.15–0.5 s), `_smaller` 0.74–1.09× per instance (median by
  group). Grappe, capped at 64 GiB / 32 threads, `nx_sqlite_signed`
  (job 7044217, 2026-11-17, `results/2026-11-17-15-40-36-UTC-oar7044217` on
  Nancy, not committed), all 36 instances agreeing: covid 2048, 0.2–0.7 s
  either way, `_smaller` −45 % to +8 % (mostly faster); human chr01, no difference beyond
  noise: long 12.6–27.3 s, `_smaller` −6 % to +1.3 %; short 0.46–1.7 s,
  no_path 0.45–0.52 s (one side exhausts quickly in both). Wheat 3B, same
  setup (job 7044226, `results/2026-11-17-16-00-22-UTC-oar7044226`), 18
  instances agreeing: long 26–61 s, `_smaller` 0.94–1.02×; short and
  no_path 0.26–0.53 s. Whether the two schedules pop different states was
  not checked. No committed run has `_smaller` rows.
- `bicoloured_bubbles`'s two-sided SQL (run until 2026-11-17, now in
  `queries/_archive/bicoloured_bubbles/`) seeds its bidirectional search with every
  pair of endpoints s < t (every ordered pair before 2026-11-16, when the
  output's s < t filter moved to the seeds), every pair of signs and both
  colours: 4 × |E|² rows (8 × |E|² before), E the
  nodes having both colours and tagged with `:REGION`. Without `:REGION`
  (E = B, all nodes having both colours; 2026-10-24) |B| was 1.8 k–24 k on
  covid 128–32768 (`BS007347.1`/`BS010629.1`), 0.42 M / 2.9 M on human
  chr21 / chr01 (GRCh38/HG002_mat), 18 M / 28 M on wheat 2D / 3B, 33 M on
  barley 1H; covid 256 (2.8 k) took 65 s in DuckDB, 155 s in SQLite. Hence
  `:REGION`: on covid 256, `Gene(gene-GU280_gp02)` (|E| = 305) takes 0.4 s
  and 2 s. Wheat and barley carry only Exon labels, the largest holding
  ~400–520 (wheat) and ~2.5 k (barley) nodes of B.
- The one-sided SQL (written 2026-11-16 as `bicoloured_bubbles_onesided`,
  `bicoloured_bubbles.{sqlite,duckdb}.sql` since 2026-11-17, user decision) avoids that pairing: it
  extends the paths from each endpoint state (2 × 2 × |E| seeds), as the
  `.py` does, and a path ends when its next step is onto an endpoint (an
  edge to one, from the seed itself, is a path of either colour). Its rows
  are a sum over endpoints, not a product over pairs of them; its s < t
  filter is in `paths`, the earliest point where t is known, so each path
  is also built reversed from t, then dropped.
  The two-sided SQL stops each pair's halves when one of them dies, but
  stores every left half with every right half. Same output as the
  two-sided SQL on covid 256/2048 (3 `:REGION`s each, SQLite and
  DuckDB 1.5.5/2.0.0) and on covid 256 with every node of B an endpoint;
  two-sided with ordered pairs → two-sided with s < t → one-sided, covid
  2048 `gp02`: SQLite 31 → 15.6 → 0.55 s, DuckDB 2.0 0.68 → 0.40 → 0.06 s;
  covid 256 with E = B, DuckDB 2.0: 7.8 → 3.0 → 0.05 s (laptop, 2026-11-16).
  Wheat 2D, its 3 `:REGION`s (16, 4, 34 rows), grdix capped at 64 GiB / 32
  threads (job 7036348, `~/bb-onesided-20261116/` on Nancy), two-sided →
  one-sided: SQLite 28, 28, 36 → 22 s; DuckDB 1.5 7.0, 7.6, 10.6 → 5.3–6.7
  s; DuckDB 2.0 7.4–7.7 → 6.8–7.0 s. The one-sided times hardly vary with
  `:REGION`, so they are likely the colour and endpoint setup (not checked).
- `bicoloured_bubbles`' SQL never extends onto an endpoint: its recursion
  finds the paths with an internal node, the step onto t is added after it
  (in `paths`), and an edge between two endpoints is a path of either
  colour (joined in at output in the two-sided SQL). Letting the search
  step onto s or t gave walks through them (human chr21, `TMPRSS2`: a pair
  whose GRCh38 "path" went back through s, 70 (s, t) pairs instead of 69;
  fixed 2026-10-25).
  Its lists hold signed states, projected onto node ids at output, and a
  step onto a state already on the path is refused (in the two-sided SQL,
  except the one meeting the other half's current state; as in the `.py`,
  LadybugDB's `ACYCLIC` and Neo4j's `_all`). Before, the step was taken but
  not listed, so a walk with a loop printed a list that was not its route.
  The extra membership test cost the two-sided SQLite 13–33 % (chr21
  `TMPRSS2` 73 → 97 s); DuckDB 9 s there.
- DuckDB 1.5.5 prints a deprecation warning on stdout for the `x -> …`
  lambda syntax, which the runner reads as output rows (4 extra rows,
  `MISMATCH`): write `lambda x: …`.
- `bicoloured_bubbles.params`' `:REGION` (2026-10-25): covid, human: the
  largest label the SQLite query finished in 600 s on Grid'5000 with a row.
  Wheat, barley: SQLite timed out even with 30 endpoints, so the label is the
  largest (≤ 2,000 endpoints) with an (s, t) pair by a reachability check in
  Python that matched the SQL's pair counts on covid and human; SQLite then
  ran past 30 min (timeout) on the wheat and barley rows. Historical: those
  timeouts were all measured (on grappe, with `edges_target`) with the SQL
  from before that day's fix (98fd63b), whose halves stepped onto states
  already listed without listing them, so walked on through them. Every
  recorded run since finished in SQLite: wheat 2D `Exon(id-LOC123054924)`
  40 s (grappe, 2026-10-25), 50 s (grvingt, 2026-11-11), 36 s two-sided and
  22 s one-sided (grdix, 2026-11-16); wheat 3B 57 s, 78 s; barley 1H 341 s,
  233 s. The fix as the cause is an inference from these runs, not rerun.

## DuckPGQ

Read in DuckPGQ's source at `9c11bc192a` (`src/core/functions/table/match.cpp`)
and checked on its build for DuckDB 2.0.0, 2026-11-07:

- Path modes other than `WALK` (`TRAIL`, `SIMPLE`, `ACYCLIC`) parse but are
  rejected ("not implemented yet"), as are `ALL SHORTEST` and top-k; an
  unbounded `WALK` needs `ANY SHORTEST`; a quantified part is a single edge
  ("Recursive patterns are not yet supported"), so the inner nodes of a
  path cannot be constrained in the pattern.
- A bounded quantifier `-[e]->{l,u}` does not enumerate walks: it becomes the
  condition `iterativelength(…) BETWEEN l AND u` on the endpoints, the length
  of a shortest walk. On the edges 1→2, 2→3, 3→1, 1→3, `{1,3}` gives one
  row for (1, 3), not three, and `{2,3}` none, though walks of length 2 and
  3 exist. A path variable gets the shortest path only.
- `ANY SHORTEST` counts edges. Hence `reachability_between_annotations.duckpgq.sql`
  does not use `MATCH`: it builds a CSR of the edges into unblocked nodes or
  `:RIGHT`, out of non-`:RIGHT` nodes, plus a virtual source with an edge of
  weight len(v) to each `:LEFT` node and a virtual sink with an edge of weight
  0 from each `:RIGHT` node (`create_csr_vertex`, `create_csr_edge`), and
  calls `cheapest_path_length`, a batched Bellman–Ford, once, from the source
  to the sink. No `:MAXDEPTH`: the graph's edges have positive weights (only
  the sink's in-edges and two self-loops weigh 0), so a shortest walk is simple.
  The sink since 2026-11-19 (user decision); before, one lane per `:RIGHT`
  node, all from the same source, cost about proportional to their number
  (covid 32768 short 362 s against duckdb20's 0.6 s, run of 2026-11-11).
  Laptop, covid 256/2048, 18 instances each and `:LEFT` = `:RIGHT`, outputs
  equal to duckdb20's, ≤ 1.2 s each (covid 2048 `gp11 → gp01`: 194 s before). `cheapest_path_length` has
  no early stop: with few `:RIGHT` nodes the sink costs time. Human chr21,
  9 pairs both ways: ~20 s against ~10 s with a path, equal without; kept for
  covid's gain, both far behind duckdb20's ~1.5 s (2026-11-19, user decision).
- `simple_bubbles.duckpgq.sql` matches one path x → y → z (y of length
  2k − 1) and pairs two such paths by a self-join on (x, z) in SQL, outside
  `GRAPH_TABLE` (2026-11-19, user decision). Matching both paths in one
  `MATCH` let the planner pair the middles on `firstpath < secondpath` alone,
  a cross product of the (2k − 1)-long states: covid 256 0.4 s / 647 MB →
  0.08 s / 49 MB, covid 2048 unchanged (0.1 s), same rows as before and as
  duckdb20 (the CTE is materialized once: one CTE node, two CTE scans). Human
  chr21, laptop: the old query reached a 13.9 GB footprint and failed when
  its spill and macOS's swap filled the disk; the new one 40,950 rows (as
  duckdb20), 0.13 s / ~98 MB.
- Bicoloured bubbles needs every simple path, with conditions on inner
  nodes: not expressible (`# <not_expressible> duckpgq`). A "hybrid" query
  (DuckDB's recursive CTE reading `edges` through `GRAPH_TABLE`) was
  dropped: it measured DuckDB, not DuckPGQ (covid 256: within noise of
  `duckdb20`, same output). One shortest path per colour would lose rows.
