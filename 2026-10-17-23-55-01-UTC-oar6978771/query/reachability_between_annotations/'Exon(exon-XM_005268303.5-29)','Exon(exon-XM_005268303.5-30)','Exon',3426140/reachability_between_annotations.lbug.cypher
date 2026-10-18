OPTIONAL MATCH
  (u:Unitigs)-[:HasAnnotation]->(:Annotations {fullname: 'Exon(exon-XM_005268303.5-29)'}),
  (u)-[:HasAnnotation]->(:Annotations {fullname: 'Exon(exon-XM_005268303.5-30)'})
WITH collect(SIZE(u.sequence)) AS trivial
OPTIONAL MATCH
  (su:Unitigs)<-[:Of]-(s:States)-[path:To* WSHORTEST(weight) 1..3426140 (r, n | WHERE
    NOT EXISTS {
      MATCH (n)-[:Of]->(:Unitigs)-[:HasAnnotation]->(a:Annotations)
      WHERE a.type = 'Exon'
    } OR
    EXISTS { MATCH (n)-[:Of]->(:Unitigs)-[:HasAnnotation]->(:Annotations {fullname: 'Exon(exon-XM_005268303.5-29)'}) } OR
    EXISTS { MATCH (n)-[:Of]->(:Unitigs)-[:HasAnnotation]->(:Annotations {fullname: 'Exon(exon-XM_005268303.5-30)'}) }
  )]->(t:States),
  (su)-[:HasAnnotation]->(:Annotations {fullname: 'Exon(exon-XM_005268303.5-29)'}),
  (t)-[:Of]->(:Unitigs)-[:HasAnnotation]->(:Annotations {fullname: 'Exon(exon-XM_005268303.5-30)'})
WITH trivial, collect(SIZE(su.sequence) + CAST(cost(path) AS INT64)) AS paths
UNWIND list_concat(coalesce(trivial, CAST([] AS INT64[])), coalesce(paths, CAST([] AS INT64[]))) AS length
RETURN length
ORDER BY length
LIMIT 1;
