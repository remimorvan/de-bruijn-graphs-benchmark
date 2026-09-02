# On directed paths

The DBG is a **directed** and **symmetric** graph.
This is due to the fact that each node represents both a given unitig and its reverse complement.
Edge are annotated, by a pair of signs {+, -} called "strand orientation", whose semantics is as follows:
- ++: last(1) = first(2)
- --: last_rc(1) = first_rc(2)
- +-: last(1) = first_rc(2)
- -+: last_rc(1) = first(2)
  
where last(1) (resp. last\_rc(1)) denotes the last $(k-1)$-mer of the source
(resp. reverse complement of the source), and first(2) (resp. first\_rc(2)) denotes
the first $(k-1)$-mer of the target.

We define a **directed path** in the DBG to be a sequence
$$u_0 \xrightarrow[s_1t_1]{e_1} u_1 \xrightarrow[s_2t_2]{e_2}  \cdots \xrightarrow[s_nt_n]{e_n} u_n$$
such that $t_i = s_{i+1}$`, where $s_i, t_i \in \{+, -\}$
and $s_it_i$ represents the strand orientation of edge $e_i$.

Note: edges are symmetric, but not duplicated. For instance, a unitig `A^k`(whose reverse complement is `T^k`)
will have a unique self-loop annotated by `--` even if you could expect two self-loops (one labelled by `--` and the other by `++`). Except in this degenerate case, for every edge $u \xrightarrow[st]{} v$ in the graph,
then the edge $v \xrightarrow[\bar t \bar s]{} u$ also belongs to the graph, where $\bar + = -$ and $\bar - = +$.

# Queries of the benchmark (name and semantics)

Italics denote parameters of the query.
**Whenever we use the terms "path", "reachable", etc.
we implicitely use the directed path semantics defined above.**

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
  All nodes reachable from the node of id _S_ by a pair of distinct directed paths that are node-disjoint.
- Sequence containment (not yet implemented):
  (…)