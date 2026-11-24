WITH RECURSIVE
	twocolors (colorid, otherid) AS (
		SELECT t.id, d.id FROM color_names t, color_names d WHERE t.name = 'BS007347.1' AND d.name = 'BS010629.1'
		UNION ALL
		SELECT d.id, t.id FROM color_names t, color_names d WHERE t.name = 'BS007347.1' AND d.name = 'BS010629.1'
	),
	endpoints (node) AS MATERIALIZED (
		SELECT annotations.node
		FROM annotations, twocolors
		WHERE annotations.annotationid = (SELECT id FROM annotation_names WHERE fullname = 'Gene(gene-GU280_gp02)')
			AND EXISTS (SELECT 1 FROM colors WHERE colors.node = annotations.node AND colors.colorid = twocolors.colorid)
			AND EXISTS (SELECT 1 FROM colors WHERE colors.node = annotations.node AND colors.colorid = twocolors.otherid)
			AND twocolors.colorid < twocolors.otherid
	),
	allsigns (sign) AS (SELECT 1 UNION SELECT -1),
	search (sourcenode, sourcesign, colorid, otherid, node, sign, statelist) AS (
		SELECT endpoints.node, allsigns.sign, twocolors.colorid, twocolors.otherid, endpoints.node, allsigns.sign,
			endpoints.node || CASE allsigns.sign WHEN 1 THEN '+' ELSE '-' END
		FROM endpoints CROSS JOIN allsigns CROSS JOIN twocolors
		UNION ALL
		SELECT search.sourcenode, search.sourcesign, search.colorid, search.otherid, edges.target, edges.rightsign,
			search.statelist || ', ' || (edges.target || CASE edges.rightsign WHEN 1 THEN '+' ELSE '-' END)
		FROM search
			JOIN edges ON edges.source = search.node AND edges.leftsign = search.sign
		WHERE EXISTS (SELECT 1 FROM colors WHERE colors.node = edges.target AND colors.colorid = search.colorid)
			AND NOT EXISTS (SELECT 1 FROM colors WHERE colors.node = edges.target AND colors.colorid = search.otherid)
			AND instr(', ' || search.statelist || ', ', ', ' || (edges.target || CASE edges.rightsign WHEN 1 THEN '+' ELSE '-' END) || ', ') = 0
	),
	paths AS (
		SELECT search.sourcenode, search.sourcesign, edges.target AS targetnode, edges.rightsign AS targetsign, search.colorid,
			'[' || replace(replace(search.statelist, '+', ''), '-', '') || ', ' || edges.target || ']' AS nodelist
		FROM search
			JOIN edges ON edges.source = search.node AND edges.leftsign = search.sign
			JOIN endpoints ON endpoints.node = edges.target
		WHERE search.sourcenode < edges.target
	)
SELECT paths.sourcenode, paths.targetnode, color_names.name AS colorname, paths.nodelist
FROM paths JOIN color_names ON color_names.id = paths.colorid
WHERE EXISTS (
	SELECT 1 FROM paths AS otherpaths
	WHERE otherpaths.sourcenode = paths.sourcenode AND otherpaths.sourcesign = paths.sourcesign
		AND otherpaths.targetnode = paths.targetnode AND otherpaths.targetsign = paths.targetsign
		AND otherpaths.colorid <> paths.colorid
		AND (paths.nodelist LIKE '%,%,%' OR otherpaths.nodelist LIKE '%,%,%')
)
ORDER BY sourcenode, targetnode;
