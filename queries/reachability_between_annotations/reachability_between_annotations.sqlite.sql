-- Parameters:	:LEFT, :RIGHT, :BLOCK and :MAXDEPTH
WITH RECURSIVE
	-- :RIGHT unitigs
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
					fullname = :RIGHT
			)
	),
	-- Unitigs with an annotation of type :BLOCK
	blockednodes AS MATERIALIZED (
		SELECT
			annotations.node
		FROM
			annotations
			JOIN annotation_names ON annotation_names.id = annotations.annotationid
		WHERE
			annotation_names.type = :BLOCK
	),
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
					rightnodes
				WHERE
					rightnodes.node = reachable.node
			)
			AND (
				-- Paths that have reached :RIGHT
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
	)
SELECT
	MIN(reachable.length)
FROM
	reachable
	JOIN rightnodes ON rightnodes.node = reachable.node
HAVING
	COUNT(*) > 0;
