PROFILE MATCH (g:GraphInfo) WITH g.k AS k
MATCH (x:States)-[e1:To]->(y1:States)
WHERE e1.weight = k
WITH x, y1, k
MATCH (x)-[e2:To]->(y2:States)
WHERE e2.weight = k AND y1.node < y2.node
WITH x, y1, y2
MATCH (y1)-[:To]->(z:States)<-[:To]-(y2)
WHERE x.node <= z.node AND x <> z AND x <> y1 AND x <> y2 AND z <> y1 AND z <> y2
RETURN count(*);
