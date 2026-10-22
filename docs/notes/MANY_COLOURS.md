# Colouring many samples with vizitig: limits, a workaround, and how others do it

## Summary

A de Bruijn graph of a few thousand SARS-CoV-2 genomes is tiny — 5,000 genomes
give 29,940 unitigs and 90,901 edges, built by `ggcat` in 4 seconds — but
colouring it with one colour per genome took **1 h 51 min** and produced a
**5.5 GB** database, 73 M colour rows. Colouring, not construction, is the
expensive part, and it grows with the number of colours. The reason is the
storage model: vizitig stores colours in its generic `node_data1` table, one row
per (unitig, colour) pair, with two B-tree indexes over it — a dense matrix in a
row store, growing as (unitigs) × (colours per unitig) whatever the redundancy
between samples.

The workflow adds two avoidable costs. `vizitig create` on a folder-per-sample
layout runs `ggcat` once per sample (~50 min for 5,000) before colouring;
putting every sample in `co_assemble/` builds the same graph in one run. And
each colour is a separate pass — index, join, insert, commit, reload the graph —
each slower than the last as the table grows. The routes also differ in what
they store: colouring
from each sample's own `ggcat` output keeps real abundances (almost always `1`),
whereas `vizitig color --folder` on raw genomes records bare presence (`-1`),
because `-abundances` only reads abundances from BCALM/ggcat headers.

Our workaround, [`utils/shard_color.py`](../../utils/shard_color.py), colours *s*
copies of the uncoloured graph in parallel and merges them by renumbering colour
keys and bulk-copying rows. It produces exactly the same graph (verified) and
cut the 5,000-genome colouring from 111 min to **42 min (s = 4)** and
**22 min (s = 8)**, in a smaller database (3.9 GB). It helps up to roughly 10k
colours on one machine; beyond that the single-threaded merge and the sheer size
of the colour table dominate, and the real fix is to stop storing one row per
(unitig, colour) pair. That is what the specialised colored-dBG indexes do —
Fulgor, Themisto, MetaGraph, GGCAT/Bifrost all deduplicate *colour sets* — and
they index 150,000 bacterial genomes in ~70 GB.

---

## 1. Setting

Measurements below were taken on a MacBook (Apple silicon, 4 performance +
4 efficiency cores, 16 GB RAM, SSD), macOS, with vizitig at commit `fca3951`,
`k = 31`, `-f 1`, `--edge-annotation`.

Data: complete SARS-CoV-2 genomes (~29.9 kb each) from NCBI Virus
(taxon 2697049). Three samples were used:

| Sample | Genomes | Unitigs | Edges | Colour rows | vizitig DB |
|---|---|---|---|---|---|
| 2k | 2,000 | 17,987 | 51,635 | 19.0 M | 1.4 GB |
| 5k | 5,000 | 29,940 | 90,901 | 73.2 M | 5.5 GB |
| 10k | 10,000 | 38,684 | 121,493 | (not completed) | – |

The graph grows sublinearly with the number of genomes, but the colour data
does not: each genome touches ~9,500 unitigs in the 2k graph and ~14,700 in the
5k graph, i.e. roughly half of all unitigs, and each (unitig, colour) pair is
one row.

## 2. Three ways to build the same coloured graph

- **Route A — one folder per sample**, `vizitig create <dir>`: builds one
  `ggcat` subgraph per sample, merges them into the global graph, then colours
  the graph from each subgraph (`color_with_abundance`).
- **Route B — one `co_assemble/` folder**, `vizitig create <dir>` followed by
  `vizitig color <graph> --folder <samples>`: one `ggcat` run over all samples,
  then one colouring pass per sample (`color_graph`).
- **Route C — route B's graph, coloured by [`utils/shard_color.py`](../../utils/shard_color.py)**
  with *s* shards in parallel, then merged.

Cumulative wall-clock minutes on the 5k sample:

