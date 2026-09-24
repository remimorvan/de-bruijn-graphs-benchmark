-- Parameters:	:EXONLEFT and :EXONRIGHT
-- Query: Identify if there is a bidirected path starting
-- from a unitig tagged with :EXONLEFT,
-- ending at a unitig tagged with :EXONRIGHT,
-- and such that no intermediate node in the path has an exon annotation.
-- Returns the total number of nucleobases in the shortest path if a
-- path exists ; returns NULL otherwise.
WITH RECURSIVE
	reachable (node, sign, length) AS (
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
			annotations.annotation = :EXONLEFT
		UNION
		( -- Paths that have reached :EXONRIGHT
			SELECT
				edges.target,
				edges.rightsign,
				reachable.length + LENGTH(sequences.sequence) - (
					SELECT
						k
					FROM
						graph_info
				) - 1
			FROM
				reachable
				JOIN edges ON reachable.node = edges.source
				AND reachable.sign = edges.leftsign
				JOIN annotations AS annotations_newtarget ON annotations_newtarget.node = edges.target
				JOIN annotations AS annotations_oldtarget ON annotations_oldtarget.node = edges.target
				JOIN sequences ON sequences.node = edges.target
			WHERE
				annotations_oldtarget.annotation <> :EXONRIGHT
				AND annotations_newtarget.annotation = :EXONRIGHT
			UNION
			-- Paths that have reached an non-exonic unitig
			SELECT
				edges.target,
				edges.rightsign,
				reachable.length + LENGTH(sequences.sequence) - (
					SELECT
						k
					FROM
						graph_info
				) - 1
			FROM
				reachable
				JOIN edges ON reachable.node = edges.source
				AND reachable.sign = edges.leftsign
				JOIN annotations AS annotations_newtarget ON annotations_newtarget.node = edges.target
				JOIN annotations AS annotations_oldtarget ON annotations_oldtarget.node = edges.target
				JOIN sequences ON sequences.node = edges.target
			WHERE
				annotations_oldtarget.annotation <> :EXONRIGHT
				AND SUBSTRING(annotations_newtarget.annotation, 1, 4) = 'Exon'
			GROUP BY
				edges.target,
				edges.rightsign
			HAVING
				COUNT(annotations_newtarget.annotation) = 0
		)
	)
SELECT DISTINCT
	MIN(reachable.length)
FROM
	reachable
	JOIN annotations ON annotations.node = reachable.node
WHERE
	annotations.annotation = :EXONRIGHT;