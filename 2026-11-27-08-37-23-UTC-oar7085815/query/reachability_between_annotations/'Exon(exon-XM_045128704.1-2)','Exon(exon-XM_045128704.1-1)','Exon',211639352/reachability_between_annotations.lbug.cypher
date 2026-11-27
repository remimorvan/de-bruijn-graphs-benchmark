OPTIONAL MATCH
  (u:Unitigs)-[:HasAnnotation]->(:Annotations {fullname: 'Exon(exon-XM_045128704.1-2)'}),
  (u)-[:HasAnnotation]->(:Annotations {fullname: 'Exon(exon-XM_045128704.1-1)'})
WITH collect(SIZE(u.sequence)) AS trivial
OPTIONAL MATCH
  (su:Unitigs)<-[:Of]-(s:States)-[path:To* WSHORTEST(weight) 1..211639352 (r, n | WHERE
    NOT EXISTS {
      MATCH (n)-[:Of]->(:Unitigs)-[:HasAnnotation]->(a:Annotations)
      WHERE a.type = 'Exon'
    } OR
    EXISTS { MATCH (n)-[:Of]->(:Unitigs)-[:HasAnnotation]->(:Annotations {fullname: 'Exon(exon-XM_045128704.1-2)'}) } OR
    EXISTS { MATCH (n)-[:Of]->(:Unitigs)-[:HasAnnotation]->(:Annotations {fullname: 'Exon(exon-XM_045128704.1-1)'}) }
  )]->(t:States),
  (su)-[:HasAnnotation]->(:Annotations {fullname: 'Exon(exon-XM_045128704.1-2)'}),
  (t)-[:Of]->(:Unitigs)-[:HasAnnotation]->(:Annotations {fullname: 'Exon(exon-XM_045128704.1-1)'})
WITH trivial, collect(SIZE(su.sequence) + CAST(cost(path) AS INT64)) AS paths
UNWIND list_concat(trivial, paths) AS length
RETURN length
ORDER BY length
LIMIT 1;