| Genomes coloured | A | B | C (s = 4) | C (s = 8) |
|---|---|---|---|---|
| 1,000 | 27 | 29 | 2.1 | 1.3 |
| 2,000 | 65 | 49 | 5.9 | 3.5 |
| 3,000 | 104 | 69 | 11.0 | 6.8 |
| 4,000 | 145 | 87 | 24.1 | 11.1 |
| 5,000 | 188 | 111 | 36.5 | 16.9 |
| + merge | – | – | 5.4 | 5.2 |
| **total** | **188** | **111** | **42** | **22** |

Notes:

- Route A's column includes its per-sample `ggcat` builds (0.6 s per sample,
  49.5 min for 5,000), which happen before any colouring. Building the global
  graph itself takes seconds: 4 s for 5k, 15 s for 10k.
- Route B's first thousand colours were slower than its later thousands
  (29 min, then ~20 min per thousand). Route A's colouring gets steadily slower
  (18 → 32 min per thousand). We did not isolate the cause of that difference
  between the two colouring entry points.
- Routes A and B were measured in one session, route C in another (both on
  mains power, no machine sleep; sleep episodes in an earlier run were
  identified from log gaps and excluded). Treat cross-route comparisons as
  indicative at the ±20% level, not as controlled benchmarks.

### Route B's two caveats

`vizitig color --folder` names each colour after the file name **truncated at
the first dot** (`MW803482.1.fasta` → `MW803482`). Use `--csv` if full names
matter.

It also stores **presence (`-1`)** rather than an abundance. The `-abundances`
flag parses `km:f:<value>` fields from BCALM/ggcat headers, which raw genome
FASTA files do not have; on such input it warns `Missing km:f:value fields` and
colours nothing. Route A gets real abundances because it colours from each
sample's own `ggcat` output — but on a 40-genome control sample 99.98% of those
values were `1` (28,459 of 28,466 rows), so little is lost. (Consequence for the benchmark exports:
`colors_by_line.abundance` is `CHECK (abundance <> 0)`, and queries that test
`abundance >= 1` find nothing on a presence-coloured graph.)

## 3. Where the colouring time goes

Per colour, measured on the 2k graph early in a run (~0.34 s per colour):

| Step | Share |
|---|---|
| Inserting that sample's ~10 k rows into `node_data1` | ~62% |
| Building a temporary k-mer index for the sample and joining it with the graph's index | ~22% |
| Committing graph metadata and reloading the graph | ~15% |

By the end of the same run a colour took ~1.2 s. Three effects compound:

1. **Per-pass fixed cost.** Each colour is a separate `color_graph` call:
   temporary index build, join, insert, `commit_to_graph`, `reload_graph`.
2. **Growing B-trees.** `node_data1` carries a `UNIQUE (name, key)` autoindex
   and an `index_node_data1_key_value`. Inserts are ordered by colour, not by
   node, so each pass scatters ~15 k random insertions across an index that
   ends up larger than RAM (5.5 GB database at 5k, 16 GB RAM here).
3. **Quadratic metadata.** `GraphMetadata.add_iterative_metadatas` reads *all*
   existing metadata nodes on every call, so registering *c* colours one at a
   time is O(c²) in metadata reads. Negligible at 5k, not at 100k.

## 4. What a colour costs on disk

vizitig stores every (unitig, colour) pair as a row
`node_data1(name, key, value)` where `key = -(offset + 10)` identifies the
colour and `value` is **text**. With both indexes, a row costs ~75 bytes.

The text encoding is visible in the route A/B size difference on the same
sample: route A stores `1` (1 byte), route B stores `-1` (2 bytes), and the
resulting databases are 5.2 GB and 5.5 GB. The 262 MB difference is exactly one
extra byte per row, in the table and in the `(key, value)` index, amplified by
57–63% page fill.

Extrapolating the 2k/5k measurements (rows per genome 9.5 k → 14.7 k, assumed
17–20 k beyond 10k):

