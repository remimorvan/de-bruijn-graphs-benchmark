-- Identify pairs of unitigs such that:
-- (1) both elements are exonic ends, and 
-- (2) there is a "small" path between the two nodes.
--
WITH RECURSIVE
	reachable (source, target, sign, dist) AS (
		(
			SELECT
				node,
				node,
				NULL,
				0
			FROM
				exonic_ends
			LIMIT
				100
		)
		UNION
		SELECT
			reachable.source,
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
		WHERE
			reachable.dist < 20
	)
SELECT
	source,
	target,
	MIN(dist)
FROM
	reachable
	JOIN exonic_ends ON reachable.target = exonic_ends.node
WHERE
	source != target
GROUP BY
	(source, target)
ORDER BY
	MIN(dst);