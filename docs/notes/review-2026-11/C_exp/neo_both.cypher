MATCH (x:States)-[:To]->(y1:States)-[:To]->(z:States),
	(x)-[:To]->(y2:States)-[:To]->(z),
	(y1)-[:Of]->(y1u:Unitigs),
	(y2)-[:Of]->(y2u:Unitigs),
	(g:GraphInfo)
WHERE x.node <= z.node
	AND y1u.node < y2u.node
	AND SIZE(y1u.sequence) = 2 * g.k - 1
	AND SIZE(y2u.sequence) = 2 * g.k - 1
	AND x <> z AND x <> y1 AND x <> y2 AND z <> y1 AND z <> y2
RETURN x.node, z.node, y1u.node, y2u.node;
RETURN 'SEP';
MATCH (g:GraphInfo) WITH g.k AS k
MATCH (x:States)-[e1:To]->(y1:States)-[:To]->(z:States),
	(x)-[e2:To]->(y2:States)-[:To]->(z)
WHERE e1.weight = k AND e2.weight = k
	AND x.node <= z.node AND y1.node < y2.node
	AND x <> z AND x <> y1 AND x <> y2 AND z <> y1 AND z <> y2
RETURN x.node, z.node, y1.node, y2.node;