| Colours | Colour rows | DB size | Route B | Route A |
|---|---|---|---|---|
| 10k | ~170 M | ~13 GB | ~4–6 h | ~7–9 h |
| 50k | ~1 B | ~75 GB | ~1–2 days | ~1.5–3 days |
| 100k | ~2 B | ~150 GB | ~2–5 days | ~3–6 days |

These are extrapolations, not measurements: the 10k run was started and
cancelled after its first 1,000 colours (31.5 min, consistent with the table).
Independent of time, 50k and 100k exceed both the RAM (indexes no longer cache)
and the free disk of the machine used here.

## 5. The workaround: sharded colouring

[`utils/shard_color.py`](../../utils/shard_color.py) produces the graph that
`vizitig color GRAPH --folder FOLDER` would produce:

```
python -m utils.shard_color GRAPH FOLDER --shards s --workdir DIR \
    [--vizitig-dir SRC] [--out NAME]
```

1. **Prepare** — copy the uncoloured graph (DB + k-mer index) into *s* separate
   `VIZITIG_DIR`s; deal the sample files round-robin into *s* folders of symlinks.
2. **Colour** — run *s* `vizitig color --folder` processes in parallel, one per
   shard, each writing to its own copy.
3. **Register** — start the merged graph from shard 0's result, and add the
   other shards' colours through vizitig's metadata API
   (`add_iterative_metadatas`), in a subprocess (vizitig binds `VIZITIG_DIR` at
   import time).
4. **Copy rows** — for each remaining shard, `ATTACH` it and run one
   `INSERT … SELECT … ORDER BY name, key` through a `keymap` temp table.
   The renumbering is required: colour keys are `-(offset + 10)` with offsets
   assigned in insertion order, so every shard numbers its colours from 0 and
   the keys collide. The merged copy is a throwaway, so this runs without
   journal or fsync and with a page cache of half the RAM, and `node_data1`'s
   `(key, value)` index is dropped first and rebuilt after (8 sort threads).
5. **Finalize** — `vizitig rename` and copy the graph into the target dir. The
   source graph is never modified.

Phase timings are written to `DIR/timings.json`.

**Results (5k sample).** Colouring 36.6 min (s = 4) / 16.9 min (s = 8) plus a
~5.2 min merge, against 111 min sequentially: **2.6× and 5.0×**. (Laptop
figures, with the merge as it was before the pragmas and deferred index.)

**On Grid'5000** (grappe: 2 × 20-core Xeon Gold 5218R, 80 threads, 92 GB RAM,
local disk; 8,192 genomes, 152 M colour rows; minutes; 2026-10-19/20).
Shard count, with the merge as it was then:

| Shards | Colouring | Row copy | Total |
|---|---|---|---|
| 8 | 64.7 | 13.6 | 78.6 |
| 16 | 51.7 | 15.1 | 67.0 |
| 32 | 32.0 | 17.3 | 49.7 |
| 48 | 22.0 | 18.9 | 41.4 |
| 64 | 16.9 | 20.1 | 37.6 |
| 80 | 13.8 | 21.6 | 36.1 |

One shard per thread is fastest. Colouring scales sublinearly (3.8 s per
colour per shard at s = 8, 8.1 s at s = 80); the row copy gets slower with more
shards although it copies about as many rows, one sorted pass per shard.

The merge, on the same 80 kept shards, identical `node_data1` content
(SHA-256), `integrity_check` ok:

| Merge | Row copy | Index rebuild | Total | µs/row |
|---|---|---|---|---|
| as before | 21.4 | – | 21.4 | 8.5 |
| + no journal, no fsync, large cache | 12.0 | – | 12.0 | 4.8 |
| + `(key, value)` index rebuilt after | 9.1 | 1.2 | 10.4 | 4.1 |

The last row is what `shard_color.py` does now: about 25 min in all for this
graph, colouring being the larger part again.

