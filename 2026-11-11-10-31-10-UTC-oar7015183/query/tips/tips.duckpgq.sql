SELECT source
FROM GRAPH_TABLE (dbg MATCH (a:State)-[e0:Step]->(b:State)
                  COLUMNS (a.node AS source, b.node AS target)) adjacent
GROUP BY source
HAVING count(target) = 1;
