-- Parameters:	'Exon(transcript:ENST05315201609)', 'Exon(transcript:ENST05315019379)' and 'Exon'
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
			annotations.annotation = 'Exon(transcript:ENST05315201609)'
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
			-- Paths that have not yet reached 'Exon(transcript:ENST05315019379)'
			AND NOT EXISTS (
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
				-- Paths that have reached a non-blocked unitig
				OR NOT EXISTS (
					SELECT
						1
					FROM
						annotations
					WHERE
						annotations.node = edges.target
						AND SUBSTRING(annotations.annotation, 1, LENGTH('Exon')) = 'Exon'
				)
			)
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
