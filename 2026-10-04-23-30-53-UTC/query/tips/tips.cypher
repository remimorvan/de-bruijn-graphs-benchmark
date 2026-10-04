MATCH (x:Unitigs)-->(y:Unitigs)
WITH x, COUNT(y.node) AS degree
WHERE degree = 1
RETURN x.node;