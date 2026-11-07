# Queries of the benchmark

## Name and semantics

Italics denote parameters of the query.\
Whenever we use the terms "path", "reachable", etc.
we implicitly use the bidirected path semantics.

- **Tips:**
	All nodes (unitigs) with a unique neighbour.
- **Simple bubbles:**
	Simple bubbles correspond to a single-base mutation
	i.e. there are paths
	```
	    y
	  ↗   ↘
	x       z
	  ↘   ↗
	    y'
	```
	where $y < y'$ (as nodes) both have size $(2k-1)$, both paths leave $x$ with the same sign and enter $z$ with the same sign, and the signed nodes $x$, $y$, $y'$, $z$ are pairwise distinct.\
	Returns all quadruplets $(x, z, y, y')$ of nodes, signs dropped, with $x \leq z$.
- **Reachability between annotations:**
	Identify if there is a bidirected path starting from a unitig tagged with _:LEFT_, ending at a unitig tagged with _:RIGHT_, and such that no intermediate node in the path has an annotation whose type is _:BLOCK_ (`Exon` on the human graphs, `Gene` on the covid ones).\
	Returns the total number of nucleobases in the shortest path if a path exists ; returns no row otherwise.
- **Bicoloured bubbles:**
	Identify if there exist two nodes _s_ and _t_ such that there are two internally node-disjoint bidirected paths from _s_ to _t_, such that:
	- both _s_ and _t_ have both the colours _:COLORTOP_ and _:COLORDOWN_;
	- both _s_ and _t_ are tagged with _:REGION_;
	- every internal node of the first path from _s_ to _t_ has colour _:COLORTOP_ but not _:COLORDOWN_;
	- every internal node of the second path from _s_ to _t_ has colour _:COLORDOWN_ but not _:COLORTOP_;
	- at least one of these two paths is not just an edge from _s_ to _t_.

	Returns four columns: _s_, _t_, a colour among _:COLORTOP_ and _:COLORDOWN_, and the list of nodes of the path 
	from _s_ to _t_ having this colour.
	Only returns rows with _s_ < _t_.
	A path does not go twice through a node in the same orientation; its list of nodes has a node twice if the path crosses it in both orientations.

## Query files and engines

A query class is a directory `queries/<class>/`. Every file in it answers
the same query, and the benchmark checks that they agree.

| file | runs on |
|---|---|
| `<q>.sql` | `sqlite3`, `duckdb15` and `duckdb20`, except an engine with its own file below |
| `<q>.sqlite.sql` | `sqlite3`, instead of `<q>.sql` |
| `<q>.duckdb.sql` | `duckdb15` and `duckdb20`, instead of `<q>.sql` |
| `<q>_15.duckdb.sql`, `<q>_20.duckdb.sql` | `duckdb15` (DuckDB 1.5.5), resp. `duckdb20` (2.0.0), instead of `<q>.sql`, as query `<q>`; not beside `<q>.duckdb.sql` |
| `<q>.duckpgq.sql` | `duckpgq`, which runs no other file |
| `<q>.cypher` | `lbug` and `neo4j`, except an engine with its own file below |
| `<q>.lbug.cypher`, `<q>.neo4j.cypher` | that engine, instead of `<q>.cypher` |
| `<q>.py` | `nx_sqlite_signed` and `nx_sqlite_signed_ram` |
| `<q>.gsql` | `tigergraph` (installed/compiled) and `tigergraph_interpreted` |

TigerGraph compiles GSQL during export. Interpreted requests submit the
same source to its interpreter. Parameters are passed as HTTP values,
without textual interpolation into GSQL. Both modes preserve duplicate
rows for comparison with the other engines.

Files with different names `<q>` all run, each as its own query: Neo4j runs
`reachability_between_annotations` twice, with GDS's Dijkstra
(`…_gds.neo4j.cypher`) and by listing every path (`…_all.neo4j.cypher`), and
`bicoloured_bubbles` twice, with GDS's Yen's k-shortest paths (`…_gds`, which
fails with `/ by zero` if a colour has 10⁷ paths, its limit) and in Cypher
(`…_all`). SQLite and both DuckDBs also run
`reachability_between_annotations` twice. The `_dijkstra` files run DuckDB
as Dijkstra (`…_dijkstra_15.duckdb.sql`, `…_dijkstra_20.duckdb.sql`), and
SQLite through walks in order of length, stopping at the first that reaches
`:RIGHT` (`…_dijkstra.sqlite.sql`); the plain queries enumerate walks in
SQLite and run Bellman–Ford in DuckDB. All four `.duckdb.sql` queries drop
the paths no shorter than the shortest path found so far.

Each class has one `<class>.params` file declaring the output columns and,
if the class takes parameters, one row per graph and parameter instance:

```
# <output>      node:int        dist:int
# <dbname>      :SOURCE         :MAXDIST
cic_k31_f1      0               1:10:1
```

`.sql` and `.cypher` files use `:SOURCE`, `:MAXDIST`, … as placeholders. A `.py` file
gets the graph name followed by the values. A value `start:stop:step`
stands for every integer from `start` to `stop`, both inclusive, by increments
of `step`.
A line `# <group> NAME` puts the rows below it, up to the next such line,
in group `NAME`: a group can have its own timeout, and has its own plot.
A line `# <not_expressible> ENGINE ...` names the engines whose query
language cannot express the class (DuckPGQ for bicoloured bubbles: its path
patterns only find shortest paths). A selected engine with no file for a
class is recorded as `NOT_EXPRESSIBLE` if named there, else as
`NOT_IMPLEMENTED`, and plotted in a band of its own.

`:MAXDEPTH` bounds the number of steps of a recursion: it must be twice the
number of nodes of the graph. The benchmark warns about any other value, and
sets LadybugDB's maximum recursion depth to it.

Queries need no `ORDER BY`: outputs are sorted before being compared.
To archive a class, move it to `queries/_archive/`.
