-- Parametric: substitute :COLOUR_A/:COLOUR_B from bicolouration.params.
-- All nodes having both colours (abundance of each at least 1), array layout.
-- colors_array is a JSON array: colour idx is at the 0-based path '$[idx-1]'.
SELECT
	colors.node
FROM
	colors,
	color_names AS a,
	color_names AS b
WHERE
	a.name = ':COLOUR_A'
	AND b.name = ':COLOUR_B'
	AND colors.colors_array ->> ('$[' || (a.idx - 1) || ']') >= 1
	AND colors.colors_array ->> ('$[' || (b.idx - 1) || ']') >= 1;
