PROFILE MATCH (x:Unitigs)<-[:Of]-(:States)-[:To]->(:States)
WITH x, COUNT(*) AS degree
WHERE degree = 1
RETURN count(x.node);
PROFILE MATCH (x:Unitigs)<-[:Of]-(s:States)
WITH x, sum(COUNT { (s)-[:To]->() }) AS degree
WHERE degree = 1
RETURN count(x.node);
PROFILE MATCH (s:States)
WITH s.node AS n, sum(COUNT { (s)-[:To]->() }) AS degree
WHERE degree = 1
RETURN count(n);
