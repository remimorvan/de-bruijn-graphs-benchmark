MATCH (s:Vertex {id: 0})-[:Edge* SHORTEST 1..252]->(t:Vertex) RETURN count(DISTINCT t) AS reached;
