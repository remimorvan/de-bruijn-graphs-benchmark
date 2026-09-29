# Engines and schemas

A graph is built once with vizitig, then exported by
`export_dbs/export_all.sh` into each representation below.

## Engines

| engine | runs | on |
|---|---|---|
| `sqlite3` | `.sql` queries | `dbs/<graph>.sqlite`, read-only |
| `duckdb` | `.sql` queries | `dbs/<graph>.duckdb`, read-only |
| `networkdisk_signed` | `.py` queries (networkx algorithms) | the graph on disk, in `~/.vizitig/data` |
| `networkdisk_signed_ram` | the same `.py` queries | the same graph, first copied into memory |

The export also writes CSV (`dbs/<graph>_csv/`) and Parquet
(`dbs/<graph>_parquet/`) files, which no engine queries.
Two more backends are not run by the benchmark: a Kùzu property graph
(Cypher), disabled until ported to the schema below, and RDF (SPARQL),
whose export `export_dbs/export_rdf.py` is out of date.

## Relational schema

Shared by SQLite and DuckDB:

| table | columns | key |
|---|---|---|
| `nodes` | `node` | `node` |
| `edges` | `source`, `target`, `leftsign`, `rightsign` | `(source, target)` |
| `sequences` | `node`, `sequence` | `node` |
| `annotations` | `node`, `annotation` (e.g. `Exon(transcript:X)`) | `(node, annotation)` |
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

## Signed graph

The `.py` queries on bidirected paths read `<graph>_signed.graphdb`, in
`~/.vizitig/data`. Each node `u` becomes two nodes `(u,+)` and `(u,-)`, and
each edge `u → v` with signs `(l, r)` becomes `(u,l) → (v,r)`. The bidirected
paths from `u` are then the ordinary paths from `(u,+)` and `(u,-)`.
