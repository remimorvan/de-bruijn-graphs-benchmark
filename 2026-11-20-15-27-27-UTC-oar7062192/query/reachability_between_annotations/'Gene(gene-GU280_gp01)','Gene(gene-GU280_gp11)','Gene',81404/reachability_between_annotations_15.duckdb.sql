-- Parameters:	'Gene(gene-GU280_gp01)', 'Gene(gene-GU280_gp11)' and 'Gene'
WITH RECURSIVE
	-- 'Gene(gene-GU280_gp01)' unitigs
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
					fullname = 'Gene(gene-GU280_gp01)'
			)
	),
	-- 'Gene(gene-GU280_gp11)' unitigs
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
					fullname = 'Gene(gene-GU280_gp11)'
			)
	),
	-- Unitigs with an annotation of type 'Gene'
	blockednodes AS MATERIALIZED (
		SELECT
			annotations.node
		FROM
			annotations
			JOIN annotation_names ON annotation_names.id = annotations.annotationid
		WHERE
			annotation_names.type = 'Gene'
	),
	-- dir 0: from 'Gene(gene-GU280_gp01)', length up to and including node; dir 1: to 'Gene(gene-GU280_gp11)', length added after node
	reachable (dir, node, sign, length) USING KEY (dir, node, sign) AS (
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
		UNION ALL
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
		UNION ALL
		SELECT
			extensions.dir,
			extensions.node,
			extensions.sign,
			extensions.length
		FROM
			(
				SELECT
					steps.dir,
					steps.node,
					steps.sign,
					MIN(steps.length) AS length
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
							-- Paths that have not yet reached 'Gene(gene-GU280_gp11)'
							AND NOT EXISTS (
								SELECT
									1
								FROM
									rightnodes
								WHERE
									rightnodes.node = reachable.node
							)
							AND (
								-- Paths that have reached 'Gene(gene-GU280_gp11)'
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
							-- Paths that have not yet reached 'Gene(gene-GU280_gp01)'
							AND NOT EXISTS (
								SELECT
									1
								FROM
									leftnodes
								WHERE
									leftnodes.node = reachable.node
							)
							AND (
								-- Paths that have reached 'Gene(gene-GU280_gp01)'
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
					) AS steps
					CROSS JOIN (
						-- Shortest 'Gene(gene-GU280_gp01)' → 'Gene(gene-GU280_gp11)' length through a state reached from both sides so far (NULL if none),
						-- and whether each side grew in the last iteration
						SELECT
							(
								SELECT
									MIN(forward.length + backward.length)
								FROM
									recurring.reachable AS forward
									JOIN recurring.reachable AS backward ON forward.node = backward.node
									AND forward.sign = backward.sign
								WHERE
									forward.dir = 0
									AND backward.dir = 1
							) AS length,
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
					) AS meeting
				WHERE
					-- Extended below half of it, while the other side still grows if there is none yet
					CASE
						WHEN meeting.length IS NULL THEN CASE steps.dir
							WHEN 0 THEN meeting.backward_grows
							ELSE meeting.forward_grows
						END
						ELSE 2 * steps.parent < meeting.length
						AND steps.length < meeting.length
					END
				GROUP BY
					steps.dir,
					steps.node,
					steps.sign
			) AS extensions
			LEFT JOIN recurring.reachable AS known ON known.dir = extensions.dir
			AND known.node = extensions.node
			AND known.sign = extensions.sign
		WHERE
			known.length IS NULL
			OR extensions.length < known.length
	)
SELECT
	MIN(forward.length + backward.length)
FROM
	reachable AS forward
	JOIN reachable AS backward ON forward.node = backward.node
	AND forward.sign = backward.sign
WHERE
	forward.dir = 0
	AND backward.dir = 1
HAVING
	COUNT(*) > 0;
