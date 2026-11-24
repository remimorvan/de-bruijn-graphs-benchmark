# E: exports and physical schema review

STATUS: DONE (final advisor points applied: confound check, link check in both stores, QLever margin, disk constraint)

## Sources read
- CONTEXT.md, docs/engines.md, .agents/export.md (full), export_dbs/export_qlever.sh, templates/Qleverfile.template,
  export_pg.sh, templates/csv_to_pg.cypher, export_rdf.py, utils/rdf_to_from_raw_data.py
- results export.csv of all 10 oar runs; export_logs/ of covid_032768g (oar7015187) and barley (oar7015937)
- databases.csv of all runs (colourings column)

## Export failures (per engine)

### LadybugDB
- Failures: covid 32768 OOM (cgroup, pool 80%/2/3 at the time; 11-11 log: `Killed ... exit 137`), barley OOM (cgroup).
  Since d7c54af the export pool is 1/2 of the cap; 7ff8d02 records it still fails (covid 32768 MEMLIMIT after 90 s, pool full,
  oar 7036338; barley cgroup-killed after 27 min, oar 7036339). Known, decided: pool size not to be re-proposed.
- The export log does not say which COPY died (lbug -s; stdout streamed but no per-statement echo). Very likely `COPY HasColour`:
  covid 32768 has 818.6 M colourings vs 250 k edges / 70 k nodes; barley 3.75 G colourings vs 331 M edges.
- EXPERIMENT (laptop, lbug 0.22.0, covid 2048 CSV, 21.5 M HasColour rows, only Unitigs+Colours+HasColour loaded;
  script e_scratch/lbug_run.sh). Peak RSS (/usr/bin/time -l), pool unlimited (default):
    both directions + abundance (current schema): 2092 MB (2451 MB on a re-run), file 213 MB
    WITH (storage_direction='fwd') + abundance:    1552 MB, file 98 MB
    both, no abundance column:                      1907 MB, 213 MB (abundance -1 compresses to ~0 on disk)
    fwd, no abundance:                              1323 MB, 98 MB
  Minimum pool (-d) for one COPY of the 21.5 M rows, current schema: 1024 MB fails (`Buffer manager exception: Unable to
  allocate memory! The buffer pool is full`), 1536 MB passes. 256 MB fails for fwd-no-abundance too. => COPY of a rel table
  needs ~50-70 B of pool per row; it does NOT spill its CSR build. Extrapolated: covid 32768 (818.6 M rows) needs
  ~40-57 GB of pool with the current schema (>32 GiB = 1/2 cap: matches the observed MEMLIMIT); barley (3.75 G) ~190-260 GB:
  no pool setting under 64 GiB can fit barley with a single COPY.
  Chunked COPY (4 COPY statements of 5.4 M rows each, into the same rel table): passes with -d 1024 (where the single COPY
  fails), fails with -d 512 at the 4th chunk's post-commit checkpoint (16.2 M rows committed). File 344 MB vs 213 MB (CSR
  less compact after appends). => chunking lowers the per-COPY need but the checkpoint cost grows with the existing table; not
  a clean O(chunk) bound. Gain on covid 2048: ~1.5x.
  storage_direction='fwd' is a real LadybugDB 0.22 option (`'bogus'` -> `Cannot parse bogus as ExtendDirection`), and a
  backward pattern `(c:C)<-[:H]-(u:U)` still answers correctly on a fwd-only table (planner extends forward).
- Levers (none is a pool change): (a) `WITH (storage_direction='fwd')` on HasColour, HasAnnotation, Of (queries only go
  Unitigs->Colours, Unitigs->Annotations, States->Unitigs; to check per query plan): ~-26 % peak, -54 % file;
  (b) drop `abundance` from HasColour (constant -1, never read): another ~-10 %; (c) chunked COPY of colors.csv: ~1.5x.
  Combined maybe ~2x: plausibly flips covid 32768 (~40-57 GB -> ~20-30 GB < 32 GiB) -- UNVERIFIED at scale; does not
  flip barley. (d) The only lever that fits barley: a different modelling of colours for the property graphs, e.g.
  `Unitigs.colours INT32[]` (one list per unitig; 3.75 G ints = 15 GB, node-table COPY which does spill?) -- changes the
  Cypher of bicoloured_bubbles (query semantics unchanged but query text yes): user decision.
