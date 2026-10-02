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
	where $y < y'$ both have size $(2k-1)$.\
	Returns all quadruplets $(x, z, y, y')$.
- **Reachability between exons:**
	Identify if there is a bidirected path starting from a unitig tagged with _:EXONLEFT_, ending at a unitig tagged with _:EXONRIGHT_, and such that no intermediate node in the path has an exon annotation.\
	Returns the total number of nucleobases in the shortest path if a path exists ; returns no row otherwise.

## Query files and engines

A query class is a directory `queries/<class>/`. Every file in it answers
the same query, and the benchmark checks that they agree.

| file | runs on |
|---|---|
| `<q>.sql` | `sqlite3` and `duckdb`, except an engine with its own file below |
| `<q>.sqlite.sql`, `<q>.duckdb.sql` | that engine, instead of `<q>.sql` |
| `<q>.cypher` | `kuzu`, `lbug` and `neo4j`, except an engine with its own file below |
| `<q>.kuzu.cypher`, `<q>.lbug.cypher`, `<q>.neo4j.cypher` | that engine, instead of `<q>.cypher` |
| `<q>.py` | `networkdisk_signed` and `networkdisk_signed_ram` |

Each class has one `<class>.params` file declaring the output columns and,
if the class takes parameters, one row per graph and parameter instance:

```
# <output>      node:int        dist:int
# <dbname>      :SOURCE         :MAXDIST
cic_k31_f1      0               1:10:1
```

`.sql` and `.cypher` files use `:SOURCE`, `:MAXDIST`, … as placeholders. A `.py` file
gets the graph name followed by the values. A value `start:stop:step`
stands for every value from `start` to `stop`, both inclusive, by increments
of `step`.

Queries need no `ORDER BY`: outputs are sorted before being compared.
To archive a class, move it to `queries/_archive/`.
