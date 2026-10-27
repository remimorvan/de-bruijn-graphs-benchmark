MATCH (s:Vertex {id: 0})-[:Edge* SHORTEST 1..16380]->(t:Vertex) RETURN count(DISTINCT t) AS reached;
