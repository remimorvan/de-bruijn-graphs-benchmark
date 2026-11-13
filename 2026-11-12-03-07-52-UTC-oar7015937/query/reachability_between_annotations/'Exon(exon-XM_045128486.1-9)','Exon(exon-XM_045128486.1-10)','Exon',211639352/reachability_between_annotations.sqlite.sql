-- Parameters:	'Exon(exon-XM_045128486.1-9)', 'Exon(exon-XM_045128486.1-10)', 'Exon' and 211639352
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
			annotations.annotation = (
				SELECT
					id
				FROM
					annotation_names
				WHERE
					fullname = 'Exon(exon-XM_045128486.1-9)'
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
			reachable.iter < 211639352
			-- Paths that have not yet reached 'Exon(exon-XM_045128486.1-10)'
			AND NOT EXISTS (
				SELECT
					1
				FROM
					annotations
				WHERE
					annotations.node = reachable.node
					AND annotations.annotation = (
						SELECT
							id
						FROM
							annotation_names
						WHERE
							fullname = 'Exon(exon-XM_045128486.1-10)'
					)
			)
			AND (
				-- Paths that have reached 'Exon(exon-XM_045128486.1-10)'
				EXISTS (
					SELECT
						1
					FROM
						annotations
					WHERE
						annotations.node = edges.target
						AND annotations.annotation = (
							SELECT
								id
							FROM
								annotation_names
							WHERE
								fullname = 'Exon(exon-XM_045128486.1-10)'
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
								annotation_names.id = annotations.annotation
								AND annotation_names.type = 'Exon'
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
	annotations.annotation = (
		SELECT
			id
		FROM
			annotation_names
		WHERE
			fullname = 'Exon(exon-XM_045128486.1-10)'
	)
HAVING
	COUNT(*) > 0;
