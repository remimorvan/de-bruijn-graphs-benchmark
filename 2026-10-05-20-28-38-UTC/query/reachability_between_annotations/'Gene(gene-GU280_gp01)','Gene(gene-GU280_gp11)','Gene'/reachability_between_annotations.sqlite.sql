-- Parameters:	'Gene(gene-GU280_gp01)', 'Gene(gene-GU280_gp11)' and 'Gene'
WITH RECURSIVE
	reachable (node, sign, length, iter) AS (
		SELECT
			annotations.node,
			signs.sign,
			LENGTH(sequences.sequence),
			0
		FROM
			annotations
			JOIN sequences ON sequences.node = annotations.node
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
					fullname = 'Gene(gene-GU280_gp01)'
			)
		UNION
		SELECT
			edges.target,
			edges.rightsign,
			reachable.length + LENGTH(sequences.sequence) - (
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
			JOIN sequences ON sequences.node = edges.target
		WHERE
			reachable.iter < (
				SELECT
					2 * COUNT(*)
				FROM
					nodes
			)
			-- Paths that have not yet reached 'Gene(gene-GU280_gp11)'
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
							fullname = 'Gene(gene-GU280_gp11)'
					)
			)
			AND (
				-- Paths that have reached 'Gene(gene-GU280_gp11)'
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
								fullname = 'Gene(gene-GU280_gp11)'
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
	annotations.annotation = (
		SELECT
			id
		FROM
			annotation_names
		WHERE
			fullname = 'Gene(gene-GU280_gp11)'
	)
HAVING
	COUNT(*) > 0;
