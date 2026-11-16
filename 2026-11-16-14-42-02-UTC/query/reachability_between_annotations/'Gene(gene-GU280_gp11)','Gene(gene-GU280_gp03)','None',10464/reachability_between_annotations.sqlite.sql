-- Parameters:	'Gene(gene-GU280_gp11)', 'Gene(gene-GU280_gp03)', 'None' and 10464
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
					fullname = 'Gene(gene-GU280_gp11)'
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
			reachable.iter < 10464
			-- Paths that have not yet reached 'Gene(gene-GU280_gp03)'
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
							fullname = 'Gene(gene-GU280_gp03)'
					)
			)
			AND (
				-- Paths that have reached 'Gene(gene-GU280_gp03)'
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
								fullname = 'Gene(gene-GU280_gp03)'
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
								AND annotation_names.type = 'None'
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
			fullname = 'Gene(gene-GU280_gp03)'
	)
HAVING
	COUNT(*) > 0;
