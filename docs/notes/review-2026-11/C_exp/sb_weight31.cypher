MATCH (x:States)-[e1:To]->(y1:States)-[:To]->(z:States),
	(x)-[e2:To]->(y2:States)-[:To]->(z)
WHERE e1.weight = 31 AND e2.weight = 31
	AND x.node <= z.node AND y1.node < y2.node
	AND x <> z AND x <> y1 AND x <> y2 AND z <> y1 AND z <> y2
RETURN x.node, z.node, y1.node, y2.node;
