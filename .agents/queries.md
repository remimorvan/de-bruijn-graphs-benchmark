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
- Under `GRAPH_BACKEND=ram`, `get_graph()`'s `copy_to_networkx()` carries
  every node's data (colours, annotations, `sequence`, `occurence`) and
  dominates any query using it: on `chr21_k31_f1`, 474 s for 605 k nodes,
  against 33 s for the signed graph and ~2 s for the rest of
  `simple_bubbles.py`.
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
  ~80% of exons. The `.py` has no early exit, so any pair in it explores the
  whole component (`nx_sqlite_signed`: ~55 s on chr21, 165–210 s on chr08).
  Exons of different genes are often linked through it by 1.5–9 kb paths.
  Consecutive exons often share a unitig (a trivial path): the params avoid
  such pairs.
