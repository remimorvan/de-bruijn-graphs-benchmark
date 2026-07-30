-- Parametric query: substitute <SOURCE> from reachability_oneend_dist.params.
-- All nodes reachable from node id <SOURCE> (unbounded), together with their
-- minimum distance (in edges) from it.
--
-- Tracking distance can't reach a fixpoint on its own the way plain
-- reachability does: this project's graphs store every adjacency
-- symmetrically (both directions as separate edges), so every edge is part
-- of a 2-cycle, and a node in a cycle would be re-derived at ever-increasing
-- dist forever without an explicit bound (UNION only dedups byte-identical
-- rows, and (node, dist) is never identical to a prior row once dist keeps
-- growing). bound.n is the size of the reachable set, computed via its own
-- separately-terminating recursive CTE (same shape as the plain
-- reachability_oneend query used to be) -- no shortest path needs more hops
-- than there are reachable nodes, so that count is a safe, correct cap.
WITH RECURSIVE
bound(n) AS (
	SELECT COUNT(*) FROM (
		WITH RECURSIVE bound_reachable(node) AS (
				SELECT <SOURCE>
			UNION
				SELECT edges.target
				FROM bound_reachable
					JOIN edges ON bound_reachable.node = edges.source
		) SELECT node FROM bound_reachable
	)
),
reachable(node, dist) AS (
		SELECT <SOURCE>, 0
	UNION
		SELECT edges.target, reachable.dist + 1
		FROM reachable
			JOIN edges ON reachable.node = edges.source
			CROSS JOIN bound
		WHERE reachable.dist < bound.n
)
SELECT node, MIN(dist) FROM reachable GROUP BY node;