- FOLLOW-UP EXPERIMENTS (after advisor):
  * Synthetic States (10 M) + To (30 M, out-degree 3 like barley's 662 M signed edges / 212 M states), e_scratch/syn/run.sh:
    States COPY needs a pool of 256-512 MB (26-51 B/row), peak RSS 843 MB; To COPY needs 512-1024 MB more (17-34 B/row),
    peak RSS 2.27 GB (fwd-only 2.08 GB). Extrapolated to barley (ESTIMATE): States ~5-11 GB, To ~11-22 GB of pool, before
    HasColour. So barley's earlier COPYs alone take a large part of the 32 GiB pool; HasColour (3.75 G rows, ~25-70 B/row)
    cannot fit at all. Barley's LadybugDB export is out of reach by any knob; covid 32768 is the only cell in play.
  * RSS exceeds the pool by ~1 GB in every saturated run (To -d 1024: RSS 2,063 MB; HasColour -d 1536: 2,615 MB): LadybugDB's
    COPY uses memory outside the buffer pool (CSV reader / hash-index build), so `-d` does not bound RSS under the cgroup.
  * Chunked COPY does NOT bound the pool: with 4 or 16 chunks, fwd or both directions, -d 256/512, the post-commit
    checkpoint of a later chunk fails (`Transaction committed successfully, but the post-commit checkpoint failed ...
    Unable to allocate memory`), twice with a crash (`Trace/BPT trap: 5`). Checkpoint memory grows with the table. Ruled out.
  * fwd-only single COPY with -d 512: fails (as both-directions does at 1024). Threshold between 512 and 1536 not bisected.
  * Colours as a list property `Unitigs (node, sequence, colours INT32[])`, COPY from a CSV built by DuckDB
    (`list(colorid ORDER BY colorid)` per node): pool need 384-512 MB vs 1024-1536 MB for the HasColour rel (~3x less), file
    34 MB vs 213 MB; peak RSS still ~1.46 GB (outside-pool memory). Extrapolated (ESTIMATE): covid 32768 ~15-20 GB of pool
    -> plausibly fits under the 32 GiB export pool; barley ~70-90 GB -> no.
  => LadybugDB, covid 32768: candidates (all unverified at scale) are (i) colours as a list property (best measured,
  needs the bicoloured_bubbles Cypher rewritten: `list_contains(u.colours, <id of :COLORTOP>)`; same result set expected);
  (ii) HasColour fwd-only + no abundance (~-35 % peak RSS; plan risk to check). Barley: none.
### Virtuoso
- export_virtuoso.py: the Virtuoso stage itself runs `process_db` (writes the whole .nt in Python) INSIDE its 2 h cap, then
  ONE `ld_dir(work, '<graph>.nt', graph)` + ONE `rdf_loader_run()` + checkpoint. For covid 32768 the separate `rdf` stage
  (same writer, for QLever) took 3,533 s (59 min) on that node, so Virtuoso's load had only ~61 min of its 120 min.
  Barley: rdf stage 3,659 s; Virtuoso stage 8,030 s total, OOM => ~73 min of actual loading before the cgroup kill (11-12 run);
  .agents says 198 min under 0.4 buffers (oar 7036339).
- One file => one loader: Virtuoso's bulk loader parallelises across files (one `rdf_loader_run()` per loader thread,
  each taking the next file of `DB.DBA.LOAD_LIST`). OpenLink's guidance: split big dumps into many files and run
  ~cores/2.5 loaders in parallel. Here 1 parsing thread for 2.46 G (covid 32768) / 12.4 G (barley) triples.
  This is a lever different from the decided buffer share.
- Blank nodes: every colour reification node is a blank node `_:colour_<node>_<c>` (818 M for covid 32768, 3.75 G for barley),
  all in one file.
