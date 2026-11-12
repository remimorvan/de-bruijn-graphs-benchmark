-- Parameters: 'ChineseSpring', 'Paragon', 'Exon(exon-XR_006435198.1-1)'
WITH RECURSIVE
	-- Subtable of colors table, filtered to only keep 'ChineseSpring' and 'Paragon'
	filtered_colors (node, colorid) AS (
		SELECT
			colors.node,
			colors.colorid
		FROM
			colors
			JOIN color_names ON colors.colorid = color_names.id
		WHERE
			(
				color_names.name = 'ChineseSpring'
				OR color_names.name = 'Paragon'
			)
	),
	-- Nodes having both colours 'ChineseSpring' and 'Paragon' 
	bicoloured_nodes (node) AS (
		SELECT
			node
		FROM
			filtered_colors
		GROUP BY
			node
		HAVING
			COUNT(filtered_colors.colorid) = 2
	),
	-- Nodes having both colours 'ChineseSpring' and 'Paragon' and tagged with 'Exon(exon-XR_006435198.1-1)'
	endpoints (node) AS (
		SELECT
			bicoloured_nodes.node
		FROM
			bicoloured_nodes
			JOIN annotations ON annotations.node = bicoloured_nodes.node
		WHERE
			annotations.annotation = (
				SELECT
					id
				FROM
					annotation_names
				WHERE
					fullname = 'Exon(exon-XR_006435198.1-1)'
			)
	),
	allsigns (sign) AS (
		SELECT
			1
		UNION
		SELECT
			-1
	),
	alltwocolors (id) AS (
		SELECT
			color_names.id
		FROM
			(
				SELECT
					'ChineseSpring' AS colorname
				UNION
				SELECT
					'Paragon'
			)
			JOIN color_names ON color_names.name = colorname
	),
	-- Computes bidirected paths (using a bidirectional BFS):
	-- (source, _) ->* (leftnode, leftsign) 
	-- (rightnode, rightsign) ->* (target, _)
	-- where source and target have both colors, and other nodes in the path
	-- have color `colorid` but not the other color.
	-- leftlist, rightlist: states 2 * node + (sign = -1), from source and to target
	bidirectional_search (
		sourcenode,
		sourcesign,
		targetnode,
		targetsign,
		colorid,
		leftnode,
		leftsign,
		rightnode,
		rightsign,
		lastextension, -- 0 if last extension was on the left, 1 if on the right
		leftlist,
		rightlist,
	) AS (
		SELECT
			bn1.node,
			s1.sign,
			bn2.node,
			s2.sign,
			alltwocolors.id,
			bn1.node,
			s1.sign,
			bn2.node,
			s2.sign,
			1,
			[2 * CAST(bn1.node AS BIGINT) + CAST(s1.sign = -1 AS INTEGER)],
			[2 * CAST(bn2.node AS BIGINT) + CAST(s2.sign = -1 AS INTEGER)]
		FROM
			endpoints AS bn1
			JOIN endpoints AS bn2 ON bn1.node <> bn2.node
			CROSS JOIN alltwocolors
			CROSS JOIN allsigns AS s1
			CROSS JOIN allsigns AS s2
		UNION ALL
		(
			-- Extend on the right, to a state not on the path or the left half's current one, if last extension was on the left
			-- and left- (node, sign) and right- (node, sign) are distinct.
			SELECT
				bidirectional_search.sourcenode,
				bidirectional_search.sourcesign,
				bidirectional_search.targetnode,
				bidirectional_search.targetsign,
				bidirectional_search.colorid,
				bidirectional_search.leftnode,
				bidirectional_search.leftsign,
				extensionright.source,
				extensionright.leftsign,
				1,
				bidirectional_search.leftlist,
				CASE
					WHEN extensionright.source = bidirectional_search.leftnode
					AND extensionright.leftsign = bidirectional_search.leftsign THEN bidirectional_search.rightlist
					ELSE list_append (bidirectional_search.rightlist, 2 * CAST(extensionright.source AS BIGINT) + CAST(extensionright.leftsign = -1 AS INTEGER))
				END
			FROM
				bidirectional_search
				JOIN edges AS extensionright ON extensionright.target = bidirectional_search.rightnode
				AND bidirectional_search.rightsign = extensionright.rightsign
				JOIN filtered_colors ON filtered_colors.node = extensionright.source
				AND filtered_colors.colorid = bidirectional_search.colorid
			WHERE
				bidirectional_search.lastextension = 0
				AND (
					(
						extensionright.source = bidirectional_search.leftnode
						AND extensionright.leftsign = bidirectional_search.leftsign
					)
					OR NOT (list_contains (bidirectional_search.leftlist, 2 * CAST(extensionright.source AS BIGINT) + CAST(extensionright.leftsign = -1 AS INTEGER)) OR list_contains (bidirectional_search.rightlist, 2 * CAST(extensionright.source AS BIGINT) + CAST(extensionright.leftsign = -1 AS INTEGER)))
				)
				AND extensionright.source NOT IN (
					SELECT
						node
					FROM
						bicoloured_nodes
				)
				AND (
					bidirectional_search.leftnode <> bidirectional_search.rightnode
					OR bidirectional_search.leftsign <> bidirectional_search.rightsign
				)
			UNION ALL
			-- Extend on the left, to a state not on the path or the right half's current one, if last extension was on the right
			-- and left- (node, sign) and right- (node, sign) are distinct.
			SELECT
				bidirectional_search.sourcenode,
				bidirectional_search.sourcesign,
				bidirectional_search.targetnode,
				bidirectional_search.targetsign,
				bidirectional_search.colorid,
				extensionleft.target,
				extensionleft.rightsign,
				bidirectional_search.rightnode,
				bidirectional_search.rightsign,
				0,
				CASE
					WHEN extensionleft.target = bidirectional_search.rightnode
					AND extensionleft.rightsign = bidirectional_search.rightsign THEN bidirectional_search.leftlist
					ELSE list_append (bidirectional_search.leftlist, 2 * CAST(extensionleft.target AS BIGINT) + CAST(extensionleft.rightsign = -1 AS INTEGER))
				END,
				bidirectional_search.rightlist
			FROM
				bidirectional_search
				JOIN edges AS extensionleft ON extensionleft.source = bidirectional_search.leftnode
				AND bidirectional_search.leftsign = extensionleft.leftsign
				JOIN filtered_colors ON filtered_colors.node = extensionleft.target
				AND filtered_colors.colorid = bidirectional_search.colorid
			WHERE
				bidirectional_search.lastextension = 1
				AND (
					(
						extensionleft.target = bidirectional_search.rightnode
						AND extensionleft.rightsign = bidirectional_search.rightsign
					)
					OR NOT (list_contains (bidirectional_search.leftlist, 2 * CAST(extensionleft.target AS BIGINT) + CAST(extensionleft.rightsign = -1 AS INTEGER)) OR list_contains (bidirectional_search.rightlist, 2 * CAST(extensionleft.target AS BIGINT) + CAST(extensionleft.rightsign = -1 AS INTEGER)))
				)
				AND extensionleft.target NOT IN (
					SELECT
						node
					FROM
						bicoloured_nodes
				)
				AND (
					bidirectional_search.leftnode <> bidirectional_search.rightnode
					OR bidirectional_search.leftsign <> bidirectional_search.rightsign
				)
		)
	),
	-- Complete paths with at least one internal node
	longpaths AS (
		SELECT
			sourcenode,
			sourcesign,
			targetnode,
			targetsign,
			colorid,
			list_transform (leftlist || list_reverse (rightlist), lambda x: x // 2) AS nodelist
		FROM
			bidirectional_search
		WHERE
			leftnode = rightnode
			AND leftsign = rightsign
	),
	-- Complete paths, and edges between two endpoints as paths of either colour
	paths AS (
		SELECT
			*
		FROM
			longpaths
		UNION ALL
		SELECT
			edges.source,
			edges.leftsign,
			edges.target,
			edges.rightsign,
			alltwocolors.id,
			[edges.source, edges.target]
		FROM
			endpoints AS e1
			JOIN edges ON edges.source = e1.node
			JOIN endpoints AS e2 ON e2.node = edges.target
			CROSS JOIN alltwocolors
	)
	-- Output
SELECT
	paths.sourcenode,
	paths.targetnode,
	color_names.name AS colorname,
	paths.nodelist
FROM
	paths
	JOIN color_names ON color_names.id = paths.colorid
WHERE
	paths.sourcenode < paths.targetnode
	AND EXISTS (
		SELECT
			1
		FROM
			paths AS otherpaths
		WHERE
			otherpaths.sourcenode = paths.sourcenode
			AND otherpaths.sourcesign = paths.sourcesign
			AND otherpaths.targetnode = paths.targetnode
			AND otherpaths.targetsign = paths.targetsign
			AND otherpaths.colorid <> paths.colorid
			AND (
				LENGTH(paths.nodelist) > 2
				OR LENGTH(otherpaths.nodelist) > 2
			)
	)
ORDER BY
	(sourcenode, targetnode);