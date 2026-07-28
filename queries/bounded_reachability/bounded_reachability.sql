-- Parametric query: substitute <SOURCE>/<MAXDIST> from bounded_reachability.params.
-- All nodes reachable from node id <SOURCE> by a path of length at most <MAXDIST>,
-- together with their minimum distance.
-- <MAXDIST> is the maximum distance (inclusive): the recursion expands a node only
-- while its distance is < <MAXDIST>, so its successors (distance +1) reach up to <MAXDIST>.
WITH RECURSIVE reachable(node, dist) AS (
		SELECT <SOURCE>, 0
	UNION
		SELECT edges.target, reachable.dist + 1
		FROM reachable
			JOIN edges ON reachable.node = edges.source AND reachable.dist < <MAXDIST>
) SELECT node, MIN(dist) FROM reachable GROUP BY node ORDER BY MIN(dist);
