-- Parameters:	'Exon(transcript:ENST05315201609)' and 'Exon(transcript:ENST05315019379)'
-- Query: Identify if there is a bidirected path starting
-- from a unitig tagged with 'Exon(transcript:ENST05315201609)',
-- ending at a unitig tagged with 'Exon(transcript:ENST05315019379)',
-- and such that no intermediate node in the path has an exon annotation.
-- Returns the total number of nucleobases in the shortest path if a
-- path exists ; returns no row otherwise.
WITH RECURSIVE
	reachable (node, sign, length) USING KEY (node, sign) AS (
		SELECT
			annotations.node,
			signs.sign,
			LENGTH(sequences.sequence)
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
			annotations.annotation = 'Exon(transcript:ENST05315201609)'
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
						reachable.length + LENGTH(sequences.sequence) - (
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
					JOIN sequences ON sequences.node = edges.target
				WHERE
					-- Paths that have not yet reached 'Exon(transcript:ENST05315019379)'
					NOT EXISTS (
						SELECT
							1
						FROM
							annotations
						WHERE
							annotations.node = reachable.node
							AND annotations.annotation = 'Exon(transcript:ENST05315019379)'
					)
					AND (
						-- Paths that have reached 'Exon(transcript:ENST05315019379)'
						EXISTS (
							SELECT
								1
							FROM
								annotations
							WHERE
								annotations.node = edges.target
								AND annotations.annotation = 'Exon(transcript:ENST05315019379)'
						)
						-- Paths that have reached an non-exonic unitig
						OR NOT EXISTS (
							SELECT
								1
							FROM
								annotations
							WHERE
								annotations.node = edges.target
								AND SUBSTRING(annotations.annotation, 1, 4) = 'Exon'
						)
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
	annotations.annotation = 'Exon(transcript:ENST05315019379)'
HAVING
	COUNT(*) > 0;
