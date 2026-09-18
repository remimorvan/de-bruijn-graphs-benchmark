-- out-degree of every node
CREATE VIEW degrees_total AS
SELECT
	nodes.node,
	COUNT(edges.target) AS total
FROM
	nodes
	LEFT JOIN edges ON edges.source = nodes.node
GROUP BY
	nodes.node;

-- number of out-neighbours of `node` having colour `colorid` (nonzero degrees only)
CREATE VIEW degrees_color AS
SELECT
	edges.source AS node,
	colors_by_line.colorid,
	COUNT(*) AS degree
FROM
	edges
	JOIN colors_by_line ON colors_by_line.node = edges.target
GROUP BY
	edges.source,
	colors_by_line.colorid;
