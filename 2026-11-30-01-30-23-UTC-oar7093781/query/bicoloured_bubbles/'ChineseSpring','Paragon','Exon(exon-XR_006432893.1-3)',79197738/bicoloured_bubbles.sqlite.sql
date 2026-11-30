-- Parameters: 'ChineseSpring', 'Paragon', 'Exon(exon-XR_006432893.1-3)'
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
	-- Nodes having both colours 'ChineseSpring' and 'Paragon' and tagged with 'Exon(exon-XR_006432893.1-3)'
	endpoints (node) AS (
		SELECT
			bicoloured_nodes.node
		FROM
			bicoloured_nodes
			JOIN annotations ON annotations.node = bicoloured_nodes.node
		WHERE
			annotations.annotationid = (
				SELECT
					id
				FROM
					annotation_names
				WHERE
					fullname = 'Exon(exon-XR_006432893.1-3)'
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
	-- Bidirected paths (sourcenode, sourcesign) ->* (node, sign) without a repeated state,
	-- whose nodes after the source have colour `colorid` but not the other colour.
	-- statelist: its states as text 's+, n1-, …'
	search (sourcenode, sourcesign, colorid, node, sign, statelist) AS (
		SELECT
			endpoints.node,
			allsigns.sign,
			alltwocolors.id,
			endpoints.node,
			allsigns.sign,
			endpoints.node || CASE allsigns.sign WHEN 1 THEN '+' ELSE '-' END
		FROM
			endpoints
			CROSS JOIN allsigns
			CROSS JOIN alltwocolors
		UNION ALL
		SELECT
			search.sourcenode,
			search.sourcesign,
			search.colorid,
			edges.target,
			edges.rightsign,
			search.statelist || ', ' || (edges.target || CASE edges.rightsign WHEN 1 THEN '+' ELSE '-' END)
		FROM
			search
			JOIN edges ON edges.source = search.node
			AND edges.leftsign = search.sign
			JOIN filtered_colors ON filtered_colors.node = edges.target
			AND filtered_colors.colorid = search.colorid
		WHERE
			edges.target NOT IN (
				SELECT
					node
				FROM
					bicoloured_nodes
			)
			AND instr(', ' || search.statelist || ', ', ', ' || (edges.target || CASE edges.rightsign WHEN 1 THEN '+' ELSE '-' END) || ', ') = 0
	),
	-- Paths from an endpoint to a larger endpoint, of either colour if they are an edge
	paths AS (
		SELECT
			search.sourcenode,
			search.sourcesign,
			edges.target AS targetnode,
			edges.rightsign AS targetsign,
			search.colorid,
			'[' || replace(replace(search.statelist, '+', ''), '-', '') || ', ' || edges.target || ']' AS nodelist
		FROM
			search
			JOIN edges ON edges.source = search.node
			AND edges.leftsign = search.sign
			JOIN endpoints ON endpoints.node = edges.target
		WHERE
			search.sourcenode < edges.target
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
	EXISTS (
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
				paths.nodelist LIKE '%,%,%'
				OR otherpaths.nodelist LIKE '%,%,%'
			)
	)
ORDER BY
	sourcenode,
	targetnode;
