WITH RECURSIVE
	exonic_ends (node) AS (
		SELECT DISTINCT
			(source)
		FROM
			edges
			JOIN annotations AS ann_source ON ann_source.name = source
			JOIN annotations AS ann_target ON ann_target.name = target
		WHERE
			SUBSTRING(ann_source.annotation, 1, 4) = 'Exon'
			AND SUBSTRING(ann_target.annotation, 1, 4) = 'Exon'
		GROUP BY
			source
		HAVING
			COUNT(target) = 2
	),
	bound (n) AS (
		SELECT
			COUNT(*)
		FROM
			nodes
	),
	reachable (source, target, sign, dist) AS (
		SELECT
			exonic_ends.node,
			exonic_ends.node,
			NULL,
			0
		FROM
			exonic_ends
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
			CROSS JOIN bound
		WHERE
			reachable.dist < 3 * bound.n
	)
SELECT
	source,
	target,
	dist
FROM
	reachable
	JOIN exonic_ends ON reachable.target = exonic_ends.node
WHERE
	source <> target
	-- LIMIT
	-- 	1000
ORDER BY
	dist;