-- Parametric query: substitute <START>/<K> from bounded_reachability.params.
-- All nodes reachable from node id <START> by a path of length at most <K>,
-- together with their minimum distance.
-- <K> is the maximum distance (inclusive): the recursion expands a node only
-- while its distance is < <K>, so its successors (distance +1) reach up to <K>.
WITH RECURSIVE reachable(node, dist) AS (
		SELECT <START>, 0
	UNION
		SELECT edges.target, reachable.dist + 1
		FROM reachable
			JOIN edges ON reachable.node = edges.source AND reachable.dist < <K>
) SELECT node, MIN(dist) FROM reachable GROUP BY node ORDER BY MIN(dist);
