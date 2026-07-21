# Queries of the benchmark (name and semantics)

Italics denote parameters of the query.

- Tips:
  All nodes (unitigs) with a unique neighbours.
- Bicolouration:
  All nodes that have both color _A_ and color _B_
  (meaning that the abundance of _A_ and of _B_ are strictly positive).
- Bounded reachability:
  All nodes that are reachable from the node of id _S_ by a path of size at most _K_.
- Reachability:
  All nodes that are reachable from the node of id _S_ by a path of size at most _K_.
- Coloured reachability:
  All pairs of nodes such that the first one has colour _A_, the second one has colour ,
  and there is a path from the first to the second only visiting nodes that have colour _C_,
  but neither colour _A_ nor _B_.
- Bubbles:
  All pairs of nodes such that there is a pair of edge-disjoint paths going from the first to the second.
- Sequence containment:
  (…)