- EXPERIMENT (laptop, Virtuoso 7.2.17 via utils.virtuoso_server.VirtuosoServer, NumberOfBuffers=173 i.e. ~1.4 MB, so RSS is
  NOT buffers; peak RSS of virtuoso-t polled with ps every 0.2 s; script e_scratch/virt_load.py):
    covid 256 .nt (2.34 M triples, 0.76 M colour bnodes):        A as exported 800 MB, 7.6 s
                                                                  B bnodes rewritten as IRIs 964 MB, 6.7 s
                                                                  C one triple per colouring, no reification/abundance
                                                                    (0.83 M triples): 881 MB, 1.7 s  (4.5x faster load)
    first 2 GB of covid 2048 .nt (28.4 M triples, ~9.4 M bnodes): A as exported 1,757 MB, 92.8 s
                                                                  B bnodes as IRIs              950 MB, 69.8 s
  => with blank nodes, the loader holds ~800 MB more for ~9.4 M bnode labels (~85 B per blank node), outside the buffers,
  growing with the file (800 -> 1,757 MB from 2.3 M to 28.4 M triples). Linear extrapolation (ESTIMATE): covid 32768's
  818 M bnodes ~ 70 GB, barley's 3.75 G ~ 320 GB -- consistent with the observed 52 GB peak at covid 32768's TIMEOUT and
  barley's cgroup kill at 64 GB despite buffers at ~0.43 of RAM.
- CONFOUND CHECK (advisor): A has TWO terms per colouring (IRI `<_:colour_n_c>` + blank node `_:colour_n_c`), B one IRI. Rerun
  with A' = brackets fixed (the same blank node in all three triples):
    covid 256:            A 829 MB / A' 933 MB / B 970 MB  (all ~equal at this size; A < B there, noise-level)
    2 GB slice of 2048:   A' 1,975 MB, 79.6 s   vs   B (IRIs) 950 MB, 69.8 s   (A 1,757 MB, 92.8 s)
  => confirmed: it is the blank nodes, not the term count: ~1 GB more for 9.39 M blank nodes (~110 B each), outside the buffers.
  The 70 GB / 320 GB figures are a two-point linear extrapolation (ESTIMATE).
### QLever
- barley (oar7015937): `ERROR: ... Insufficient memory for merging 796 blocks` at 03:49 after parse (39 min, 12.43 G triples)
  + vocabulary merge (43 min) + SPO/SOP sort. STXXL_MEMORY was qlever-control's default 5G. **Known, decided**:
  export_qlever.sh now passes half the available memory (user decision 2026-11-13, .agents/export.md:382-386). Not re-run yet
  under that setting as far as the 11-1[12] runs go.
- covid 32768 (oar7015187): NOT a memory failure. Log shows index build progressing normally: parse 04:49->05:45 (2.46 G triples,
  only 0.73 M triples/s vs barley's 5.3 M/s), vocab merge until 06:18, SPO/SOP done 06:33, OSP/OPS done 06:43, pattern PSO/POS
  done 06:46, real PSO/POS started 06:46:04 -- killed by the 2 h export cap ~06:49. It was in the LAST permutation pair, and then
  only the materialized view remained. Peak RSS 56 MB = the qlever-control python wrapper only (peak_rss uses wait4; the
  killed grandchildren were never reaped, so their rusage is not counted). For barley the index builder exited by itself, so its
  5.6 GB was counted.
- Host: covid 32768 ran on grvingt-17 (local disk `media rotational`: HDD), barley on granite-9. The parse speed difference
  (0.73 vs 5.3 M triples/s) is the HDD: 173 GB .nt read in ~3,380 s = ~51 MB/s, the HDD's sequential bandwidth (while QLever
  also writes partial vocabularies). The `rdf` stage that writes the .nt on the same node: 3,533 s = ~49 MB/s, also disk-bound.
  grvingt is the default cluster since 2026-11-10 (memory note), so this is the normal environment, not a fluke.
  => on HDD, both SPARQL exports' time is ~proportional to .nt bytes, 99.96 % of which (covid 32768) are colour triples.
- Triple counts: covid 32768: 2,456,670,005 triples, 818,810,865 subjects. databases.csv: 818,568,261 colourings, 69,929 nodes,
  250,565 edges. => 3 x colourings = 2,455,704,783 = 99.96 % of the triples are colour reification.
  barley: 12.43 G triples, 4.07 G subjects; 3 x 3,750,947,478 colourings = 11.25 G = 90.5 % of the triples.
