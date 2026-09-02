-- Parametric: substitute :SOURCE from reachability_oneend_dist.params.
-- All nodes reachable from :SOURCE by a directed path (unbounded), with
-- minimum distance (in edges) -- see queries/queries.md's "On directed
-- paths": a path's arrival sign is tracked alongside dist, and extending it
-- requires the accumulated path's sign to match the next edge's leftsign
-- (or either NULL, a wildcard) -- same "port" state as port_graph.py's
-- 3-port expansion.
-- Distance can't reach a fixpoint on its own: graphs store every adjacency
-- symmetrically, so a node in a cycle would be re-derived at ever-increasing
-- dist forever. bound.n (size of the *plain* reachable set, via its own
-- terminating recursive CTE, ignoring signs) is a safe cap for the
-- sign-tracking recursion below too: a shortest sign-consistent walk is
-- simple in (node, sign) space (<=3 distinct sign-states per node: '+', '-',
-- NULL, same as port_graph.py's PORTS), so it needs strictly fewer hops than
-- 3 * bound.n.
WITH RECURSIVE
	bound (n) AS (
		SELECT
			COUNT(*)
		FROM
			(
				WITH RECURSIVE
					bound_reachable (node) AS (
						SELECT
							:SOURCE
						UNION
						SELECT
							edges.target
						FROM
							bound_reachable
							JOIN edges ON bound_reachable.node = edges.source
					)
				SELECT
					node
				FROM
					bound_reachable
			)
	),
	reachable (node, sign, dist) AS (
		SELECT
			:SOURCE,
			NULL,
			0
		UNION
		SELECT
			edges.target,
			edges.rightsign,
			reachable.dist + 1
		FROM
			reachable
			JOIN edges ON reachable.node = edges.source
			AND (
				reachable.sign = edges.leftsign
				OR reachable.sign IS NULL
				OR edges.leftsign IS NULL
			)
			CROSS JOIN bound
		WHERE
			reachable.dist < 3 * bound.n
	)
SELECT
	node,
	MIN(dist)
FROM
	reachable
GROUP BY
	node;
