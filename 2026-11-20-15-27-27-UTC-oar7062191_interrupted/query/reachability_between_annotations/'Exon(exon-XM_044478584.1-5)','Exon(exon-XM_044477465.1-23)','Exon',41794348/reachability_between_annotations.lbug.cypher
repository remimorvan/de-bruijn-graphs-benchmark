OPTIONAL MATCH
  (u:Unitigs)-[:HasAnnotation]->(:Annotations {fullname: 'Exon(exon-XM_044478584.1-5)'}),
  (u)-[:HasAnnotation]->(:Annotations {fullname: 'Exon(exon-XM_044477465.1-23)'})
WITH collect(SIZE(u.sequence)) AS trivial
OPTIONAL MATCH
  (su:Unitigs)<-[:Of]-(s:States)-[path:To* WSHORTEST(weight) 1..41794348 (r, n | WHERE
    NOT EXISTS {
      MATCH (n)-[:Of]->(:Unitigs)-[:HasAnnotation]->(a:Annotations)
      WHERE a.type = 'Exon'
    } OR
    EXISTS { MATCH (n)-[:Of]->(:Unitigs)-[:HasAnnotation]->(:Annotations {fullname: 'Exon(exon-XM_044478584.1-5)'}) } OR
    EXISTS { MATCH (n)-[:Of]->(:Unitigs)-[:HasAnnotation]->(:Annotations {fullname: 'Exon(exon-XM_044477465.1-23)'}) }
  )]->(t:States),
  (su)-[:HasAnnotation]->(:Annotations {fullname: 'Exon(exon-XM_044478584.1-5)'}),
  (t)-[:Of]->(:Unitigs)-[:HasAnnotation]->(:Annotations {fullname: 'Exon(exon-XM_044477465.1-23)'})
WITH trivial, collect(SIZE(su.sequence) + CAST(cost(path) AS INT64)) AS paths
UNWIND list_concat(trivial, paths) AS length
RETURN length
ORDER BY length
LIMIT 1;
