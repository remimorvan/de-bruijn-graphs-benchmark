# Export pipeline

Read before changing anything under `build_graphs/` or `export_dbs/`. The
schema every export implements is in `docs/engines.md`.

## `export_all.sh <graph>`

Every script reads the vizitig graphs from `$VIZITIG_DIR/data` (default
`~/.vizitig/data`) and writes the exports into `$DBG_DBS_DIR` (default
`dbs/`); the full benchmark points both at a node's local disk, and runs
the stages itself (`utils/full_pipeline.py`'s `STAGES`, same order).

Stages run in order, each consuming the previous one's output:

1. **`export_sqlite.py`**: reads the vizitig graph (`vizitig.info.get_graph`)
   and builds a fresh `<graph>.sqlite`, leaving the vizitig `.db` untouched.
   - The `.db` is attached read-only (`vz`); `ANALYZE` runs without it, since
     a bare `ANALYZE` also writes statistics into every attached database.
     Each step's time goes to the export log. Ruled out (2026-11-11, laptop,
     warm): 16 KiB pages from creation, no sync, a 2 GiB cache, mmap on `vz`
     (capped at 1–2 GiB by SQLite builds) and `edges` sorted before insertion
     gave no gain on chr08 (31–34 s either way); `journal_mode = OFF` is
     ignored by the Mac's defensive SQLite. Untested on a `.db` larger than
     RAM (barley: 255 GB). Barley's export does not finish on grvingt, whose
     only local disk is a 1 TB SATA HDD: it timed out at 120 min, and at
     240 min on 2026-11-20 (oar 7062497/7062498, compact still running),
     against 55 min on granite's NVMe SSD (oar 7015937, 7067156). Per step,
     granite → grvingt: nodes 79 → 2,100–2,240 s, edges 217 → 540–550 s,
     colors 2,362 → 5,340–5,700 s, annotations 115 → 570–950 s, analyze
     131 → 836 s, compact 245 s → over 70 min; the graph's copy 9 → 33 min.
   - `edges.leftsign`/`rightsign` come from a LEFT JOIN on vizitig's
     `edge_data1`, which JSON-encodes key and value (`"sign"`, `"++"`), hence
     `TRIM(value, '"')`. A graph built without
     `vizitig create --edge-annotation` gets NULL signs and fails the
     `NOT NULL` constraint. Such graphs are not supported.
   - `color_names.id` numbers colours from 1 in vizitig's metadata order.
   - `colors` comes from `node_data1`, read through the attached `.db` (text
     `value`, hence the `CAST`);
     `nodes.sequence` from `node_data1` rows with `key = -1`, through a LEFT
     JOIN, so a node without a sequence fails `NOT NULL`. The index
     `nodes_length` on `(node, length(sequence))` keeps the reads of node ids
     and of sequence lengths off the sequences' pages (SQLite only).
   - `edges_target` on `edges (target)` (SQLite only): the key finds edges by
     `source` only, so a join on `target` (`bicoloured_bubbles`' right
     extension) made SQLite build an automatic index over every node of a
     colour at each recursion step. On human chr21 (2026-10-25), with
     `:REGION` = `Gene(gene-LOC124905002)` (1,002 endpoints): over 300 s
     (timeout) without it, 30 s with it; `(target, rightsign, leftsign)`,
     covering the signs, 29 s. The other classes keep their output and times
     there (tips 0.3 → 0.4 s, simple_bubbles 1.2 → 0.7 s, reachability's
     adjacent exons 0.0 → 0.1 s, its distinct genes over 300 s both ways).
   - `annotation_names`: one row per non-`Color` metadata, from
     `graph.metadata.get_all_by_type(...)`: `type` and `name` are its
     `type` and `id`, `fullname` is `"Type(id)"`, and ids number them from 1
     in `fullname` order. `annotations`: one (node, id) row per such metadata
     of a node, joining `node_data1` against a key→id table. Both empty without
     `vizitig annotate`.
   - `graph_info` from `graph.metadata.name`/`.k`. vizitig does not record
     the `-f` filter.
   - It ends with `ANALYZE`: without statistics, the planner looks nodes up
     through the table, not `nodes_length` (on chr21, `simple_bubbles`
     3.8 s → 2.9 s with them; `reachability_between_annotations` keeps the
     table, and forcing the index there gains nothing, 2026-10-12). They
     apply to every SQLite query's plan.