### DuckDB / DuckPGQ
- barley duckdb OOM (57 GB, 11-12) happened with keys + staging tables; **known, decided and verified**: 5a5c8ec (no keys)
  + e1da762 (no staging): barley's export took 7 min 44 s at 12 GiB peak RSS (oar 7044375, .agents/export.md:592-597).
  duckpgq on barley was SKIPPED only because duckdb failed; it is built from the .duckdb, so it follows. Expect both flipped.
- covid 32768 duckdb export OK (2,891 s, 61.9 GB peak with keys at the time).
### Neo4j
- Exported on every graph incl. barley (1,446 s, 351 GB) and covid 32768. No failure.
### SQLite
- Exported everywhere (barley 3,280 s: colors 2,362 s). No failure.

## Physical design per engine (fairness)
- Neo4j (export_neo4j.sh:77-83): uniqueness constraints (= range indexes) on Unitigs.node, States.id, Annotations.id,
  Annotations.fullname, Colours.id, GraphInfo.name; range index on Annotations.type. Nothing on Colours.name (<= 32,768 rows:
  a label scan is negligible). Fine.
- LadybugDB (csv_to_pg.cypher): only primary keys (Unitigs.node, States.id, Annotations.id, Colours.id, GraphInfo.name).
  Queries look Annotations up by fullname/type and Colours by name: scans of small node tables (annotation_names: 1e4-1e6 rows,
  colours <= 32,768). LadybugDB has no secondary index except PK; `fullname` could be the PK instead of `id`. Negligible.
- SQLite: PKs + nodes_length (node, length(sequence)) covering index + edges_target. colors PK (node, colorid): no index by
  colorid (bicoloured filters by colour scan all colors rows) -- but SQLite and DuckDB complete bicoloured_bubbles on covid
  32768/8192, wheat, barley (result.csv), so no cell to flip. Low.
- DuckDB: no keys (decided). Rows inserted without ORDER BY and preserve_insertion_order = false (sqlite_to_parquet.sql:3), so
  zone maps on node / annotationid / source are not guaranteed to prune. A sort at insertion (nodes by node, edges by
  source, annotations by annotationid) is the keyless way to get pruning back; unverified, low expected impact (hash joins dominate).
- DuckPGQ: CSR is built per query (create_csr_vertex/create_csr_edge in reachability_between_annotations.duckpgq.sql) from
  temp tables over the whole graph; DuckPGQ has no persistent CSR (it lives in the connection). Inherent, and the per-query
  filter (is_right / is_blocked) is baked into the CSR, so it could not be shared anyway. Not an export issue.
- Signed graph: one successor per edge everywhere -- checked on covid 2048: edges.csv 58,633 rows = signed_edges.csv =
  `:successor` triples in the .nt = signed_edges in _signed.sqlite. Consistent.

## Precomputed-data asymmetries
Sequence lengths / path weights (used by reachability_between_annotations, simple_bubbles):
- LadybugDB, Neo4j: `To.weight` = |target| - (k-1), stored. DuckPGQ: `pgq_vertices.length`, `pgq_edges.weight`, stored
  (and no sequences at all in the .duckpgq). SQLite: computes LENGTH(sequence) at query time, but the covering index
  nodes_length holds the computed length, so it never reads the sequence pages. DuckDB: LENGTH(nodes.sequence) at query time,
  no stored length (docs/engines.md:50-52: "DuckDB has neither") => reads the sequence column (barley: 4.2 Gbp) wherever the
  plan scans nodes, possibly at each recursion step. Virtuoso / QLever: STRLEN(?seq) at query time on the :sequence literal;
  QLever's long literals live in the on-disk external vocabulary, and the reachability query's inner subquery computes
  strlen(?seq) for EVERY :successor edge of the graph (qlever.sparql:39) before pathSearch; Virtuoso fetches ?seq per path
  step (virtuoso.sparql:16,10).
  Direction: favours LadybugDB, Neo4j, DuckPGQ, SQLite over DuckDB, Virtuoso, QLever. Lever: store a length (RDF: one
  `:length` / `:weight` triple per unitig or per successor; DuckDB: a `length` column in nodes, as pgq_vertices has). Changes
  query text, not semantics; schema change: user decision. Impact on cells: not measured here (query-side agents).
