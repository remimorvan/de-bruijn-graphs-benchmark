OPTIONAL MATCH
  (u:Unitigs)-[:HasAnnotation]->(:Annotations {fullname: :LEFT}),
  (u)-[:HasAnnotation]->(:Annotations {fullname: :RIGHT})
WITH collect(size(u.sequence)) AS trivial
OPTIONAL MATCH
  (su:Unitigs)<-[:Of]-(s:States),
  (su)-[:HasAnnotation]->(:Annotations {fullname: :LEFT}),
  (t:States)-[:Of]->(:Unitigs)-[:HasAnnotation]->(:Annotations {fullname: :RIGHT}),
  path = (s) (
    ()-[:To]->(n:States)
    WHERE
      NOT EXISTS {
        (n)-[:Of]->(:Unitigs)-[:HasAnnotation]->(a:Annotations)
        WHERE a.type = :BLOCK
      } OR
      EXISTS { (n)-[:Of]->(:Unitigs)-[:HasAnnotation]->(:Annotations {fullname: :RIGHT}) }
  )* ()-[:To]->(t)
WITH trivial, collect(size(su.sequence) + reduce(total = 0, e IN relationships(path) | total + e.weight)) AS paths
UNWIND trivial + paths AS length
RETURN length
ORDER BY length
LIMIT 1;
