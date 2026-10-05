MATCH (m:Unitigs)-[:HasAnnotation]->(a:Annotations)
WHERE a.annotation STARTS WITH 'Exon'
WITH collect(DISTINCT m.node) AS blocked
MATCH (g:GraphInfo)
MATCH
  path = (s:Unitigs)-[:To*]->(t:Unitigs),
  (s)-[:HasAnnotation]->(s_annot:Annotations),
  (t)-[:HasAnnotation]->(t_annot:Annotations)
WHERE
  s_annot.annotation = 'Exon(transcript:ENST05315201609)' AND
  t_annot.annotation = 'Exon(transcript:ENST05315019379)' AND
  NONE(n IN nodes(path)[1..-1] WHERE n.node IN blocked)
WITH s, t, g.k AS k, nodes(path)[1..-1] AS inner, relationships(path) AS edges
WHERE
  ALL(
    i IN range(0, size(edges) - 2)
    WHERE edges[i].rightsign = edges[i + 1].leftsign
  )
RETURN
  size(s.sequence) +
  size(t.sequence) +
  reduce(total = 0, n IN inner | total + size(n.sequence)) -
  size(edges) * (k - 1) AS length
ORDER BY length
LIMIT 1;