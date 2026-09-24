-- Identify pairs of unitigs such that:
-- (1) both elements are exonic ends, and 
-- (2) there is a "small" path between the two nodes.
--
WITH RECURSIVE
	reachable (source, target, sign, dist) AS (
		SELECT
			seeds.node,
			seeds.node,
			signs.sign,
			0
		FROM
			(
				SELECT
					node
				FROM
					exonic_ends
				LIMIT
					150
			) AS seeds
			CROSS JOIN (
				SELECT
					1 AS sign
				UNION
				SELECT
					-1
			) AS signs
		UNION
		SELECT
			reachable.source,
			edges.target,
			edges.rightsign,
			reachable.dist + 1
		FROM
			reachable
			JOIN edges ON reachable.target = edges.source
			AND reachable.sign = edges.leftsign
		WHERE
			reachable.dist < 25
	)
SELECT
	exonic_ends_source.exon,
	exonic_ends_target.exon,
	MIN(dist)
FROM
	reachable
	JOIN exonic_ends AS exonic_ends_source ON reachable.source = exonic_ends_source.node
	JOIN exonic_ends AS exonic_ends_target ON reachable.target = exonic_ends_target.node
WHERE
	source != target
GROUP BY
	(exonic_ends_source.exon, exonic_ends_target.exon)
ORDER BY
	MIN(dist);