MATCH (x:Unitigs)-->(y:Unitigs)
WITH x, COUNT(y.name) AS degree
WHERE degree = 1
RETURN x.name;