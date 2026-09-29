-- Parameters:	'Exon(transcript:ENST05315201658)' and 'Exon(transcript:ENST05315017394)'
-- Query: Identify if there is a bidirected path starting
-- from a unitig tagged with 'Exon(transcript:ENST05315201658)',
-- ending at a unitig tagged with 'Exon(transcript:ENST05315017394)',
-- and such that no intermediate node in the path has an exon annotation.
-- Returns the total number of nucleobases in the shortest path if a
-- path exists ; returns no row otherwise.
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
			annotations.annotation = 'Exon(transcript:ENST05315201658)'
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
			-- Paths that have not yet reached 'Exon(transcript:ENST05315017394)'
			AND NOT EXISTS (
				SELECT
					1
				FROM
					annotations
				WHERE
					annotations.node = reachable.node
					AND annotations.annotation = 'Exon(transcript:ENST05315017394)'
			)
			AND (
				-- Paths that have reached 'Exon(transcript:ENST05315017394)'
				EXISTS (
					SELECT
						1
					FROM
						annotations
					WHERE
						annotations.node = edges.target
						AND annotations.annotation = 'Exon(transcript:ENST05315017394)'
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
	)
SELECT
	MIN(reachable.length)
FROM
	reachable
	JOIN annotations ON annotations.node = reachable.node
WHERE
	annotations.annotation = 'Exon(transcript:ENST05315017394)'
HAVING
	COUNT(*) > 0;
