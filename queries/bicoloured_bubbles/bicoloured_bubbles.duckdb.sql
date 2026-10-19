-- Parameters: :COLORTOP, :COLORDOWN
WITH RECURSIVE
	-- Subtable of colors table, filtered to only keep :COLORTOP and :COLORDOWN
	filtered_colors (node, colorid) AS (
		SELECT
			colors.node,
			colors.colorid
		FROM
			colors
			JOIN color_names ON colors.colorid = color_names.id
		WHERE
			(
				color_names.name = :COLORTOP
				OR color_names.name = :COLORDOWN
			)
	),
	-- Nodes having both colours :COLORTOP and :COLORDOWN 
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
					:COLORTOP AS colorname
				UNION
				SELECT
					:COLORDOWN
			)
			JOIN color_names ON color_names.name = colorname
	),
	-- Computes bidirected paths (using a bidirectional BFS):
	-- (source, _) ->* (leftnode, leftsign) 
	-- (rightnode, rightsign) ->* (target, _)
	-- where source and target have both colors, and other nodes in the path
	-- have color `colorid` but not the other color.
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
		lastextension -- 0 if last extension was on the left, 1 if on the right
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
			1
		FROM
			bicoloured_nodes AS bn1
			JOIN bicoloured_nodes AS bn2 ON bn1.node <> bn2.node
			CROSS JOIN alltwocolors
			CROSS JOIN allsigns AS s1
			CROSS JOIN allsigns AS s2
		UNION
		(
			-- Extend on the right if last extension was on the left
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
				1
			FROM
				bidirectional_search
				JOIN edges AS extensionright ON extensionright.target = bidirectional_search.rightnode
				AND bidirectional_search.rightsign = extensionright.rightsign
				JOIN filtered_colors ON filtered_colors.node = extensionright.source
				AND filtered_colors.colorid = bidirectional_search.colorid
			WHERE
				bidirectional_search.lastextension = 0
				AND (
					extensionright.source NOT IN (
						SELECT
							node
						FROM
							bicoloured_nodes
					)
					OR (
						extensionright.source = bidirectional_search.sourcenode
						AND extensionright.leftsign = bidirectional_search.sourcesign
					)
				)
				AND (
					bidirectional_search.leftnode <> bidirectional_search.rightnode
					OR bidirectional_search.leftsign <> bidirectional_search.rightsign
				)
			UNION
			-- Extend on the left if last extension was on the right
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
				0
			FROM
				bidirectional_search
				JOIN edges AS extensionleft ON extensionleft.source = bidirectional_search.leftnode
				AND bidirectional_search.leftsign = extensionleft.leftsign
				JOIN filtered_colors ON filtered_colors.node = extensionleft.target
				AND filtered_colors.colorid = bidirectional_search.colorid
			WHERE
				bidirectional_search.lastextension = 1
				AND (
					extensionleft.target NOT IN (
						SELECT
							node
						FROM
							bicoloured_nodes
					)
					OR (
						extensionleft.target = bidirectional_search.targetnode
						AND extensionleft.rightsign = bidirectional_search.targetsign
					)
				)
				AND (
					bidirectional_search.leftnode <> bidirectional_search.rightnode
					OR bidirectional_search.leftsign <> bidirectional_search.rightsign
				)
		)
	)
SELECT
	sourcenode,
	targetnode
FROM
	bidirectional_search
WHERE
	leftnode = rightnode
	AND leftsign = rightsign
	AND sourcenode < targetnode
GROUP BY
	sourcenode,
	sourcesign,
	targetnode,
	targetsign
HAVING
	COUNT(DISTINCT colorid) >= 2
EXCEPT
SELECT
	source,
	target
FROM
	edges;