- QLever only: the materialized view `directannot` (annotation fullname -> port, 3-hop join precomputed at export,
  Qleverfile.template MATERIALIZED_VIEWS, export_qlever.sh:70) used by reachability. Virtuoso has no equivalent and walks
  port -> unitig -> annotation -> fullname. SQL has (node, annotationid) natively, so the MV gives QLever what SQL has; it is
  Virtuoso that is left without. Direction: favours QLever over Virtuoso. Note the MV is built by `qlever start` with
  qlever-control's default query memory (Qleverfile [server] sets no MEMORY_FOR_QUERIES); fine for current sizes (MV result =
  2 x annotation rows), a risk only for much larger annotation sets.
- Signed graph: precomputed for LadybugDB/Neo4j (States/To), DuckPGQ (pgq_*), RDF (ports/successor), .py (_signed.sqlite);
  SQL derives it from edges + signs at query time (a join on (source, leftsign)): cheap per edge, a symmetric choice.

### RDF stores colours as 3 triples per colouring, read by NO SPARQL query (export_rdf.py iter_colour_triples)
- `iter_colour_triples`: per `colors` row, `<unitig> :colour _:colour_n_c`, `_:colour_n_c :colour <colour_c>`,
  `_:colour_n_c :colourAbundance a`. No `.virtuoso.sparql`/`.qlever.sparql` query reads :colour or :colourAbundance
  (grep: no SPARQL file mentions colour; bicoloured_bubbles has no SPARQL implementation). No query in any language reads
  `abundance` (grep -rli abundance queries/ outside _archive: none).
- Every abundance is -1 on covid 256 and covid 2048 (`select abundance,count(*) from colors group by 1`: only -1). To check on barley/wheat/human.
- Consequence: the SPARQL exports of covid 32768 and barley are ~99.96 % / ~90.5 % data no SPARQL query reads; this
  data is what overflows Virtuoso's load (64 GB OOM barley, 2 h TIMEOUT covid 32768) and QLever's index (TIMEOUT covid 32768,
  merge failure barley). rdf .nt is 173 GB (covid 32768) and 935 GB (barley).

## Correctness bug found in the RDF export (colours)
- export_rdf.py iter_colour_triples writes `<unitig> :colour <_:colour_n_c> .` (angle brackets: the IRI `_:colour_n_c`, a
  relative IRI) but `_:colour_n_c :colour <colour_c> .` (no brackets: a blank node). Seen in dbs/covid_000256g_k31_f1.nt:
  `<http://dbgbench/unitig_0000> <http://dbgbench/colour> <_:colour_0_1> .` / `_:colour_0_1 <http://dbgbench/colour> ...`.
  These are different RDF terms, so in both stores no unitig is connected to its colours: a SPARQL colour query would find
  nothing. Harmless today (no SPARQL query reads colours) but it confirms the colour triples are dead weight in the RDF
  exports.
  VERIFIED in both stores on covid 256 (scratch loads only): `?u a :Unitig . ?u :colour ?r . ?r :colour ?c` counts 0 in
  Virtuoso on the .nt as exported, 759,261 (= colourings) on A' (brackets fixed) and on B (IRIs); a scratch qlever-index of the
  same .nt also gives 0, and `<unitig_0000> :colour ?r` returns `<_:colour_0_1>` (an IRI) while the reification subjects are
  `_:bn0`, ... (blank nodes). (The local covid 256 .nt also says `<http://dbgbench/abundance>`, current code writes `colourAbundance`: that file
  predates a rename.)

## Failed ideas / checked and fine
- LadybugDB chunked COPY: ruled out (checkpoint memory grows with the table; crashes). Pool size: known, decided.
- Virtuoso buffer share: known, decided; and not the lever (blank-node map is outside buffers).
- QLever STXXL for barley: known, decided (half the memory since 11-13).
- DuckDB barley: known, decided (keyless, no staging), verified on oar 7044375.
- Peak RSS of a TIMEOUT step under-reports (QLever covid 32768: 56 MB): utils/peak_rss.py records wait4's ru_maxrss, which
  covers only the child and the descendants it reaped; on a timeout the killed grandchildren (qlever-index under qlever-control's
  shell) are not reaped by the wrapper's child. Minor measurement gap; export.csv's "peak rss" of TIMEOUT rows is not reliable.
- Virtuoso near the cap on other graphs: wheat chr3B load 5,526 s (92 min of 120), covid 8192 2,645 s; QLever wheat chr3B
  2,885 s. The levers of findings 1-3 also widen these margins.

