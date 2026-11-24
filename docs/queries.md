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
| `<q>.dl` | `souffle` and `souffle_interpreted` |

TigerGraph's `<q>.gsql` files, for its removed engines, are in
`queries/_archive/<class>/`.

Files with different names `<q>` all run, each as its own query: Neo4j runs
`reachability_between_annotations` twice, with GDS's Dijkstra
(`…_gds.neo4j.cypher`) and by listing every path (`…_all.neo4j.cypher`), and
`bicoloured_bubbles` twice, with GDS's Yen's k-shortest paths (`…_gds`, which
fails with `/ by zero` if a colour has 10⁷ paths, its limit) and in Cypher
(`…_all`). `reachability_between_annotations` enumerates walks in SQLite
and runs Bellman–Ford in DuckDB, from `:LEFT` and from `:RIGHT` at once,
each side stopping at half the shortest length found where they meet
(DuckDB 2.0 finds where they meet by looking the new rows up in the other
side's; 1.5, which cannot, joins whole sides). The `.py` runs a
copy of networkx's bidirectional Dijkstra that keeps no paths, alternating
its two directions. Dijkstra variants for SQLite and DuckDB, never faster,
a `.py` expanding at each step the side with fewer reached, unsettled
signed nodes, no faster, DuckDB queries searching from `:LEFT` only
(`…_onesided_15`/`_20`), much slower when no path exists, and two earlier two-sided
queries for DuckDB 2.0, which hashed a whole side in every iteration, are in
`queries/_archive/reachability_between_annotations/`. SQLite and DuckDB
search `bicoloured_bubbles` from each endpoint alone, like the `.py`; a
variant searching from both ends of each pair of endpoints at once, never
faster, is in `queries/_archive/bicoloured_bubbles/`.

Each class has one `<class>.params` file declaring the output columns and,
if the class takes parameters, one row per graph and parameter instance:

```
# <output>      node:int        dist:int
# <dbname>      :SOURCE         :MAXDIST
cic_k31_f1      0               1:10:1
```

`.sql`, `.cypher` and `.dl` files use `:SOURCE`, `:MAXDIST`, … as placeholders. A `.py` file
gets the graph name followed by the values. In a `.dl` file, a quoted value
(`'Exon'`) becomes a Datalog string (`"Exon"`). A value `start:stop:step`
stands for every integer from `start` to `stop`, both inclusive, by increments
of `step`.
A line `# <group> NAME` puts the rows below it, up to the next such line,
in group `NAME`: a group can have its own timeout, and has its own plot.
A line `# <not_expressible> ENGINE ...` names the engines whose query
language cannot express the class (DuckPGQ for bicoloured bubbles: its path
patterns only find shortest paths). A selected engine with no file for a
class is recorded as `NOT_EXPRESSIBLE` if named there, else as
`NOT_IMPLEMENTED`, and plotted in a band of its own.
A line `# <symmetric> :A :B` (two of the class's placeholders) runs each
instance a second time with the values of `:A` and `:B` swapped, in the same
group (`reachability_between_annotations`: `:LEFT :RIGHT`;
`bicoloured_bubbles`: `:COLORTOP :COLORDOWN`). The two orientations must
give each engine the same number of rows; their outputs are not compared.

`:MAXDEPTH` bounds the number of steps of a recursion: it must be twice the
number of nodes of the graph. The benchmark warns about any other value, and
sets LadybugDB's maximum recursion depth to it.

Queries need no `ORDER BY`: outputs are sorted before being compared.
A `.dl` query starts with `#include "schema.dl"` and has exactly one `.output`,
its answer; as a relation, it holds no duplicate rows.
To archive a class, move it to `queries/_archive/`.
