-- Parameters:	'Exon(exon-XM_044474545.1-11)', 'Exon(exon-XM_044474545.1-12)' and 'Exon'
WITH RECURSIVE
	reachable (node, sign, length) USING KEY (node, sign) AS (
		SELECT
			annotations.node,
			signs.sign,
			LENGTH(nodes.sequence)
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
					fullname = 'Exon(exon-XM_044474545.1-11)'
			)
		UNION ALL
		SELECT
			extensions.node,
			extensions.sign,
			extensions.length
		FROM
			(
				SELECT
					edges.target AS node,
					edges.rightsign AS sign,
					MIN(
						reachable.length + LENGTH(nodes.sequence) - (
							SELECT
								k
							FROM
								graph_info
						) + 1
					) AS length
				FROM
					reachable
					JOIN edges ON reachable.node = edges.source
					AND reachable.sign = edges.leftsign
					JOIN nodes ON nodes.node = edges.target
				WHERE
					-- Paths that have not yet reached 'Exon(exon-XM_044474545.1-12)'
					NOT EXISTS (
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
									fullname = 'Exon(exon-XM_044474545.1-12)'
							)
					)
					AND (
						-- Paths that have reached 'Exon(exon-XM_044474545.1-12)'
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
										fullname = 'Exon(exon-XM_044474545.1-12)'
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
					AND reachable.length + LENGTH(nodes.sequence) - (
						SELECT
							k
						FROM
							graph_info
					) + 1 < COALESCE(
						(
							SELECT
								MIN(best.length)
							FROM
								recurring.reachable AS best
								JOIN annotations ON annotations.node = best.node
							WHERE
								annotations.annotation = (
									SELECT
										id
									FROM
										annotation_names
									WHERE
										fullname = 'Exon(exon-XM_044474545.1-12)'
								)
						),
						9223372036854775807
					)
				GROUP BY
					edges.target,
					edges.rightsign
			) AS extensions
			LEFT JOIN recurring.reachable AS known ON known.node = extensions.node
			AND known.sign = extensions.sign
		WHERE
			known.length IS NULL
			OR extensions.length < known.length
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
			fullname = 'Exon(exon-XM_044474545.1-12)'
	)
HAVING
	COUNT(*) > 0;
