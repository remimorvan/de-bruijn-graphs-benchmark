SELECT
	nodes.node
FROM
	nodes
	LEFT JOIN edges ON edges.source = nodes.node
GROUP BY
	nodes.node
HAVING
	COUNT(edges.target) = 1;
