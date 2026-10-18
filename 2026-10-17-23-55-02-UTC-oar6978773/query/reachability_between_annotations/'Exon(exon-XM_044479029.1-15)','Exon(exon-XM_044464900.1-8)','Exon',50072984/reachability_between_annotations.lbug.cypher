OPTIONAL MATCH
  (u:Unitigs)-[:HasAnnotation]->(:Annotations {fullname: 'Exon(exon-XM_044479029.1-15)'}),
  (u)-[:HasAnnotation]->(:Annotations {fullname: 'Exon(exon-XM_044464900.1-8)'})
WITH collect(SIZE(u.sequence)) AS trivial
OPTIONAL MATCH
  (su:Unitigs)<-[:Of]-(s:States)-[path:To* WSHORTEST(weight) 1..50072984 (r, n | WHERE
    NOT EXISTS {
      MATCH (n)-[:Of]->(:Unitigs)-[:HasAnnotation]->(a:Annotations)
      WHERE a.type = 'Exon'
    } OR
    EXISTS { MATCH (n)-[:Of]->(:Unitigs)-[:HasAnnotation]->(:Annotations {fullname: 'Exon(exon-XM_044479029.1-15)'}) } OR
    EXISTS { MATCH (n)-[:Of]->(:Unitigs)-[:HasAnnotation]->(:Annotations {fullname: 'Exon(exon-XM_044464900.1-8)'}) }
  )]->(t:States),
  (su)-[:HasAnnotation]->(:Annotations {fullname: 'Exon(exon-XM_044479029.1-15)'}),
  (t)-[:Of]->(:Unitigs)-[:HasAnnotation]->(:Annotations {fullname: 'Exon(exon-XM_044464900.1-8)'})
WITH trivial, collect(SIZE(su.sequence) + CAST(cost(path) AS INT64)) AS paths
UNWIND list_concat(coalesce(trivial, CAST([] AS INT64[])), coalesce(paths, CAST([] AS INT64[]))) AS length
RETURN length
ORDER BY length
LIMIT 1;