2. **`export_signed_sqlite.py`**: builds `<graph>_signed.sqlite` from
   `<graph>.sqlite` (`ATTACH`, read-only), for the `.py` engines: the signed
   graph (see `utils/signed_graph.py`) as `signed_edges(source, target)`
   between states `2·node + {0 '+', 1 '-'}` (as `states.csv`), plus copies of
   `nodes`, `colors`, `color_names`, `annotations`, `annotation_names` and
   `graph_info`; no occurrences. States are not stored: they are each node
   × 2. Indexes, for `utils.vzgraph.SignedSqliteGraph`'s calls:
   - `signed_edges` PK `(source, target)`, `WITHOUT ROWID`: successors,
     out-degrees; index `signed_edges_target (target, source)`:
     predecessors, in-degrees (`tips`, `simple_bubbles`);
   - `annotations` PK `(node, annotationid)`: a node's annotations (Dijkstra);
     index `annotations_annotation (annotationid, node)`: `tagged()`;
   - `colors` PK `(node, colorid)`; `annotation_names.fullname` UNIQUE;
   - `nodes_length (node, length(sequence))`, as in the `.sqlite`: no reader
     call asks SQL for a length (queries take `len()` in Python), so it only
     serves as a narrow covering index for node-id scans.
   Then `ANALYZE` and compaction. The file is moved into `dbs/` with the
   others; `benchmark_test.py` skips `*_signed.sqlite` when it globs graphs.
   The NetworkDisk export it replaces, `export_signed_data_graph.py`
   (`<graph>_signed_data.graphdb`, built from the vizitig `.db` by
   `utils/signed_export.py`), is disabled but kept.
