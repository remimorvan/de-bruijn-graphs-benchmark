-- Parameters:	'Exon(exon-XR_006435369.1-13)', 'Exon(exon-XR_006435369.1-12)' and 'Exon'
WITH RECURSIVE
	-- 'Exon(exon-XR_006435369.1-13)' unitigs
	leftnodes AS MATERIALIZED (
		SELECT
			annotations.node
		FROM
			annotations
		WHERE
			annotations.annotationid = (
				SELECT
					id
				FROM
					annotation_names
				WHERE
					fullname = 'Exon(exon-XR_006435369.1-13)'
			)
	),
	-- 'Exon(exon-XR_006435369.1-12)' unitigs
	rightnodes AS MATERIALIZED (
		SELECT
			annotations.node
		FROM
			annotations
		WHERE
			annotations.annotationid = (
				SELECT
					id
				FROM
					annotation_names
				WHERE
					fullname = 'Exon(exon-XR_006435369.1-12)'
			)
	),
	-- Unitigs with an annotation of type 'Exon'
	blockednodes AS MATERIALIZED (
		SELECT
			annotations.node
		FROM
			annotations
			JOIN annotation_names ON annotation_names.id = annotations.annotationid
		WHERE
			annotation_names.type = 'Exon'
	),
	-- dir 0: from 'Exon(exon-XR_006435369.1-13)', length up to and including node; dir 1: to 'Exon(exon-XR_006435369.1-12)', length added after node;
	-- dir 2, node 0: the shortest 'Exon(exon-XR_006435369.1-13)' → 'Exon(exon-XR_006435369.1-12)' length through a state reached from both sides so far
	reachable (dir, node, sign, length) USING KEY (dir, node, sign, MIN(length)) AS (
		SELECT
			0,
			leftnodes.node,
			signs.sign,
			LENGTH(nodes.sequence)
		FROM
			leftnodes
			JOIN nodes ON nodes.node = leftnodes.node
			CROSS JOIN (
				SELECT
					1 AS sign
				UNION
				SELECT
					-1
			) AS signs
		UNION
		SELECT
			1,
			rightnodes.node,
			signs.sign,
			0
		FROM
			rightnodes
			CROSS JOIN (
				SELECT
					1 AS sign
				UNION
				SELECT
					-1
			) AS signs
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
					-- Paths that have not yet reached 'Exon(exon-XR_006435369.1-12)'
					AND NOT EXISTS (
						SELECT
							1
						FROM
							rightnodes
						WHERE
							rightnodes.node = reachable.node
					)
					AND (
						-- Paths that have reached 'Exon(exon-XR_006435369.1-12)'
						EXISTS (
							SELECT
								1
							FROM
								rightnodes
							WHERE
								rightnodes.node = edges.target
						)
						-- Paths that have reached a non-blocked unitig
						OR NOT EXISTS (
							SELECT
								1
							FROM
								blockednodes
							WHERE
								blockednodes.node = edges.target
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
					-- Paths that have not yet reached 'Exon(exon-XR_006435369.1-13)'
					AND NOT EXISTS (
						SELECT
							1
						FROM
							leftnodes
						WHERE
							leftnodes.node = reachable.node
					)
					AND (
						-- Paths that have reached 'Exon(exon-XR_006435369.1-13)'
						EXISTS (
							SELECT
								1
							FROM
								leftnodes
							WHERE
								leftnodes.node = edges.source
						)
						-- Paths that have reached a non-blocked unitig
						OR NOT EXISTS (
							SELECT
								1
							FROM
								blockednodes
							WHERE
								blockednodes.node = edges.source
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
				-- Shortest 'Exon(exon-XR_006435369.1-13)' → 'Exon(exon-XR_006435369.1-12)' length through a state reached from both sides so far (NULL if none),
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
							MIN(stored.length) AS length
						FROM
							(
								SELECT
									2 AS dir,
									0 AS node,
									0 AS sign
							) AS key
							JOIN recurring.reachable AS stored ON stored.dir = key.dir
							AND stored.node = key.node
							AND stored.sign = key.sign
					) AS known
					CROSS JOIN (
						SELECT
							MIN(last.length + other.length) AS length
						FROM
							(
								SELECT
									1 - dir AS otherdir,
									node,
									sign,
									length
								FROM
									reachable
								WHERE
									dir < 2
							) AS last
							JOIN recurring.reachable AS other ON other.dir = last.otherdir
							AND other.node = last.node
							AND other.sign = last.sign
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
