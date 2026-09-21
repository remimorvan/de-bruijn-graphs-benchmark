-- Parametric: substitute :COLOUR_A/:COLOUR_B from bicolouration.params.
-- All nodes having both colours (nonzero abundance of each), row layout.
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
	AND ca.abundance <> 0
	AND cb.abundance <> 0;
