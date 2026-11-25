-- Parameters:	'Exon(exon-XM_045115424.1-13)', 'Exon(exon-XM_045115424.1-12)', 'Exon' and 211639352
WITH RECURSIVE
	-- 'Exon(exon-XM_045115424.1-12)' unitigs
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
					fullname = 'Exon(exon-XM_045115424.1-12)'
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
					fullname = 'Exon(exon-XM_045115424.1-13)'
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
			reachable.iter < 211639352
			-- Paths that have not yet reached 'Exon(exon-XM_045115424.1-12)'
			AND NOT EXISTS (
				SELECT
					1
				FROM
					rightnodes
				WHERE
					rightnodes.node = reachable.node
			)
			AND (
				-- Paths that have reached 'Exon(exon-XM_045115424.1-12)'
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