**Why the merged database is smaller** (3.9 GB versus 5.5 GB, same rows, same
content). Sequential colouring inserts one colour at a time: each pass sends
~15 k rows whose `name` values are scattered over the whole node range into the
`UNIQUE (name, key)` autoindex, so B-tree pages split repeatedly and end up
partly empty — `dbstat` measures 55–63% fill on the sequentially built
databases. The merge instead replays each shard's rows with
`ORDER BY name, key`, which appends to the index in key order and fills pages
close to full. Only shard 0's share arrives colour by colour (it is the base of
the merge), so with s = 8 seven eighths of the rows take the sorted path, which
matches the observed ratio (3.9/5.5 ≈ 0.71). We measured the fill factor on the
sequential databases but not on a merged one, so treat the mechanism as the
best-supported explanation rather than a verified fact. The same effect is why
`export_sqlite.py` sorts before filling `colors_by_line` (see the export
performance gotchas in `.agents/export.md`).

**Correctness.** On a 1,000-colour run, the graphs produced with s = 2, 4 and 8
are byte-identical in content to the sequential one: same colours, same
per-colour (node, value) sets (SHA-256 per colour over 6.94 M rows), same
sequence/occurrence rows, same edges. On the 5k sample, route C's graph and
route B's `covid5k_k31_f1` were built by independent `ggcat` runs, so unitig ids
differ; compared by canonical sequence they agree exactly — same unitig set,
same edges, 4,998/4,998 non-empty colours identical, 73,232,634 rows each.
(Two of the 5,000 registered colours have no rows in either graph; that is a
property of those two genomes, not of sharding.)

**Limits.**

- The merge is a single writer into one SQLite file: 5.2 min for 73 M rows at
  5k on the laptop (~4 µs/row), 4.1 µs/row on g5k now (8.5 before), so about
  1 h for the 819 M rows of the 32k graph. Merging shards pairwise does not
  shorten it: the last merge alone still writes half the rows.
- Speed-up flattens beyond the core count (8 here, 4 of them efficiency cores).
- Transient disk use is ~3× the final graph (shard copies + merged copy + final
  copy): ~15 GB for the 5k graph.
- It depends on vizitig internals — the `-(offset + 10)` key formula and the
  `node_data1` schema — and will need revisiting if those change.
- No resume on failure; colours are presence-only, as in route B.

## 6. What would actually fix it inside vizitig

In rough order of benefit per unit of work:

1. **One pass for many colours.** `bulk_annotate_graph` already chunks and
   bulk-inserts; the loop over files in `color_graph`/`--folder` is what forces
   one index build, one commit and one graph reload per sample. A single pass
   that streams (sample, k-mer) pairs, joins once, and inserts rows sorted by
   `(name, key)` would remove both the per-pass fixed cost and most of the
   random B-tree insertion. The sharded merge is empirical evidence: the same
   73 M rows, inserted in key order in bulk, take ~5 min and 1.6 GB less space.
2. **Register all colours at once**, avoiding the O(c²) metadata re-reads.
3. **Store colour values as integers, not text** — and consider not storing a
   value at all for presence-only colours.
4. **Deduplicate colour sets.** The structural fix: unitigs of a colored
   compacted dBG are monochromatic, and the *distinct* colour sets are far
   fewer than the (unitig, colour) pairs — that is the premise every
   specialised index below is built on. In vizitig's relational setting this
   would mean a `colour_set(id, …)` table plus one `unitig → colour_set_id`
   column, instead of a row per pair. It is a schema change, not a tuning knob,
   and it would also change what the benchmark's `colors_by_line` /
   `colors_array` exports look like.

## 7. How specialised tools handle this

vizitig is a *mutable, queryable* graph database: colours are one kind of
metadata among others (annotations, sequences), added incrementally, and the
graph is meant to be walked and queried, not only searched for k-mers. The
tools below solve a narrower problem — *given a k-mer or a read, which samples
contain it* — and buy their scale from data structures specialised to that
question. The comparison is therefore about the colour representation, not
about whether vizitig should be replaced.

