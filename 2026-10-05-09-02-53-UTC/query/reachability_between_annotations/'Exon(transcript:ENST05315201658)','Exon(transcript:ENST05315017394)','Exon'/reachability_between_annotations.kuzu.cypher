MATCH (m:Unitigs)-[:HasAnnotation]->(a:Annotations)
WHERE starts_with(a.annotation, 'Exon')
WITH collect(DISTINCT m.node) AS blocked
MATCH (g:GraphInfo)
MATCH
  (s:Unitigs)-[path:To*]->(t:Unitigs),
  (s)-[:HasAnnotation]->(s_annot:Annotations),
  (t)-[:HasAnnotation]->(t_annot:Annotations)
WHERE
  s_annot.annotation = 'Exon(transcript:ENST05315201658)' AND
  t_annot.annotation = 'Exon(transcript:ENST05315017394)' AND
  NONE(n IN nodes(path) WHERE list_contains(blocked, n.node))
WITH
  s,
  t,
  g.k AS k,
  nodes(path) AS inner,
  list_transform(rels(path), e ->[e.leftsign, e.rightsign]) AS edgesigns
WHERE
  ALL(
    i IN range(1, size(edgesigns) - 1)
    WHERE edgesigns[i][2] = edgesigns[i + 1][1]
  )
RETURN
  size(s.sequence) +
  size(t.sequence) +
  list_sum(list_transform(inner, n ->size(n.sequence))) -
  size(edgesigns) * (k - 1) AS length
ORDER BY length
LIMIT 1;