3. **`export_csv.sh`, `export_parquet.sh`**: DuckDB reads the SQLite file.
   `sqlite_to_parquet.sql` runs with `.echo on`, so its log names the
   statement that failed, and `preserve_insertion_order = false` (since
   2026-10-26, after barley's export ran out of memory at 74.3 GiB): DuckDB's
   tables need not keep SQLite's row order, which may shift DuckDB's query
   times against earlier runs.
   Every export that calls DuckDB calls 1.5.5 (`duckdb-1.5`, `export_neo4j.sh` too;
   `export_pg.sh` no longer calls DuckDB):
   1.5.5 cannot open a file written by 2.0 ("version number 999"), whereas
   2.0 reads 1.5.5's, and writing into it keeps its format (2026-10-25).
   On covid 256, 2.0 ran `reachability_between_annotations_20` as fast on
   the 1.5.5 file as on a native 2.0 one (0.250 against 0.248 s).
   `sqlite_to_parquet.sql` creates typed tables without keys, and
   `EXPORT DATABASE` writes Parquet plus `schema.sql`. CSV has tables only,
   plus the signed graph the property graphs are built on, computed by
   `sqlite_to_csv.sql` from `nodes`, `edges` and `graph_info`:
   `states.csv` (`id`, `node`, `sign`; `id` is `encode_state` of
   `utils/signed_graph.py`), `state_unitigs.csv` (`id`, `node`) and
   `signed_edges.csv` (`source`, `target`, `weight`: the edge `u → v` with
   signs `(l, r)` as `(u,l) → (v,r)`, weighted by the length of `v`'s
   sequence minus `k − 1`). They count in `databases.csv`'s CSV size.
4. Cleanup moves the exports into `dbs/`. The vizitig `.db` never leaves
   `~/.vizitig/data`.
5. **`export_pg.sh`**: builds `<graph>.lbug` in `dbs/` from
   `dbs/<graph>_csv/` with `templates/csv_to_pg.cypher` (Kùzu, disabled,
   built `<graph>.kuzu` the same way, its CLI opening only its own files).
   SQLite (`tools/bin/sqlite3`) first writes the unitigs with their colours
   (`templates/sqlite_to_pg_unitigs.sql`, from `dbs/<graph>.sqlite`) into a work directory
   `dbs/.<graph>.lbug.XXXXXX`, removed on exit: `colours` and `abundances`
   are lists sorted by colour id, empty for an uncoloured unitig (see
   [Colour lists](#colour-lists-built-by-sqlite) below). Colours
   were a `HasColour` relationship until the `colour-schema` branch: its
   `COPY` needs ~50–70 B of buffer pool per row and does not spill, so covid
   32768's 818.6 M colourings (~40–57 GB) failed under the export's 32 GiB
   pool; the lists need ~3× less (laptop, covid 2048). The stage's time now
   includes the SQLite step, and its CSV (every colouring as text) sits in
   `dbs/` until the end of the stage. Grvingt, capped (oar 7055709–7055714),
   old → new: covid 8192 LadybugDB 85 → 58 s, peak 18.0 → 13.9 GB, store
   1.49 GB → 273 MB; Neo4j 252 → 66 s, store 11.5 GB → 963 MB, but peak
   5.8 → 18.5 GB (the step that grew is not identified; DuckDB's list
   aggregation is the likely one); covid 2048 and chr21 within ±0.5 GB.
   The CLI exits 0 on a failed statement, so the script fails, and
   deletes the partial database, when its output has an `Error:` line, or
   when the CLI fails, exiting with its status (137 for a SIGKILL, recorded
   `OOM`). The output is printed as it comes (`tee`), so a killed CLI's last
   lines are in the step's log.
6. **`export_neo4j.sh`**: builds the Neo4j data directory `<graph>.neo4j/` in
   `dbs/` from `dbs/<graph>_csv/`, with the tools of `install/neo4j.sh`.
   In a work directory `dbs/.<graph>.neo4j.XXXXXX`
   (removed on exit, failure included; `remove_dbs.sh` removes leftovers):
   - SQLite writes `unitigs.csv` from `dbs/<graph>.sqlite`
     (`templates/sqlite_to_neo4j_unitigs.sql`, see
     [Colour lists](#colour-lists-built-by-sqlite) below), and DuckDB rewrites
     the other CSVs into `neo4j-admin`'s format
     (`templates/csv_to_neo4j.sql`): headers like `node:ID(Unitigs){id-type:long}`
     or `:START_ID(Unitigs)`, one `Annotations`
     node per `annotation_names` row. The CSV dialect is given, not sniffed (a
     sample without quotes would break on a later quoted label). Values are
     read as text (`all_varchar`) and typed by the header, so ids, signs,
     `k`, `weight` and `abundance` are integers, as in LadybugDB. A unitig's
     colours and abundances are `colours:int[]` and `abundances:int[]`,
     `;`-separated (`neo4j-admin`'s default array delimiter), sorted by colour
     id; for an uncoloured unitig the field is empty, which no graph so far
     has had (untested; unquoted since SQLite writes it, where DuckDB wrote
     `""`, so `neo4j-admin` may now leave the property out). The originals keep their header line, which
     `neo4j-admin` would import as data, hence the rewrite rather than
     separate header files.
   - `neo4j-admin database import full` with `--multiline-fields=true` (the
     v1 form: fields may hold newlines in every file; the `\n` in UTR labels
     of some builds, see `.agents/queries.md`, checked on a synthetic graph).
     Not the v2 form listing the two annotation files: on
     `human_chr21_k31_f1` (876 k annotation rows) it spent 14 min on one
     core before the import even started, then failed with only "Error
     importing csv file"; v1 imports it in 16 s (2026-10-03). Its progress
     goes to a log, shown on failure. Off-heap memory: `neo4j-admin`'s
     default, 90 % of the available RAM (`NEO4J_IMPORT_MEMORY` overrides it).
   - A server is started once (`utils/neo4j_server.py`), on a free local
     port, without auth, writable, sized like the benchmark's (`neo4j-admin`'s
     recommendation for the RAM available at that point), to add a
     uniqueness constraint per key of the property-graph schema (`Unitigs.node`,
     `States.id`, `Annotations.id`, `Colours.id`, `GraphInfo.name`), plus one on
     `Annotations.fullname`, as `annotation_names.fullname` is unique, and a
     range index on `Annotations.type`, then
     stopped. `--schema` would do it during the import, but Community's
     record format rejects it ("Record format batch import does not support
     schema changes"). `bin/neo4j` execs a small Java launcher that runs
     the server as a child: killing the launcher stops the server, and the
     launcher exits only once the server has stopped (checked 2026-10-02),
     so the data directory is moved only after a clean shutdown (~10 s).
   - The data directory is moved into `dbs/`. It holds `databases/neo4j`,
     `databases/system` (created by that first start) and their
     `transactions/`; the benchmark's server points
     `server.directories.data` at it.

   `utils/neo4j_shell.sh <graph>` serves an export by hand, through
   `utils/neo4j_server.py`'s command-line form: a read-only server
   (ports 7687 and 7474, so one at a time: it refuses to start if either is
   in use, since its readiness check would otherwise get its answer from the
   other server; heap and page cache sized like the benchmark's) with
   its configuration, logs and run files in `/tmp/neo4j.<graph>.XXXXXX`, then
   `cypher-shell`, then stops the server. The server runs in its own session,
   so a Ctrl-C reaches only `cypher-shell` (which cancels the running query)
   and `neo4j_server.py`, which ignores it while its command runs; the
   server is stopped when the command ends, however it ends.

   On `covid_001000g_k31_f1` (2026-10-02, before the signed graph): 26 s,
   536 MB against 87 MB for Kùzu, mostly relationship records (34 B each,
   7 M relationships) and property records (`abundance` on every
   `HasColour`).

SQLite and DuckDB share `NOT NULL` on every column and the `CHECK`s on signs
`IN (-1, 1)` and `abundance <> 0`. Only SQLite declares keys: the primary
keys of `docs/engines.md`; FKs to `nodes(node)`, `color_names(id)` and
`annotation_names(id)` (declared but not enforced, `PRAGMA foreign_keys`
being off); `color_names.name` and `annotation_names.fullname` `UNIQUE`.
SQLite's composite-key tables are `WITHOUT ROWID`. `(source, target)` is a
key because vizitig's `edges1` is `UNIQUE (source, target)`.

DuckDB (`.duckdb` and `.duckpgq`) declares no `PRIMARY KEY`, `UNIQUE` or
`REFERENCES` (since 2026-11-17): each gets an ART index, which DuckDB 1.5
and 2.0.0 must hold whole in memory while building it and never evict
([indexes](https://duckdb.org/docs/2.0/sql/indexes),
[indexing guide](https://duckdb.org/docs/2.0/guides/performance/indexing);
buffer-managed ART is in progress on DuckDB's `main`, not in 2.0.0). So a
keyed table caps the graph size, whatever the spill space: barley's
3.75 G `colors` rows failed under the 51 GiB `memory_limit` with keys
(`PRIMARY KEY` + FKs, and FKs alone), and passed in 13 s without
(oar 7036339). Without keys, on covid 2048 the `.duckdb` is 48 MB instead
of 763 MB and the `.duckpgq` 1.8 MB instead of 5.0 MB (before its sequences and colours, 2026-11-20), and every DuckDB and
DuckPGQ query file has the same plan in 1.5 and 2.0 (`EXPLAIN`): DuckDB
scanned and hash-joined these tables either way. Runs before 2026-11-17
timed DuckDB on keyed files. Uniqueness is still enforced by SQLite's keys;
nothing checks the FKs any more.

## Templates

`.sql`/`.cypher` files under `export_dbs/templates/` are filled with `sed`
into a temp file. Keep their placeholders: `:NAME` (`:DBNAME`), in
SQL and Cypher alike, as in query files. `<...>` in a
script's usage line is a CLI metavariable, not a placeholder.

### Colour lists built by SQLite

LadybugDB's and Neo4j's `Unitigs` (`colours` and `abundances`, aligned and
sorted by colour id) are written by SQLite from `dbs/<graph>.sqlite`
(`sqlite_to_pg_unitigs.sql`, `sqlite_to_neo4j_unitigs.sql`), so both stages
read the `sqlite` stage too (`utils/full_pipeline.py`). From 2026-11-20 to
2026-11-24, DuckDB built them from `colors.csv` with
`list(… ORDER BY colorid) … GROUP BY node`, which holds every group's list
in memory: on barley chr1H (106 M unitigs, 3.75 G colourings), both exports
stopped at DuckDB's 44.7 GiB limit within 15 s (granite, oar 7071992 and
7071994), where the Neo4j export had taken 24 min before the lists (oar
7015937). SQLite instead scans `nodes` and looks each unitig's colours up
in `colors`' `(node, colorid)` key (`EXPLAIN QUERY PLAN`: no temp B-tree for
the `GROUP BY`, only one per `group_concat(… ORDER BY)`, for one unitig), in
~6 MB whatever the graph. The `ORDER BY` inside `group_concat` (SQLite ≥
3.44, hence `tools/bin/sqlite3`, not macOS's) is the only guarantee of the
order; the key's order gives the same lists ~3× faster (covid 2048: 7.3
against 2.5 s), but SQL does not promise it (user decision: keep it). The
files are those DuckDB wrote, rows and header alike, in node order instead
of DuckDB's arbitrary one (covid 256 and 2048, human chr21); `.mode csv`
ends rows with `\r\n` unless `.separator` says otherwise. Laptop times:
covid 2048 (21.5 M colourings) 7.9 s, chr21 1.7 s.

## RDF and Virtuoso (`export_rdf.py`, `export_virtuoso.py`)

`export_rdf.py --db-path dbs/<graph>.sqlite --nt-output-dir DIR` writes
`DIR/<graph>.nt` from the exported SQLite: the "simple format" of its
docstring, IRIs under `http://dbgbench/` (`utils/rdf_to_from_raw_data.py`).
Its `--vizitig-db-name` looks for `~/.vizitig/data/<graph>.sqlite`, which
exists only during `export_all.sh`.

`export_virtuoso.py <graph>` (the last step of `export_all.sh`, and full
mode's `virtuoso` stage, after `move into dbs`) writes that file into a work
directory `dbs/.<graph>.virtuoso.*`, loads it with a server on a new
database there (`ld_dir` + `rdf_loader_run()` + `checkpoint`, into the graph
`http://dbgbench/graph`; an error in `DB.DBA.LOAD_LIST` fails the export),
deletes the `.nt` and moves the database to `dbs/<graph>.virtuoso/`. That
server's buffers are by 0.4 in OpenLink's formula (about 0.43 of the
available memory), not the queries' 0.66 (`EXPORT_BUFFER_SHARE`; the buffer
count comes from the ini at each start, not from the database). It does not
fit barley under the cap: the cgroup killed the load after 198 min at 64.1 GB
peak RSS (oar 7036339); kept anyway (user decision, 2026-11-17). The database
is `virtuoso.db` and `virtuoso.trx`. On covid 256, 2026-10-23: 2.34 M triples,
92 MB, 49 s. Virtuoso's own graphs (~2,500 triples) sit beside it; queries
without `FROM` read every graph.

Literals go through `literal()`, which escapes `\`, `"`, LF and CR as
N-Triples requires: human labels contain line breaks
(`Type(transcript:X\n)`), which made the file invalid before 2026-10-24.
`GraphInfo`'s name has been a string literal since then too; it was
unquoted, which Virtuoso read as a relative IRI (`#covid_000256g_k31_f1`).

The former formats (`<graph>_{1,2,3}.nt`, base `http://example.org/`,
`howto/ExportRdfEtRequetes.md`) are no longer written; the `.sparql` files
with an `_N` suffix still assume them. Serving with Qlever: `howto/Qlever.md`.

`export_qlever.sh` gives the index build half the available memory
(`available_memory_mb()`, at least qlever-control's default 5 GB) as the
Qleverfile's `STXXL_MEMORY` (user decision, 2026-11-13): with the default,
barley's build (12.4 G triples, 11,304 partial vocabularies) stopped with
`Insufficient memory for merging 796 blocks` at 5.6 GB of RSS (oar7015937).

## Build scripts

Each `build_graphs/build_*.sh` takes at most one argument and, with `--name`
before it, only prints the name of the graph it would build, after the same
checks of the argument. Config files name builds as a script and its
arguments (`utils/config.py`'s `Build`), never by parsing graph names.
Each builds, colours, annotates and compacts in a temporary `VIZITIG_DIR`
and moves the graph into `~/.vizitig` last, so a failed build leaves nothing
there that `export_all.sh` would take as complete.

`build_g5k.py` (launched by `build_g5k.oar`) runs each build with
`VIZITIG_DIR`, `TMPDIR` and `VIZITIG_TMP_DIR` in a local root, as full mode
does, then compresses the `.db` with `pigz` on the local root and copies
the `.db.gz` into `<vizitig_dir>/data` as `<graph>.db.gz.part` and renames
it, so a stopped copy never leaves a `.db.gz` that full mode's
`source = "export"` would take as complete. Graphs are stored compressed
because the 12 `.db` files (134 GB, 2026-10-18) put the Nancy NFS home over
its 97.7 GB quota. The k-mer index is needed only
by the build itself (colouring and `annotate` read it), so it stays behind.
The `.<graph>.log` is copied even when the build fails. After each build,
`build_g5k.py` stops the build's whole process group, so nothing it started
outlives it.

A graph's nodes are the maximal unitigs of the uncoloured union of its
colours' FASTAs, so standalone `ggcat build -k 31 -s 1` on those FASTAs
predicts a graph's node count and sequence length without a vizitig build
(chr21, 2026-10-23: 707,669 unitigs and 60,343,088 bp, exactly as vizitig).
Two builds of a graph are equal only up to each unitig's orientation:
GGCAT may output either strand, so node ids, sequences and edge signs
differ; compare canonical sequences (covid 16, 2026-10-24).
Across the 2026-10-17 runs, `databases.csv`'s CSV size is about 257 B per
node plus 14 B per colouring (fitted on wheat chr3B and covid 32768).

## Input data

`data/human/` is gitignored except `INFO.md`: `build_human_chr.sh` downloads
the files it lacks from NCBI and HPRC (2.5 GB that every clone used to
download through LFS). Both sources publish MD5 only, no SHA-256; the script
checks each file against the MD5 pinned in it and the one published now, and
aborts on a mismatch. The HPRC files sit under `working/`, not a versioned
release. `data/cic/` is tracked as a plain file. The branch no longer uses
LFS, but commits before this change still hold LFS pointers.

`data/covid/` is gitignored except `INFO.md` and `genomes.tsv.gz`, the
ordered list `build_graphs/make_covid_list.py` made once from a metadata
snapshot (criteria and order in `INFO.md`); graph n takes the reference and
the list's first n - 1 genomes, so graphs are nested. The genomes come from
NCBI Datasets (`POST /virus/genome/download`), not E-utilities `efetch`,
which took 8–25 s per 250 genomes on 2026-09-30 and answered 429 to six
parallel requests. Datasets serves only a record's current version, and
answers an archive without `genomic.fna` for an accession replaced since
the snapshot (PQ304899.1, replaced by .2 on 2026-10-07; the only one among
the first 131,071 on 2026-10-23): `fetch_covid_genomes.py` gets the
accessions Datasets omits from `efetch`, at their listed version.
`Fetcher.request` takes such an archive as "no sequences", not as an error,
so a rerun of `make_covid_list.py` would record those accessions as
`missing` in `verdicts.tsv` for good. Their MD5 is pinned in the list only: NCBI's
`sequence_hash` is undocumented, and not a CRC32 of the sequence.
`build_covid_pangenome.sh` builds, colours (`utils/shard_color.py
--manifest`, one shard per core) and annotates in a temporary
`VIZITIG_DIR`, then moves the graph into `~/.vizitig`. Colour names are
accessions, so colour numbers in the exports follow alphabetical order, not
the list's.

`data/wheat/` is gitignored except `INFO.md`. `build_wheat_chr.sh` pins
each assembly's FASTA MD5 in its `ASSEMBLIES` table, and the GFF's MD5 in
`GFF_MD5`; the `assembly_report.txt` files are not pinned: they only map
chromosome names (column 3) to accessions (RefSeq column 7 for `GCF_`,
GenBank column 5 for `GCA_`), since record names differ across assemblies
(`Chr1A`, `chr_1A`, `1A`, …). Extraction stops at the end of the record,
so early chromosomes are read without decompressing the whole file.

`data/barley/` is gitignored except `INFO.md`. `build_barley_chr.sh`
downloads one chromosome per line, not whole genomes (~1.3 GB gzipped
each), into its temporary directory, without a cache: on Grid'5000 that is
the build node's local disk, and the NFS home quota is kept for the graphs
(~13 GB gzipped per build for 76 lines). NCBI
Datasets' per-chromosome download (`?chromosomes=1H`) answers an archive
without any FASTA for the BPGv2 assemblies (it works for Morex V3), so the
script uses E-utilities `efetch` by versioned accession (one sequence each,
~50 s for 520 Mbp, 2026-10-23), which publishes no MD5. `LINES_1H` pins
each chromosome's accession, length and the MD5 of the FASTA `efetch`
returned (2026-10-23 for the first 38 lines, 2026-10-26 for the others);
the script checks all three, so a change in
`efetch`'s formatting (line width, header) shows up as an MD5 mismatch
with the right length. Morex V3's 1H is fetched by its RefSeq accession,
which names it in the GFF: `annotate` looks GFF seqids up among the genome
FASTA's record names. The lines are Morex V3 and all 75 BPGv2 assemblies on
NCBI (BioProjects PRJEB57567: 70, PRJEB58554: 5): the 76 genomes of the
barley pangenome paper (Jayakodi et al. 2024, *Nature* 636), whose third
BioProject, PRJEB40587, holds Morex V3's reads (user decision, 2026-10-26).
Until then the graph held 38 of them, Morex V3 and 37 lines drawn at random
to approach a CSV-size target; that build, below, is the reference for this
one. Colouring is sharded as for covid; each
shard copies the uncoloured graph and its index, so on a small disk
`shard_color.py`'s space check stops the build before colouring, and the
script caps the shards at 19: 4 lines each for 76 (19 to 25 shards give the
same 4), and 19 copies of an estimated 80–100 GB fill about 1.5–1.9 TB of
granite's 3.2 TB. The 76-line graph is built on granite with a 16 h walltime
(user decision, 2026-10-26). Its build (granite-10, job 6989765,
2026-10-27) took 532 min: download 118 min (76 sequential `efetch` calls),
preparation 6 min, `vizitig create` 86 min, colouring 289 min with 19 shards
(colour 165 min, row copy 96 min, index 20 min), annotation 4 min,
compaction 23 min; the `.db.gz` is 75.2 GB.

The 38-line build ran on
granite (3.2 TB local SSD, 377 GB RAM) with `BARLEY_SHARDS=19`, since all
7 gres nodes were held until 26–29 Oct by week-long GPU jobs. One uncoloured
copy (`.db` + index) is ≈ 62 GB (76.6 M nodes, 238.7 M edges). Before
`shard_color.py` capped each shard's memory, 19 shards took ≈ 20 GB of RAM
each (up to ≈ 38 GB), exhausted granite's RAM and one was killed (job
6987540, 2026-10-24); while they ran, the CPU was 93 % idle and a line took
≈ 35 min per shard. `vizitig create` took 61 min on one thread: nodes
18 min, edges 34 min, SQL indexes 5 min, k-mer index 3 min. With the cap
(job 6987824, 2026-10-24), the build took 187 min: preparation 3 min,
`vizitig create` 61 min, colouring 56 min (≈ 28 min per line; < 1 GB of
anonymous memory per shard, 26 GB of RAM used in all, shards at 60–100 %
CPU), merge 48 min (row copy 39 min, index 9 min), annotation 3 min,
compaction 8 min; the `.db.gz` is 34.0 GB. Benchmarked on grappe (user
decisions, 2026-10-23 and 2026-10-24).

## Compaction

Every `build_graphs/` script ends with `compact_graph` (`common.sh`), and
`export_sqlite.py` and `export_signed_sqlite.py` compact their output, all
with `utils/compact.py`: 16 KiB pages and an in-place `VACUUM` (about twice
the file's size in free space while it runs). A failure only warns and keeps
the file uncompacted; the build log marks the step as failed, and
`environment.log` gives each SQLite file's page size and free pages.
Uncompacted, chr21's `.sqlite` is ≈ 45 % waste (125 MiB of
freelist left by dropping `node_data`, a copy of `node_data1` the export no
longer makes, plus 8.5 % free in pages). Its
`.db` is 11.6 % free space and its signed data graph 12.7 %, mostly in
indexes filled row by row (~88 % full pages) and in the half-empty overflow
pages of `index_node_data1_key_value`, whose long values spill out of 4 KiB
pages. Compacted: ~1 % free, 671 → 598 MB and 979 → 864 MB, in seconds; no
measurable change in warm-cache query times (NetworkDisk and networkx on SQLite);
cold-cache times, and the `sqlite3` engine's (4 KiB → 16 KiB `.sqlite`), are
unmeasured: `sqlite3` results from before this change ran on another layout.
A later write (annotate, color) splits pages again. DuckDB's exports are
already packed (1 % free blocks on chr21); Kùzu, LadybugDB and Neo4j have no
measure of free space nor an in-place vacuum.

## Other scripts

- `utils/shard_color.py` (`python -m utils.shard_color GRAPH FOLDER --shards
  s --workdir DIR`) colours s copies in parallel and merges them. It relies
  on a colour's `node_data1` key being `-(offset + 10)`, offset its insertion
  index in the metadata graph, so shard keys collide and are remapped.
  Shard 0's directory becomes the merged graph (a rename), and the result is
  moved, not copied, into the vizitig dir: the workdir needs room for s
  copies, plus the other shards' rows. A colour name given twice is refused
  before colouring, and two colours vizitig names alike after the merge
  (their rows would merge). When one shard fails, the others are stopped.
  Each `vizitig color` runs with `VIZITIG_WORK_MEM` = 2 GiB and
  `VIZITIG_PROC_NUMBER` = CPUs / s, unless the caller sets them: vizitig's
  defaults (60 % of the RAM, 10 processes per temporary k-mer index) size
  every shard for the whole machine. `VIZITIG_WORK_MEM` only splits the
  rows `bulk_annotate_graph` inserts into batches of WORK_MEM / 1036 nodes
  (chr21, 2026-10-24: same rows, same time, peak anonymous memory 2.09 →
  0.80 GB); `VIZITIG_PROC_NUMBER` only limits how many of the temporary
  index's shards are built at once.
  The merge writes the final graph in the workdir, which a merge cut short
  never leaves, so it runs with `journal_mode = OFF`,
  `synchronous = OFF` and a page cache of half the RAM, drops `node_data1`'s
  explicit indexes (`index_node_data1_key_value`) before the row copy and
  recreates them from their `sqlite_master` SQL after, with `PRAGMA threads =
  8`; sort spills go to the workdir (`PRAGMA temp_store_directory`:
  `SQLITE_TMPDIR` is read once, when `sqlite3` is imported). On g5k (8,192 genomes,
  80 shards, 152 M rows) this took the merge from 21.4 to 10.4 min, same
  content; details in `docs/notes/MANY_COLOURS.md` §5.
  `build_covid_pangenome.sh` writes its phase times (`timings.json`) on the
  log's Colouring line.
  With `--manifest` (lines `path<TAB>name`) it colours through
  `vizitig color --csv_file`, which keeps full colour names where
  `--folder` cuts them at the first dot (`MW803482.1` → `MW803482`). vizitig
  splits each manifest line on tabs without stripping the line break, so
  each shard's manifest gets a third, empty description column: otherwise
  the break ends up in the colour name.
  The order of the files does not matter: the export numbers colours in
  `get_all_by_type` order, which is alphabetical by name, and
  `add_iterative_metadatas` sorts by name before assigning offsets.
- `export_dbs/remove_dbs.sh <graph>` removes every export of a graph: its
  databases in `dbs/`, its signed graph from before the signed data graph
  (`~/.vizitig/data/<graph>_signed.graphdb`), and what a failed
  `export_all.sh` left in `~/.vizitig/data`. It keeps the vizitig graph, its index and its
  build log. Names are listed in full, not globbed on `<graph>_*`, so
  `g_old`'s exports survive removing `g`'s; `export_all.sh` clears `dbs/`
  with the same list before moving the new exports in.
- `export_dbs/sqlite_export.sh` dumps SQLite tables to CSV, with a hardcoded
  Linux `SQLITEHOME`; not part of the pipeline.

## Performance gotchas

Measured on `covid2k_k31_f1` (19 M `colors` rows):

- networkdisk's `add_nodes_from` falls back to one `SELECT` + `INSERT` per
  node when given an iterator and the schema cascades deletes, as the signed
  graph's does. Pass a list (27 s → 0.1 s for 36 k nodes).
- vizitig's `node_data1` is ordered by colour, so inserting into a
  `WITHOUT ROWID` table keyed on `node` needs an `ORDER BY` on that key
  (`colors`: 45 s → 11 s). Reading it in node order through its
  `(name, key)` index is slower still: `value` is not in the index.
- DuckDB: inserting into a table with FKs straight from the SQLite scanner was
  ~3× slower than staging in a temp table first, so `colors` and
  `annotations` used to be staged. Without keys, the staging was dropped
  (2026-11-17): on barley (oar 7044375) the export took 7 min 44 s and
  12 GiB peak RSS without it, against 7 min 59 s and 55 GiB with it (the
  staging copy filled the 51 GiB `memory_limit` and spilled 31 GiB); covid
  2048 took 2.6 s without, 2.0–2.2 s with. A larger SQLite `cache_size` or
  `journal_mode = OFF` gained nothing.
- Kùzu/LadybugDB's parallel CSV reader rejects a newline inside a quoted
  field (the `\n` in UTR labels, `.agents/queries.md`), hence
  `parallel = false` when loading `annotation_names.csv`, the only CSV with
  labels (kuzu 0.11.3, lbug 0.21.0).

`build_human_chr.sh 21` on an idle 8-core, 16 GB Mac (2026-09-30): 24 min.
FASTA extraction 6.5 min (the `awk` reads each whole genome; `LC_ALL=C`
gains nothing), GGCAT 35 s, graph and k-mer index 1.5 min, colouring
3.5 min, `annotate` 11.5 min (4 GB peak footprint). In `annotate`, the
GFF's features cover 295 Mbp, 6× the chromosome: 2 min temporary k-mer
index, 4.5 min join, 5 min SQLite inserts (vizitig logs 21.5 M
annotations; 9.3 M rows reach `node_data1`, next to 1.7 M colour rows).
With `--select_only gene --select_only exon` (28 Mbp, 0.9 M rows), a
second run took 9.5 min, `annotate` 2 min, of which 1.5 min is the join;
its `create` took 3 min against 5.5 min above for the same work, so
timings vary about 2× between runs. On chr1, a first `annotate` run needed a 37 GB temporary index in `$TMPDIR`
and ran over 1¾ h before it was stopped, disk-bound in SQLite page reads
and writes. A later run succeeded (`human_chr01_k31_f1`, 4.2 GB); its
timings were not recorded. An interrupted `annotate` leaves its temporary
index in `$TMPDIR`.

## Soufflé export

`export_souffle.sh` writes `dbs/<graph>.souffle/`, one `<relation>.facts`
per relation of `queries/schema.dl`, columns in its order, from
`dbs/<graph>.sqlite` read with `sqlite3 -readonly` in `.mode list` with a tab
separator (unquoted, tab-separated, no header: Soufflé's default input
format, which keeps quotes as part of a symbol). Not `.mode tabs`: the pinned
sqlite3 3.53.4 quotes text values there that hold a space, a non-ASCII
character or nothing, which Apple's 3.51 does not (checked 2026-11-12). In a
`.<graph>.souffle.*` directory of `dbs/` moved into place on success; it
refuses an existing target. It stops if a text of `color_names`,
`annotation_names` or `graph_info` holds a tab, a newline or a carriage
return, which a `.facts` file cannot hold; `nodes.sequence` is not checked
(nucleotides). Covid 256: under a second, 9 MB (`colors` 8.6 MB).
In `export_all.sh` it comes after the `.sqlite` is moved into `dbs/`.

## DuckPGQ export

`export_duckpgq.sh` builds `dbs/<graph>.duckpgq` with `duckdb-2.0` and the
DuckPGQ extension, from `dbs/<graph>.duckdb` attached read-only (so after
`export_all.sh` has moved it into `dbs/`), in a `.<graph>.duckpgq.*`
directory of `dbs/`, moved into place on success; it refuses an existing
target. It copies what the `.duckpgq.sql` queries read, plus the sequences
and colours (below): `graph_info`,
`annotation_names` and `annotations`, without keys like the `.duckdb`, then
`pgq_vertices` and `pgq_edges` and the property graph `dbg` on them, which
DuckPGQ stores in its table `__duckpgq_internal`, so that a read-only
connection can query it; `dbg` needs no key on `pgq_vertices(id)`.
Since 2026-11-20 it also holds the sequences and colours, which no query
reads, so that its size compares with the other databases' (user decision):
`pgq_unitigs` (vertex label `Unitig`; `colours` and `abundances` as
`INTEGER[]` lists sorted by colour id, built by DuckDB from the `.duckdb`
with `list(… ORDER BY colorid) … GROUP BY node`, the aggregation that
LadybugDB's and Neo4j's exports no longer use, see
[Colour lists](#colour-lists-built-by-sqlite)) and `pgq_colours`
(`Colour`), as LadybugDB's and Neo4j's `Unitigs` and `Colours`. Its `Of`
edge table is `pgq_vertices` itself (`pgq_vertices AS pgq_of`, source `id`,
destination `node`), so the state–unitig link is not stored twice; `edges`
is not copied, `pgq_edges` holding the same edges. The query outputs and
times were unchanged on covid 256, covid 2048 and human chr21 (laptop, 78
outputs, one repetition). Sizes, before → after: covid 256 1.8 → 3.4 MB,
covid 2048 1.8 → 32.8 MB, chr21 18.1 → 59.8 MB (`.duckdb`: 2.9, 48.2 and
96.2 MB); export 0.7–1.7 s, peak RSS 1.05 GB on covid 2048. Barley
(3.75 G colourings), granite, capped (oar 7067156): 44.5 s, 7.49 GB
(`.duckdb` 8.4 GB), peak RSS 47.9 GB, DuckDB's whole `memory_limit`
(44.7 GiB), no OOM kill. One list of (colour, abundance) structs in one
ordered aggregate, split with `list_transform` (same tables on covid 2048
and chr21), was no lighter: 49.7 s, peak 48.0 GB (oar 7067157); not kept.
Before that, covid 256: 1.8 MB, against 3.7 MB for the `.duckdb` of the time. It stops unless
`graph_info` has one row with k ≥ 1 and every unitig is at least k long,
which makes every weight positive. `-bail`: the CLI otherwise runs the
statements after a failed one, exiting 1 only at the end.
