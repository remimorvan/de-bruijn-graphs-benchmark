# Engines and schemas

A graph is built once with vizitig, then exported by
`export_dbs/export_all.sh` into each representation below.

## Engines

| engine | runs | on |
|---|---|---|
| `sqlite3` | `.sql` queries | `dbs/<graph>.sqlite`, read-only (16 KiB pages, compacted) |
| `duckdb15` | `.sql` queries, on DuckDB 1.5.5 | `dbs/<graph>.duckdb`, read-only (written by DuckDB 1.5.5, which cannot read 2.0's files) |
| `duckdb20` | `.sql` queries, on DuckDB 2.0.0 | the same file |
| `duckpgq` | `.duckpgq.sql` queries only, on DuckDB 2.0.0 with the DuckPGQ extension (SQL/PGQ) | `dbs/<graph>.duckpgq`, read-only |
| `lbug` (LadybugDB) | `.cypher` queries | `dbs/<graph>.lbug`, read-only |
| `neo4j` | `.cypher` queries, through a server started for each query (untimed), with the GDS plugin | `dbs/<graph>.neo4j/`, read-only |
| `tigergraph` | installed/compiled `.gsql` queries over HTTP | `dbs/<graph>.tigergraph/` |
| `tigergraph_interpreted` | the same `.gsql` source, interpreted per HTTP request | the same TigerGraph export |
| `nx_sqlite_signed` ("networkx on SQLite") | `.py` queries (networkx algorithms), through a plain sqlite3 reader (`utils/vzgraph.py`) | `dbs/<graph>_signed.sqlite`, read-only (16 KiB pages, compacted) |
| `nx_sqlite_signed_ram` | the same `.py` queries | the same graph, first copied into memory by that reader, without the data the query does not read |
| `virtuoso` | `.virtuoso.sparql` queries, with `isql`, through a server started for each query (untimed) | `dbs/<graph>.virtuoso/`, the graph's RDF export (`export_dbs/export_rdf.py`) loaded into Virtuoso |
| `qlever` | `.qlever.sparql` queries, with `curl`, through a server started for each query (untimed) | `dbs/<graph>.qlever/`, an index of the same RDF export built by `export_dbs/export_qlever.sh`, read-only |

The NetworkDisk engines (`networkdisk_signed`, `networkdisk_signed_ram`) and
their export, `dbs/<graph>_signed_data.graphdb`, are disabled.

The export also writes CSV (`dbs/<graph>_csv/`) and Parquet
(`dbs/<graph>_parquet/`) files, which no engine queries.
The other `.sparql` files of `queries/` are not run.
`benchmark_test.py --docker` runs `virtuoso` in Docker instead, on
`dbs/virtuoso_dbs/<graph>/` (`export_dbs/create_virtuoso_containers.py`).

## Relational schema

Shared by SQLite and DuckDB:

| table | columns | key |
|---|---|---|
| `nodes` | `node`, `sequence` | `node` |
| `edges` | `source`, `target`, `leftsign`, `rightsign` | `(source, target)` |
| `annotation_names` | `id` (from 1, in `fullname` order), `type`, `name`, `fullname` (`type(name)`, e.g. `Exon(exon-X-3)`; unique) | `id` |
| `annotations` | `node`, `annotation` (an `annotation_names.id`) | `(node, annotation)` |
| `color_names` | `id` (from 1), `name` | `id` |
| `colors` | `node`, `colorid`, `abundance` (nonzero) | `(node, colorid)` |
| `graph_info` | `name`, `k` (one row) | `name` |

- Signs are `1` for `+` and `-1` for `-`; the pair is the edge's strand
  orientation.
- An abundance of `-1` means the colour is present without an abundance.
- No column is `NULL`.
- SQLite only: the index `nodes_length` on `(node, length(sequence))` covers
  the reads of node ids and sequence lengths, and the index `edges_target` on
  `target` finds a node's predecessors. DuckDB has neither.

DuckPGQ's file (`export_dbs/export_duckpgq.sh`, from the `.duckdb`) holds
`graph_info`, `annotation_names` and `annotations` as above, and the signed
graph (below) as the property graph `dbg`: `pgq_vertices(id, node, sign,
length)`, labelled `State`, and `pgq_edges(source, target, weight)`, labelled
`Step`, with the ids and weights of `States` and `To`. Its time includes
loading the extension. The memory its graph functions allocate is outside
DuckDB's `memory_limit`.

Kùzu is disabled: its node filter on recursive patterns is ignored under
`SHORTEST`/`WSHORTEST` (LadybugDB issue #680), which
`reachability_between_annotations` relies on.

## Property-graph schema

Shared by LadybugDB and Neo4j, on the signed graph (below):

| table | kind | properties | key |
|---|---|---|---|
| `Unitigs` | node | `node`, `sequence` | `node` |
| `States` | node | `id` (2 × `node` + 1 if `sign` is `-1`), `node`, `sign` | `id` |
| `Of` | `States` → `Unitigs` | | |
| `To` | `States` → `States` | `weight` (target's sequence length − (k − 1)) | |
| `Annotations` | node | `id`, `type`, `name`, `fullname` | `id` |
| `HasAnnotation` | `Unitigs` → `Annotations` | | |
| `Colours` | node | `id` (from 1), `name` | `id` |
| `HasColour` | `Unitigs` → `Colours` | `abundance` | |
| `GraphInfo` | node | `name`, `k` (one row) | `name` |

`Annotations` holds the rows of `annotation_names`, and `HasAnnotation` and
`HasColour` the rows of `annotations` and `colors`, with the same values.
`States` and `To` are the signed graph's nodes and edges, with the `.py`
queries' state ids.

## Signed graph

TigerGraph Community 4.2.4 uses the property-graph schema above, with `To`
renamed `Transition` (a GSQL keyword restriction) and annotation `type`
renamed `kind`. Explicit reverse edges index traversal in the other
direction. Both modes support tips, simple bubbles and reachability.
Only read queries are submitted; TigerGraph's internal store remains
writable for service operation. Startup may populate internal graph memory;
OS eviction does not clear it, and graph residency is not measured. This
is not a guaranteed cold-data comparison with disk-backed engines.
Details: [TigerGraph notes](notes/tigergraph-integration.md).

The `.py` queries read `dbs/<graph>_signed.sqlite`, and the property graphs
store it as `States`/`To`. Each node `u` becomes two nodes `(u,+)` and `(u,-)`, and
each edge `u → v` with signs `(l, r)` becomes `(u,l) → (v,r)`. The bidirected
paths from `u` are then the ordinary paths from `(u,+)` and `(u,-)`.

`<graph>_signed.sqlite` holds `signed_edges(source, target)` between states,
`2u` for `(u,+)` and `2u+1` for `(u,-)`, and the `.sqlite`'s `nodes`,
`colors`, `color_names`, `annotations`, `annotation_names` and `graph_info`.
