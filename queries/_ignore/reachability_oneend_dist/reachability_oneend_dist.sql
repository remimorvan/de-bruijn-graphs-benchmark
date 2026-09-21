-- Parametric: substitute :SOURCE from reachability_oneend_dist.params.
-- All nodes reachable from :SOURCE by a directed path (unbounded), with
-- minimum distance (in edges) -- see queries/queries.md's "On directed
-- paths": a path's last sign is tracked alongside dist, and extending it
-- requires that sign to match the next edge's leftsign -- same state as
-- signed_graph.py's signed graph.
-- Distance can't reach a fixpoint on its own: graphs store every adjacency
-- symmetrically, so a node in a cycle would be re-derived at ever-increasing
-- dist forever. bound.n (number of nodes) is a safe cap for the
-- sign-tracking recursion below: a shortest sign-consistent walk is
-- simple in (node, sign) space (2 sign-states per node, same as
-- signed_graph.py's SIGNS), so it needs strictly fewer hops than
-- 2 * bound.n.
WITH RECURSIVE
	bound (n) AS (
		SELECT
			COUNT(*)
		FROM
			nodes
	),
	reachable (node, sign, dist) AS (
		SELECT
			:SOURCE,
			1,
			0
		UNION
		SELECT
			:SOURCE,
			-1,
			0
		UNION
		SELECT
			edges.target,
			edges.rightsign,
			reachable.dist + 1
		FROM
			reachable
			JOIN edges ON reachable.node = edges.source
			AND reachable.sign = edges.leftsign
			CROSS JOIN bound
		WHERE
			reachable.dist < 2 * bound.n
	)
SELECT
	node,
	MIN(dist)
FROM
	reachable
GROUP BY
	node;
