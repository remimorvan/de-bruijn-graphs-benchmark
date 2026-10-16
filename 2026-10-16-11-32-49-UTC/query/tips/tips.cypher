MATCH (x:Unitigs)<-[:Of]-(:States)-[:To]->(:States)
WITH x, COUNT(*) AS degree
WHERE degree = 1
RETURN x.node;