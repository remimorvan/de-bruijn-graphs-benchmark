-- TODO : THIS IS NOT GOOD: reachable is still quadratic 
-- Solution : start from the knowledge that the graph is (strongly) connected and 
-- increase the bound(n) one by one until paths exist.
WITH RECURSIVE
	random_nodes (name) AS (
		SELECT
			name
		FROM
			nodes
		ORDER BY
			RANDOM()
		LIMIT
			10
	),
	bound (n) AS (
		SELECT
			COUNT(*)
		FROM
			nodes
	),
	reachable (target, sign, dist) AS (
		SELECT
			random_nodes.name,
			NULL,
			0
		FROM
			random_nodes
		UNION
		SELECT
			edges.target,
			edges.rightsign,
			reachable.dist + 1
		FROM
			reachable
			JOIN edges ON reachable.target = edges.source
			AND (
				reachable.sign = edges.leftsign
				OR reachable.sign IS NULL
				OR edges.leftsign IS NULL
			)
			CROSS JOIN bound
		WHERE
			reachable.dist <= 2 * bound.n + 5 -- TODO: check if this bound makes sense
	)
SELECT
	MAX(dist)
FROM
	reachable;
