OPTIONAL MATCH
  (u:Unitigs)-[:HasAnnotation]->(:Annotations {fullname: :LEFT}),
  (u)-[:HasAnnotation]->(:Annotations {fullname: :RIGHT})
WITH collect(SIZE(u.sequence)) AS trivial
OPTIONAL MATCH
  (:Annotations {fullname: :RIGHT})<-[path:HasAnnotation|Of|To* WSHORTEST(weight) 3..:MAXDEPTH (r, n | WHERE
    NOT EXISTS {
      MATCH (n)-[:Of]->(:Unitigs)-[:HasAnnotation]->(a:Annotations)
      WHERE a.type = :BLOCK
    } OR
    EXISTS { MATCH (n)-[:Of]->(:Unitigs)-[:HasAnnotation]->(:Annotations {fullname: :LEFT}) } OR
    EXISTS { MATCH (n)-[:Of]->(:Unitigs)-[:HasAnnotation]->(:Annotations {fullname: :RIGHT}) }
  )]-(s:States)-[:Of]->(su:Unitigs)-[:HasAnnotation]->(:Annotations {fullname: :LEFT})
WITH trivial, collect(SIZE(su.sequence) + CAST(cost(path) AS INT64)) AS paths
UNWIND list_concat(trivial, paths) AS length
RETURN length
ORDER BY length
LIMIT 1;
