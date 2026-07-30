-- Parametric query: substitute <SOURCE> from reachability_oneend_nodes.params.
-- All nodes reachable from node id <SOURCE> (unbounded; transitive closure).
-- Unlike reachability_oneend_dist.sql, this needs no distance bound: UNION
-- dedups a node's (single-column) row against any prior identical row, so
-- once every reachable node has been found once, no new rows appear and the
-- recursion reaches a fixpoint on its own -- even though the graph stores
-- every adjacency symmetrically (every edge part of a 2-cycle).
WITH RECURSIVE reachable(node) AS (
		SELECT <SOURCE>
	UNION
		SELECT edges.target
		FROM reachable
			JOIN edges ON reachable.node = edges.source
) SELECT node FROM reachable;
