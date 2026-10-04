# Writing queries

Read before adding or changing anything under `queries/`. The basics and the
semantics of each class are in `docs/queries.md`.

## `.params` syntax

- `# <output>  name:int  name:str …`: one token per output column, mandatory
  in every class (even `tips/`); checked before anything runs.
- `# <faster-monotonic>` (optional): opts into `--faster` (see
  `.agents/benchmark.md`).
- `# <dbname>  :A  :B …` then one row per (graph, parameter instance).
  A numeric value may be a union of ranges and values, `start:stop:step`
  with step defaulting to 1 and both ends inclusive, e.g. `1:20:1,20:30:2`.
  Text in single quotes is a literal: `:` and `,` inside it are not
  delimiters.
- Substitution into `.sql` is plain text (`sql.replace`); the `:NAME` sigil
  only keeps SQL formatters from mangling placeholders. Values never reach an
  engine as bound parameters.

## Query files

- `.py` queries load their graph through `utils/graph_backend.py`:
  `get_signed_graph()` for bidirected-path semantics, `get_graph()` for the
  plain DBG. Results over the signed graph are collapsed back to node ids
  with `utils/signed_graph.py`'s `collapse_*`.
- `get_graph()` returns `(G, info)`, `info` a `GraphInfo` (`k`, metadata
  names and types, `tagged()`), read with plain `sqlite3` rather than
  `vizitig.info.get_graph`. Node data keys are `"sequence"`, `"occurence"`
  and, for a metadata, its int id (vizitig's offset), named by
  `info.metadata_names`. `drop=` (kinds in `DATA_KINDS`) leaves data out of
  the `ram` copy and changes nothing on disk. `get_signed_data_graph()` is the signed graph whose states carry
  their node's data, built by `export_dbs/export_signed_data_graph.py` (not
  part of `export_all.sh`).
- SQL mirrors the signed graph by seeding recursion with both
  `(:SOURCE, 1)` and `(:SOURCE, -1)`.
- `colors_array` differs between SQLite (JSON) and DuckDB (`INTEGER[]`), so
  a query on it needs `<q>.sqlite.sql` and `<q>.duckdb.sql`.
- A file naming its engine (`<q>.sqlite.sql`, `<q>.kuzu.cypher`, …) takes
  that engine away from `<q>.sql` / `<q>.cypher`, which keeps the others
  (`discover_queries`); a generic file left with no engine is not run, and
  a warning names it when the run starts.
- `<q>.kuzu.cypher` is both `kuzu`'s and `lbug`'s file (`QUERY_SUFFIX`);
  a `<q>.lbug.cypher` is not run, with a warning.
- `.sparql` files are not run by the benchmark.
- `.cypher` query files take `:NAME` placeholders like `.sql`. A label or
  relationship type starting
  with a placeholder's name is substituted too (`:S` mangles `:Sequence`);
  the match is case-sensitive. One statement per file (see
  `.agents/benchmark.md`).

## Gotchas

- Kùzu/LadybugDB: an unbound `$param` raises nothing, and a `WHERE` on it
  matched every row (0.11.3). A recursive pattern with no upper bound
  (`-[:E*]->`, also under `SHORTEST`) silently stops at
  `var_length_extend_max_depth`, 30 by default.
- Recursive CTEs carrying a distance never reach a fixpoint under `UNION` on
  a cyclic region: each lap yields a new row. DuckDB's `USING KEY` fixes this
  only if the recursive step emits a key's row solely when it strictly
  improves on `recurring.<cte>`; DuckDB 1.5 deprecates plain `UNION` there in
  favour of `UNION ALL`. SQLite has neither, so its queries bound an
  iteration counter (see `reachability_between_annotations`).
- vizitig's own decoding of node data keys runs one SQL query per distinct
  metadata (~5 ms each, ~105 s for `chr21_k31_f1`'s 21,012), so
  `copy_to_networkx()` on a vizitig graph took 474 s on `chr21_k31_f1`.
  `get_graph()` reads `node_data1` with plain `sqlite3` and maps raw keys by
  arithmetic instead (`decode_key`), and registers that mapping as the
  networkdisk decoder of vizitig's key type on disk.
- networkdisk builds its SQL in Python on every per-node call: on
  `chr21_k31_f1`, `dict(G.nodes[n])` takes 13.6 ms (one query per key) and
  `H.successors(x)` 2.8 ms, against 0.016 ms and 0.0065 ms for one plain
  `sqlite3` query. Bulk calls (`G.degree()`, `G.nodes(data=…)`, iterating
  edges) are one query each.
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
