WITH RECURSIVE
	exonic_endpoints (node) AS (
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
	reachable (source, target, sign) AS (
		SELECT
			node,
			node,
			NULL
		FROM
			exonic_endpoints
		UNION
		SELECT
			reachable.source,
			edges.target,
			edges.rightsign
		FROM
			reachable
			JOIN edges ON reachable.target = edges.source
			AND (
				reachable.sign = edges.leftsign
				OR reachable.sign IS NULL
				OR edges.leftsign IS NULL
			)
	)
SELECT
	source,
	target
FROM
	reachable
LIMIT
	10;

-- Todo : remove source = target
-- Todo : add restriction that target is exonic endpoint
-- Todo: add restriction that intermediate nodes are non-exonic