-- Parameters:	:LEFT, :RIGHT, :BLOCK and :MAXDEPTH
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
			) + 1,
			reachable.iter + 1
		FROM
			reachable
			JOIN edges ON reachable.node = edges.source
			AND reachable.sign = edges.leftsign
			JOIN nodes ON nodes.node = edges.target
		WHERE
			reachable.iter < :MAXDEPTH
			-- Paths that have not yet reached :RIGHT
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
						AND annotations.annotation = (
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
								annotation_names.id = annotations.annotation
								AND annotation_names.type = :BLOCK
						)
				)
			)
		ORDER BY
			3
	)
SELECT
	reachable.length
FROM
	reachable
WHERE
	EXISTS (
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
					fullname = :RIGHT
			)
	)
LIMIT
	1;
