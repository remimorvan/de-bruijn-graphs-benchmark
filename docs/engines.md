# Engines and schemas

A graph is built once with vizitig, then exported by
`export_dbs/export_all.sh` into each representation below.

## Engines

| engine | runs | on |
|---|---|---|
| `sqlite3` | `.sql` queries | `dbs/<graph>.sqlite`, read-only (16 KiB pages, compacted) |
| `duckdb` | `.sql` queries | `dbs/<graph>.duckdb`, read-only |
| `kuzu` | `.cypher` queries | `dbs/<graph>.kuzu`, read-only |
| `lbug` (LadybugDB) | `.cypher` queries | `dbs/<graph>.lbug`, read-only |
| `neo4j` | `.cypher` queries, through a server started for each query class (untimed) | `dbs/<graph>.neo4j/`, read-only |
| `networkdisk_signed` | `.py` queries (networkx algorithms), through networkdisk | `dbs/<graph>_signed_data.graphdb` |
| `networkdisk_signed_ram` | the same `.py` queries | the same graph, first copied into memory by networkdisk |
| `nx_sqlite_signed` ("networkx on SQLite") | the same `.py` queries, through a plain sqlite3 reader (`utils/vzgraph.py`) | the same graph |
| `nx_sqlite_signed_ram` | the same `.py` queries | the same graph, first copied into memory by that reader, without the data the query does not read |

The export also writes CSV (`dbs/<graph>_csv/`) and Parquet
(`dbs/<graph>_parquet/`) files, which no engine queries.
RDF (SPARQL) is not run by the benchmark; its export
`export_dbs/export_rdf.py` is out of date.

## Relational schema

Shared by SQLite and DuckDB:

| table | columns | key |
|---|---|---|
| `nodes` | `node` | `node` |
| `edges` | `source`, `target`, `leftsign`, `rightsign` | `(source, target)` |
| `sequences` | `node`, `sequence` | `node` |
| `annotation_names` | `id` (from 1, in `fullname` order), `type`, `name`, `fullname` (`type(name)`, e.g. `Exon(exon-X-3)`; unique) | `id` |
| `annotations` | `node`, `annotation` (an `annotation_names.id`) | `(node, annotation)` |
| `color_names` | `idx` (from 1), `name` | `idx` |
| `colors` | `node`, `colors_array` | `node` |
| `colors_by_line` | `node`, `colorid`, `abundance` | `(node, colorid)` |
| `graph_info` | `name`, `k` (one row) | `name` |
| `degrees_total` (view) | `node`, `total` (out-degree) | |
| `degrees_color` (view) | `node`, `colorid`, `degree` | |

- Signs are `1` for `+` and `-1` for `-`; the pair is the edge's strand
  orientation.
- `colors_array[idx]` is colour `idx`'s abundance, 0 if absent: a JSON array
  in SQLite (0-based, `colors_array ->> '$[idx-1]'`), an `INTEGER[]` in
  DuckDB. `colors_by_line` holds the same data, nonzero abundances only,
  and reads the same in both engines.
- An abundance of `-1` means the colour is present without an abundance.
- No column is `NULL`.

## Property-graph schema

Shared by Kùzu, LadybugDB and Neo4j:

| table | kind | properties | key |
|---|---|---|---|
| `Unitigs` | node | `node`, `sequence` | `node` |
| `To` | `Unitigs` → `Unitigs` | `leftsign`, `rightsign` | |
| `Annotations` | node | `id`, `type`, `name`, `fullname` | `id` |
| `HasAnnotation` | `Unitigs` → `Annotations` | | |
| `Colours` | node | `id` (from 1), `name` | `id` |
| `HasColour` | `Unitigs` → `Colours` | `abundance` | |
| `GraphInfo` | node | `name`, `k` (one row) | `name` |

`Annotations` holds the rows of `annotation_names`, and `To`,
`HasAnnotation` and `HasColour` the rows of `edges`, `annotations` and
`colors_by_line`, with the same values. There is no
counterpart of `colors_array` or of the degree views.

## Signed graph

The `.py` queries read `dbs/<graph>_signed_data.graphdb`, whose nodes carry
the graph's node data. Each node `u` becomes two nodes `(u,+)` and `(u,-)`, and
each edge `u → v` with signs `(l, r)` becomes `(u,l) → (v,r)`. The bidirected
paths from `u` are then the ordinary paths from `(u,+)` and `(u,-)`.
