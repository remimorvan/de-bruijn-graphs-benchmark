-- Parametric: substitute <SOURCE> from reachability_oneend_dist.params.
-- All nodes reachable from <SOURCE> (unbounded), with minimum distance (in
-- edges). Distance can't reach a fixpoint on its own: graphs store every
-- adjacency symmetrically, so a node in a cycle would be re-derived at
-- ever-increasing dist forever. bound.n (size of the reachable set, via its
-- own terminating recursive CTE) is a safe cap -- no shortest path needs
-- more hops than there are reachable nodes.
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
