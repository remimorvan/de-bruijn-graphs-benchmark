-- Parametric: substitute :COLOUR_A/:COLOUR_B from bicolouration.params.
-- All nodes having both colours (abundance of each at least 1), row layout.
SELECT
	ca.node
FROM
	color_names AS a
	JOIN colors_by_line AS ca ON ca.colorid = a.idx
	JOIN colors_by_line AS cb ON cb.node = ca.node
	JOIN color_names AS b ON b.idx = cb.colorid
WHERE
	a.name = ':COLOUR_A'
	AND b.name = ':COLOUR_B'
	AND ca.abundance >= 1
	AND cb.abundance >= 1;
