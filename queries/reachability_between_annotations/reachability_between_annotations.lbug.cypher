OPTIONAL MATCH
  (u:Unitigs)-[:HasAnnotation]->(:Annotations {fullname: :LEFT}),
  (u)-[:HasAnnotation]->(:Annotations {fullname: :RIGHT})
WITH collect(SIZE(u.sequence)) AS trivial
OPTIONAL MATCH
  (su:Unitigs)<-[:Of]-(s:States)-[path:To* WSHORTEST(weight) 1..:MAXDEPTH (r, n | WHERE
    NOT EXISTS {
      MATCH (n)-[:Of]->(:Unitigs)-[:HasAnnotation]->(a:Annotations)
      WHERE a.type = :BLOCK
    } OR
    EXISTS { MATCH (n)-[:Of]->(:Unitigs)-[:HasAnnotation]->(:Annotations {fullname: :LEFT}) } OR
    EXISTS { MATCH (n)-[:Of]->(:Unitigs)-[:HasAnnotation]->(:Annotations {fullname: :RIGHT}) }
  )]->(t:States),
  (su)-[:HasAnnotation]->(:Annotations {fullname: :LEFT}),
  (t)-[:Of]->(:Unitigs)-[:HasAnnotation]->(:Annotations {fullname: :RIGHT})
WITH trivial, collect(SIZE(su.sequence) + CAST(cost(path) AS INT64)) AS paths
UNWIND list_concat(coalesce(trivial, CAST([] AS INT64[])), coalesce(paths, CAST([] AS INT64[]))) AS length
RETURN length
ORDER BY length
LIMIT 1;
