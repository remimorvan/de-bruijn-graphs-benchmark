-- Parameters:	:LEFT, :RIGHT and :BLOCK
WITH RECURSIVE
	-- dir 0: from :LEFT, length up to and including node; dir 1: to :RIGHT, length added after node;
	-- dir 2, node 0: the shortest :LEFT → :RIGHT length through a state reached from both sides so far
	reachable (dir, node, sign, length) USING KEY (dir, node, sign, MIN(length)) AS (
		SELECT
			0,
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
			1,
			annotations.node,
			signs.sign,
			0
		FROM
			annotations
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
					fullname = :RIGHT
			)
		UNION
		SELECT
			extensions.dir,
			extensions.node,
			extensions.sign,
			CASE extensions.dir
				WHEN 2 THEN meeting.length
				ELSE extensions.length
			END
		FROM
			(
				SELECT
					0 AS dir,
					edges.target AS node,
					edges.rightsign AS sign,
					reachable.length AS parent,
					reachable.length + LENGTH(nodes.sequence) - (
						SELECT
							k
						FROM
							graph_info
					) + 1 AS length
				FROM
					reachable
					JOIN edges ON reachable.node = edges.source
					AND reachable.sign = edges.leftsign
					JOIN nodes ON nodes.node = edges.target
				WHERE
					reachable.dir = 0
					-- Paths that have not yet reached :RIGHT
					AND NOT EXISTS (
						SELECT
							1
						FROM
							annotations
						WHERE
							annotations.node = edges.source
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
				UNION ALL
				SELECT
					1,
					edges.source,
					edges.leftsign,
					reachable.length,
					reachable.length + LENGTH(nodes.sequence) - (
						SELECT
							k
						FROM
							graph_info
					) + 1
				FROM
					reachable
					JOIN edges ON reachable.node = edges.target
					AND reachable.sign = edges.rightsign
					JOIN nodes ON nodes.node = edges.target
				WHERE
					reachable.dir = 1
					-- Paths that have not yet reached :RIGHT
					AND NOT EXISTS (
						SELECT
							1
						FROM
							annotations
						WHERE
							annotations.node = edges.source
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
				UNION ALL
				SELECT
					2,
					0,
					0,
					NULL,
					NULL
			) AS extensions
			CROSS JOIN (
				-- Shortest :LEFT → :RIGHT length through a state reached from both sides so far (NULL if none),
				-- the one known before the last iteration, and whether each side grew in the last iteration
				SELECT
					LEAST(known.length, latest.length) AS length,
					known.length AS known,
					EXISTS (
						SELECT
							1
						FROM
							reachable AS last
						WHERE
							last.dir = 0
					) AS forward_grows,
					EXISTS (
						SELECT
							1
						FROM
							reachable AS last
						WHERE
							last.dir = 1
					) AS backward_grows
				FROM
					(
						SELECT
							MIN(length) AS length
						FROM
							recurring.reachable
						WHERE
							dir = 2
					) AS known
					CROSS JOIN (
						SELECT
							MIN(last.length + other.length) AS length
						FROM
							reachable AS last
							JOIN recurring.reachable AS other ON last.node = other.node
							AND last.sign = other.sign
							AND other.dir = 1 - last.dir
						WHERE
							last.dir < 2
					) AS latest
			) AS meeting
		WHERE
			-- Extended below half of it, while the other side still grows if there is none yet;
			-- itself if shorter than the one known
			CASE
				WHEN extensions.dir = 2 THEN meeting.length IS DISTINCT FROM meeting.known
				WHEN meeting.length IS NULL THEN CASE extensions.dir
					WHEN 0 THEN meeting.backward_grows
					ELSE meeting.forward_grows
				END
				ELSE 2 * extensions.parent < meeting.length
				AND extensions.length < meeting.length
			END
	)
SELECT
	length
FROM
	reachable
WHERE
	dir = 2;
