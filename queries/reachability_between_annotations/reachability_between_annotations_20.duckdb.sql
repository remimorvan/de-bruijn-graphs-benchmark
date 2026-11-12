-- Parameters:	:LEFT, :RIGHT and :BLOCK
WITH RECURSIVE
	reachable (node, sign, length) USING KEY (node, sign, MIN(length)) AS (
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
			annotations.annotationid = (
				SELECT
					id
				FROM
					annotation_names
				WHERE
					fullname = :LEFT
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
			) + 1
		FROM
			reachable
			JOIN edges ON reachable.node = edges.source
			AND reachable.sign = edges.leftsign
			JOIN nodes ON nodes.node = edges.target
		WHERE
			-- Paths that have not yet reached :RIGHT
			NOT EXISTS (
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
							fullname = :RIGHT
					)
			)
			AND (
				-- Paths that have reached :RIGHT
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
								fullname = :RIGHT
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
								AND annotation_names.type = :BLOCK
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
						annotations.annotationid = (
							SELECT
								id
							FROM
								annotation_names
							WHERE
								fullname = :RIGHT
						)
				),
				9223372036854775807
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
			fullname = :RIGHT
	)
HAVING
	COUNT(*) > 0;
