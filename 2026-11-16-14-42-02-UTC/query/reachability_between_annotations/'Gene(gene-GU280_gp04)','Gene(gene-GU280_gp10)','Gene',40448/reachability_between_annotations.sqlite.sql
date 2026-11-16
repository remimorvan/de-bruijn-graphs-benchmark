-- Parameters:	'Gene(gene-GU280_gp04)', 'Gene(gene-GU280_gp10)', 'Gene' and 40448
WITH RECURSIVE
	reachable (node, sign, length, iter) AS (
		SELECT
			annotations.node,
			signs.sign,
			LENGTH(nodes.sequence),
			0
		FROM
			annotations
			JOIN nodes ON nodes.node = annotations.node
			CROSS JOIN (
				SELECT
					1 AS sign
				UNION
				SELECT
					-1
			) AS signs
		WHERE
			annotations.annotationid = (
				SELECT
					id
				FROM
					annotation_names
				WHERE
					fullname = 'Gene(gene-GU280_gp04)'
			)
		UNION
		SELECT
			edges.target,
			edges.rightsign,
			reachable.length + LENGTH(nodes.sequence) - (
				SELECT
					k
				FROM
					graph_info
			) + 1,
			reachable.iter + 1
		FROM
			reachable
			JOIN edges ON reachable.node = edges.source
			AND reachable.sign = edges.leftsign
			JOIN nodes ON nodes.node = edges.target
		WHERE
			reachable.iter < 40448
			-- Paths that have not yet reached 'Gene(gene-GU280_gp10)'
			AND NOT EXISTS (
				SELECT
					1
				FROM
					annotations
				WHERE
					annotations.node = reachable.node
					AND annotations.annotationid = (
						SELECT
							id
						FROM
							annotation_names
						WHERE
							fullname = 'Gene(gene-GU280_gp10)'
					)
			)
			AND (
				-- Paths that have reached 'Gene(gene-GU280_gp10)'
				EXISTS (
					SELECT
						1
					FROM
						annotations
					WHERE
						annotations.node = edges.target
						AND annotations.annotationid = (
							SELECT
								id
							FROM
								annotation_names
							WHERE
								fullname = 'Gene(gene-GU280_gp10)'
						)
				)
				-- Paths that have reached a non-blocked unitig
				OR NOT EXISTS (
					SELECT
						1
					FROM
						annotations
					WHERE
						annotations.node = edges.target
						AND EXISTS (
							SELECT
								1
							FROM
								annotation_names
							WHERE
								annotation_names.id = annotations.annotationid
								AND annotation_names.type = 'Gene'
						)
				)
			)
	)
SELECT
	MIN(reachable.length)
FROM
	reachable
	JOIN annotations ON annotations.node = reachable.node
WHERE
	annotations.annotationid = (
		SELECT
			id
		FROM
			annotation_names
		WHERE
			fullname = 'Gene(gene-GU280_gp10)'
	)
HAVING
	COUNT(*) > 0;