| Tool | Colour representation | Reported scale |
|---|---|---|
| **[Fulgor](https://github.com/jermp/fulgor)** | SSHash dictionary of unitigs kept in colour order; map from unitig to colour set in 1+o(1) bits per unitig; colour sets stored once | 150,000 *Salmonella* genomes in ~70.7 GB; 30,691 bacterial genomes in 3.8× less space than Themisto |
| **Themisto** | BWT/BOSS-style index plus colour sets | 179,000 *Salmonella* genomes in 9 h, 142 GB (where MetaGraph and Bifrost indexed ~11,000 in the same time); 150,000 genomes in 133.6 GB |
| **MetaGraph** | BOSS graph + annotation matrix compressed with (relaxed row-diff) Multi-BRWT | petabase-scale archives; Multi-BRWT reported up to 68% better than prior label compression |
| **GGCAT / Bifrost** | Colour-set index per k-mer, delta + run-length encoded, run-length encoded along unitigs | GGCAT reports 5–39× faster colored construction than Bifrost |
| **vizitig (today)** | One SQLite row per (unitig, colour), text value, two B-tree indexes | 5,000 genomes → 73 M rows, 5.5 GB, ~2 h (this document) |

Two observations relevant to us:

- The gap is structural, not constant-factor. Fulgor and MetaGraph spend
  *sublinear* space per (unitig, colour) pair because colour sets repeat across
  unitigs; vizitig spends ~75 bytes per pair. On the 5k SARS-CoV-2 sample —
  highly redundant genomes, so colour sets repeat heavily — that is the
  difference between a few hundred MB and 5.5 GB.
- We already depend on `ggcat`, which can build colored graphs natively
  (`--colors`, colour names from file names or a TSV). vizitig does not read
  that output; ingesting it would replace the per-sample colouring passes
  entirely. That is the largest single change available, and the most invasive.

## 8. Reproducing

```bash
# one folder per genome (route A)
vizitig create <dir-of-folders> -k 31 -f 1 -n <graph> --edge-annotation

# single build + colouring (route B)
mkdir run && ln -s <dir-of-genomes> run/co_assemble
vizitig create run -k 31 -f 1 -n <graph> --edge-annotation
vizitig color <graph> --folder <dir-of-genomes>

# sharded colouring (route C), from code/, vizitig venv active
python -m utils.shard_color <graph> <dir-of-genomes> --shards 8 \
    --workdir /tmp/shardwork --out <graph>_coloured
```

`VIZITIG_DIR` can point anywhere, so experiments need not touch `~/.vizitig`.
Long runs on a laptop should be wrapped in `caffeinate -i -s`: an earlier
measurement lost 18 minutes to system sleep, visible as a gap in the vizitig log
timestamps.

## 9. Caveats

- Single machine, single data type (SARS-CoV-2 genomes, which are unusually
  redundant and short). Bacterial or human data will have different unitig
  counts and different colours-per-unitig ratios.
- Routes A/B and route C were measured in different sessions; one route A/B
  session also had background load from user applications at times.
- The 10k and beyond figures in §4 are extrapolations.
- Third-party numbers in §7 are as reported by the cited papers/repositories on
  their own hardware and datasets, not measured here.

## Sources

- [Fulgor: a fast and compact k-mer index for large-scale matching and color queries](https://link.springer.com/article/10.1186/s13015-024-00251-9) ([repository](https://github.com/jermp/fulgor))
- [Themisto: a scalable colored k-mer index for sensitive pseudoalignment against hundreds of thousands of bacterial genomes](https://academic.oup.com/bioinformatics/article/39/Supplement_1/i260/7210444)
- [MetaGraph: scalable annotated de Bruijn graphs](https://github.com/ratschlab/metagraph), [Topology-based sparsification of graph annotations](https://academic.oup.com/bioinformatics/article/37/Supplement_1/i169/6319677)
- [Extremely fast construction and querying of compacted and colored de Bruijn graphs with GGCAT](https://genome.cshlp.org/content/33/7/1198) ([repository](https://github.com/algbio/ggcat))
- [Where the Patterns Are: Repetition-Aware Compression for Colored de Bruijn Graphs](https://pmc.ncbi.nlm.nih.gov/articles/PMC11631793/)
