# Export pipeline

Read before changing anything under `build_graphs/` or `export_dbs/`. The
schema every export implements is in `docs/engines.md`.

## `export_all.sh <graph>`

Stages run in order, each consuming the previous one's output:

1. **`export_sqlite.py`**: reads the vizitig graph (`vizitig.info.get_graph`)
   and builds a fresh `<graph>.sqlite`, leaving the vizitig `.db` untouched.
   - `edges.leftsign`/`rightsign` come from a LEFT JOIN on vizitig's
     `edge_data1`, which JSON-encodes key and value (`"sign"`, `"++"`), hence
     `TRIM(value, '"')`. A graph built without
     `vizitig create --edge-annotation` gets NULL signs and fails the
     `NOT NULL` constraint. Such graphs are not supported.
   - `color_names.idx` numbers colours from 1 in vizitig's metadata order.
   - `colors_by_line` and `colors` come from `node_data` (text `value`, hence
     the `CAST`); `sequences` from `node_data` rows with `key = -1`.
   - `annotations`: one `"Type(id)"` row per non-`Color` metadata of a node,
     joining `node_data` against a key→label table from
     `graph.metadata.get_all_by_type(...)`. Empty without `vizitig annotate`.
   - `graph_info` from `graph.metadata.name`/`.k`. vizitig does not record
     the `-f` filter.
   - `degrees_total`/`degrees_color` are views, defined once in
     `templates/degrees_views.sql` and shared with DuckDB.
2. **`export_signed_graph.py`**: builds `<graph>_signed.graphdb` (see
   `utils/signed_graph.py`). It stays in `~/.vizitig/data`, not `dbs/`: `.py`
   queries read it in place. Its extension is not `.db` because
   `vizitig.info.graphs_list()` globs `*.db` there and would list it as a
   graph (`signed_graph.SIGNED_GRAPH_SUFFIX`).
3. **`export_csv.sh`, `export_parquet.sh`**: DuckDB reads the SQLite file.
   `sqlite_to_parquet.sql` creates typed tables with keys, converts
   `colors_array` from JSON to `INTEGER[]`, recreates the views (`:VIEWS`,
   run with `.read`), and `EXPORT DATABASE` writes Parquet plus
   `schema.sql`. CSV has tables only.
4. *(disabled)* **`export_pg.sh`**: `lbug` builds the `.lbug` property graph,
   splicing in colour columns from a `mktemp` path that `export_all.sh`
   passes to both `export_sqlite.py` and `export_pg.sh`. The `pg_*` temporary
   tables in `export_sqlite.py` and the stage in `export_all.sh` /
   `sqlite_to_csv.sql` are commented out until it is ported to the current
   schema.
5. Cleanup moves the exports into `dbs/`. The vizitig `.db` never leaves
   `~/.vizitig/data`.

Constraints are identical in SQLite and DuckDB: all columns `NOT NULL`; FKs
to `nodes(node)` and `color_names(idx)` (declared in SQLite but not enforced,
`PRAGMA foreign_keys` being off); `color_names.name` `UNIQUE`; `CHECK`s on
signs `IN (-1, 1)` and `abundance <> 0`. SQLite's composite-key tables are
`WITHOUT ROWID`. `(source, target)` is a key because vizitig's `edges1` is
`UNIQUE (source, target)`.

## Templates

`.sql`/`.cypher` files under `export_dbs/templates/` and
`build_graphs/templates/` are filled with `sed` into a temp file. Keep their
placeholders: `:NAME` in SQL (`:DBNAME`, `:VIEWS`, `:SOURCE`, `:MAXDIST`,
`:OUTNAME`), `<NAME>` in Cypher, where `:` is the label sigil. `<...>` in a
script's usage line is a CLI metavariable, not a placeholder.

## RDF (`export_rdf.py`, not in `export_all.sh`)

Out of date: it and the `.sparql`/`.cypher` queries still read the former
schema (`edges.id`, `name` columns, one column per colour, a `degrees`
table). Writes `<graph>_{1,2,3}.nt` in the cwd, base IRI
`http://example.org/`; format k is a subgraph of format k+1:

1. unitigs, `ex:sequence`, `ex:successor`; reified `ex:colour`/`ex:abundance`
   and `ex:leftsign`/`ex:rightsign` (`xsd:byte`, `ex:edgeSource`/
   `ex:edgeTarget` on the blank node).
2. adds `ex:total_degree` and per-colour `ex:degree`.
3. adds, per colour, edges between successors that both have it (for
   coloured reachability).

A `.sparql` file's `_N` suffix is the minimum format it needs. Details:
`howto/ExportRdfEtRequetes.md`; serving with Qlever: `howto/Qlever.md`.

## Other scripts

- `build_graphs/restrict_reachability.sh <graph> <SOURCE> <MAXDIST>` builds
  the subgraph within `MAXDIST` of `SOURCE`, named
  `<graph>_reach<SOURCE>d<MAXDIST>`.
- `utils/shard_color.py` (`python -m utils.shard_color GRAPH FOLDER --shards
  s --workdir DIR`) colours s copies in parallel and merges them. It relies
  on a colour's `node_data1` key being `-(offset + 10)`, offset its insertion
  index in the metadata graph, so shard keys collide and are remapped.
- `export_dbs/sqlite_export.sh` dumps SQLite tables to CSV, with a hardcoded
  Linux `SQLITEHOME`; not part of the pipeline.

## Performance gotchas

Measured on `covid2k_k31_f1` (19 M `colors_by_line` rows):

- networkdisk's `add_nodes_from` falls back to one `SELECT` + `INSERT` per
  node when given an iterator and the schema cascades deletes, as the signed
  graph's does. Pass a list (27 s → 0.1 s for 36 k nodes).
- vizitig's `node_data1` is ordered by colour, so inserting into a
  `WITHOUT ROWID` table keyed on `node` needs an `ORDER BY` on that key
  (`colors_by_line`: 45 s → 11 s). Reading it in node order through its
  `(name, key)` index is slower still: `value` is not in the index.
- DuckDB: inserting into a table with FKs straight from the SQLite scanner is
  ~3× slower than staging in a temp table first. A larger SQLite
  `cache_size` or `journal_mode = OFF` gained nothing.
