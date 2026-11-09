-- Parameters:	:LEFT, :RIGHT and :BLOCK
WITH RECURSIVE
	reachable (node, sign, length, settled) USING KEY (node, sign, MIN(length), BOOL_OR(settled)) AS (
		SELECT
			annotations.node,
			signs.sign,
			LENGTH(nodes.sequence),
			FALSE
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
		(
			WITH
				frontier AS (
					SELECT
						pending.node,
						pending.sign,
						pending.length
					FROM
						recurring.reachable AS pending
					WHERE
						NOT pending.settled
						AND pending.length = (
							SELECT
								MIN(other.length)
							FROM
								recurring.reachable AS other
							WHERE
								NOT other.settled
						)
						AND NOT EXISTS (
							SELECT
								1
							FROM
								reachable AS done
								JOIN annotations ON annotations.node = done.node
							WHERE
								done.settled
								AND annotations.annotation = (
									SELECT
										id
									FROM
										annotation_names
									WHERE
										fullname = :RIGHT
								)
						)
				)
			SELECT
				frontier.node,
				frontier.sign,
				frontier.length,
				TRUE
			FROM
				frontier
			UNION ALL
			SELECT
				edges.target,
				edges.rightsign,
				frontier.length + LENGTH(nodes.sequence) - (
					SELECT
						k
					FROM
						graph_info
				) + 1,
				FALSE
			FROM
				frontier
				JOIN edges ON frontier.node = edges.source
				AND frontier.sign = edges.leftsign
				JOIN nodes ON nodes.node = edges.target
			WHERE
				-- Paths that have not yet reached :RIGHT
				NOT EXISTS (
					SELECT
						1
					FROM
						annotations
					WHERE
						annotations.node = frontier.node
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
				AND frontier.length + LENGTH(nodes.sequence) - (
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
									fullname = :RIGHT
							)
					),
					9223372036854775807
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
			fullname = :RIGHT
	)
HAVING
	COUNT(*) > 0;
