# Queries of the benchmark (name and semantics)

Italics denote parameters of the query.

- Tips:
  All nodes (unitigs) with a unique neighbours.
- Bicolouration:
  All nodes that have both colour _A_ and colour _B_
  (meaning that the abundance of _A_ and of _B_ are strictly positive).
- Bounded reachability:
  All nodes that are reachable from the node of id _S_ by a path of size at most _K_.
- Reachability (one end):
  All nodes that are reachable from the node of id _S_ by a path of any size. Three variants,
  one per query class: just the nodes (`reachability_oneend_nodes`); each node with its distance
  (in edges) from _S_ (`reachability_oneend_dist`); each node with an actual shortest path from
  _S_ to it (`reachability_oneend_path`).
- Reachability (two ends):
  Whether the node of id _T_ is reachable from the node of id _S_ (`reachability_twoends`).
- Coloured reachability (not yet implemented):
  All pairs of nodes such that the first one has colour _A_, the second one has colour _B_,
  and there is a path from the first to the second only visiting nodes that have colour _C_, but neither colour _A_ nor _B_.
- Bubbles:
  All nodes reachable from the node of id _S_ by a pair of edge-disjoint paths.
- Sequence containment (not yet implemented):
  (…)