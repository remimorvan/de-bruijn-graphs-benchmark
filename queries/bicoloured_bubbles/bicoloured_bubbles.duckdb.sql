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
	-- Computes bidirected paths (using a bidirectional BFS):
	-- (source, _) ->* (leftnode, leftsign) 
	-- (rightnode, rightsign) ->* (target, _)
	-- where source and target have both colors, and other nodes in the path
	-- have color `colorid` but not the other color.
	bidirectional_search (
		source,
		target,
		colorid,
		leftnode,
		leftsign,
		rightnode,
		rightsign,
		lastextension -- 0 if last extension was on the left, 1 if on the right
	) AS (
		SELECT
			bn1.node,
			bn2.node,
			alltwocolors.colorid,
			bn1.node,
			s1.sign,
			bn2.node,
			s2.sign,
			1
		FROM
			bicoloured_nodes AS bn1
			JOIN bicoloured_nodes AS bn2 ON bn1.node <> bn2.node
			CROSS JOIN (
				SELECT
					:COLORTOP AS colorid
				UNION
				SELECT
					:COLORDOWN
			) AS alltwocolors
			CROSS JOIN allsigns AS s1
			CROSS JOIN allsigns AS s2
		UNION ALL
		(
			-- Extend on the right if last extension was on the left
			-- and left- (node, sign) and right- (node, sign) are distinct.
			SELECT
				bidirectional_search.source,
				bidirectional_search.target,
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
			WHERE
				bidirectional_search.lastextension = 0
				AND (
					extensionright.source NOT IN (
						SELECT
							node
						FROM
							bicoloured_nodes
					)
					OR extensionright.source = bidirectional_search.source
				)
				AND (
					bidirectional_search.leftnode <> bidirectional_search.rightnode
					OR bidirectional_search.leftsign <> bidirectional_search.rightsign
				)
			UNION ALL
			-- Extend on the left if last extension was on the right
			-- and left- (node, sign) and right- (node, sign) are distinct.
			SELECT
				bidirectional_search.source,
				bidirectional_search.target,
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
			WHERE
				bidirectional_search.lastextension = 1
				AND (
					extensionleft.target NOT IN (
						SELECT
							node
						FROM
							bicoloured_nodes
					)
					OR extensionleft.target = bidirectional_search.target
				)
				AND (
					bidirectional_search.leftnode <> bidirectional_search.rightnode
					OR bidirectional_search.leftsign <> bidirectional_search.rightsign
				)
		)
	)
SELECT
	source,
	target
FROM
	bidirectional_search
WHERE
	leftnode = rightnode
	AND leftsign = rightsign
GROUP BY
	source,
	target
HAVING
	COUNT(colorid) >= 2;