## Ranked findings

### 1. RDF colours: dead weight that makes both SPARQL exports fail (up to 4 export cells: Virtuoso + QLever on covid 32768 and barley)
Evidence: 99.96 % (covid 32768) / 90.5 % (barley) of the triples are colour reification (3 per colouring), read by no SPARQL
query (no SPARQL bicoloured_bubbles; no query in any language reads abundance; abundance is -1 on every row checked).
The link unitig -> reification node is even broken (`<_:colour_n_c>` IRI vs `_:colour_n_c` blank node, export_rdf.py
iter_colour_triples), so a SPARQL colour query would find nothing today. The broken link is verified in both
Virtuoso and QLever (scratch loads of covid 256: join count 0; 759,261 once fixed). Measured (Virtuoso 7.2.17, laptop, 1.4 MB of
buffers): blank nodes cost ~110 B each in loader memory outside the buffers (28.4 M triples, 9.39 M blank nodes: 1,975 MB with
consistent blank nodes vs 950 MB with IRIs); a two-point extrapolation (ESTIMATE) gives ~70-90 GB for covid 32768 and
~320-410 GB for barley, consistent with the 52 GB peak at covid 32768's timeout and barley's 64 GB kill. One triple per
colouring loads 4.5x faster on covid 256. Disk: barley's .nt is 935 GB, more than grvingt's local HDD (808 GB free of
851.6 GB, environment.log of oar7015187): on the default cluster barley's RDF cannot even be written today.
Proposals, least invasive first:
 (a) write the reification nodes as IRIs (e.g. `<http://dbgbench/colouring_n_c>`) on both sides -- fixes the broken link and
     removes Virtuoso's blank-node map; no schema change in meaning; pure export.
 (b) model colours as one triple per colouring, `<unitig> :colour <colour_c>`, abundance omitted while it is constant
     : 3x fewer colour triples, same information as today's data. Abundance is -1 on every row of covid 256/2048
     (checked); not checked on wheat/human/barley, and the build-side grep (build_graphs/, shard_color.py) found no abundance
     input, which suggests but does not prove -1 everywhere. Keeping a non-constant abundance would need reification (as IRIs,
     see (a)) for those rows only. Schema change in docs/engines.md (RDF section) => user decision.
 (c) (lossy, not recommended unless the user wants it) leave colours out of the RDF until a SPARQL bicoloured query exists.
Expressible: yes, plain N-Triples written by export_rdf.py. Semantics: no query output changes (no SPARQL query reads colours);
(a) also makes the colour data correct. Confidence: high that this dominates both failures; medium that (a)+(b) alone make
barley fit (4.9 G triples remain; see 2 and 3).

### 2. Virtuoso export: .nt written inside its cap, one loader for one huge file (covid 32768 TIMEOUT; barley; wheat chr3B at 92/120 min)
Evidence: export_virtuoso.py runs process_db (the .nt writer) inside the stage, which took 59 min on grvingt's HDD for
covid 32768 (the rdf stage's time), leaving ~61 min to load 2.46 G triples; then `ld_dir` of one file + one `rdf_loader_run()`.
Proposals: write the .nt once (rdf stage before virtuoso, both read it, or Virtuoso loads the rdf stage's file), split it into
N files (or gzip chunks: ld_dir reads .gz) and run several `rdf_loader_run()` in parallel (OpenLink: ~cores/2.5 loaders),
then one checkpoint. Not a buffer change (decided knob untouched). Disk constraint: full mode deletes the rdf stage's .nt
after the qlever block to save local disk; keeping one .nt across both stages next to the Virtuoso database needs room
(covid 32768: 173 GB + DB on an 808 GB HDD is fine; barley's 935 GB does not fit on grvingt at all) -- compression (ld_dir and
QLever both read gzip) or finding 1(b) are what make it fit. Expressible: yes (Virtuoso's documented bulk loader, run several
times in parallel). Semantics: none. Confidence: medium-high for covid 32768 when combined with 1; unverified at scale.

### 3. QLever covid 32768 TIMEOUT is disk-bound and >= 6-10 min short; the 56 MB peak is a measurement gap
Evidence: log shows normal progress, killed at 06:49:31 (04:49:31 + 7,200 s) inside the last permutation pair (PSO/POS started
06:46:04; the earlier full-size pairs took ~8.7 and ~9.2 min, so it would have ended ~06:55, then finalisation, `qlever start`,
the materialized view and stop: >= 6-10 min short; a cap raise needs ~20 min of headroom), parse at
~51 MB/s = HDD (grvingt-17, `media rotational`); barley on granite parsed 7x faster per triple. Proposals: (i) finding 1
shrinks the .nt ~3x; (ii) feed a compressed .nt (`CAT_INPUT_FILES = zcat ...` / pigz; written compressed by the rdf
stage) to cut HDD bytes ~5-10x; (iii) or a longer export cap for the SPARQL stages (config; user decision; >= 20 min more).
Expressible: yes (Qleverfile's CAT_INPUT_FILES is meant for this). Semantics: none. Confidence: high that any of these flips covid 32768 QLever (it was within minutes). Barley QLever: decided STXXL fix pending a
re-run; finding 1 cuts its 12.4 G triples to ~4.9 G.

### 4. LadybugDB covid 32768: only modelling levers remain; barley is out of reach
Evidence (laptop experiments): rel COPY needs ~50-70 B of pool per HasColour row and does not spill; chunked COPY ruled out;
RSS exceeds the pool by ~1 GB (outside-pool memory). Extrapolation: covid 32768 HasColour needs ~40-57 GB of pool (>32 GiB
export pool, matching the MEMLIMIT); barley's States+To alone ~16-33 GB, HasColour ~190-260 GB.
Proposals for covid 32768 (ESTIMATES, unverified at scale): (i) colours as `Unitigs.colours INT32[]` (pool need ~3x lower:
384-512 MB vs 1,024-1,536 MB for 21.5 M rows; file 34 vs 213 MB) -- needs bicoloured_bubbles.lbug.cypher rewritten with
list_contains (same results expected; query text change, user decision); (ii) `WITH (storage_direction='fwd')` on HasColour
(a real 0.22 option; -26 % peak RSS, -54 % file) + drop the constant, unread `abundance` (-10 % more): borderline; plan risk:
check EXPLAIN/PROFILE of bicoloured_bubbles.lbug.cypher in case the planner starts from Colours {name}; do not apply to Of /
HasAnnotation (reachability starts from Annotations {fullname} and walks them backwards). Expressible: yes, LadybugDB DDL
(list column; `WITH (storage_direction='fwd')`). Semantics: same outputs expected; (i) rewrites a query. Confidence: low-medium.

### 5. Fairness: stored lengths/weights for some engines only (no failure flips measured here)
LadybugDB/Neo4j (To.weight), DuckPGQ (length, weight) and SQLite (nodes_length covering index) never read sequences for
lengths; DuckDB, Virtuoso and QLever compute LENGTH/STRLEN on sequences at query time (QLever over every successor edge, from
the on-disk vocabulary). Direction: against DuckDB and the SPARQL engines. Proposal: a stored length for them (DuckDB column;
RDF `:length` triple per unitig); query text change, schema change: user decision. Expressible: yes in every engine's own
language (a column; a triple; then `?u :length ?l` instead of STRLEN). Semantics: same outputs. Confidence that it matters: medium for
QLever reachability on large graphs, low-medium for DuckDB.

### 6. Fairness: QLever's `directannot` materialized view has no Virtuoso counterpart
Precomputed annotation-fullname -> port join for reachability, QLever only. Direction: favours QLever over Virtuoso (SQL has
the equivalent natively). Proposal: either state it in docs/engines.md as part of QLever's physical design, or give Virtuoso
a comparable shortcut (e.g. a direct `<port> :annotationFullname "..."` or `<port> :annotation <a>` triple, which would also
be the RDF analogue of SQL's (node, annotationid)); query text change: user decision. Expressible: yes (plain triples).
Semantics: same outputs. Confidence: high that it is an
asymmetry, unknown how much it matters.

### 7. Minor
- peak_rss.py under-reports TIMEOUT rows (killed grandchildren not reaped): export.csv peak of QLever covid 32768 = 56 MB.
- DuckDB tables not sorted at insertion (no zone-map pruning guarantee) -- low.
- LadybugDB looks up Annotations by fullname / Colours by name without an index (only PK on id) -- negligible at these sizes.
