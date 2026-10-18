OPTIONAL MATCH
  (u:Unitigs)-[:HasAnnotation]->(:Annotations {fullname: 'Exon(exon-XM_005268303.5-29)'}),
  (u)-[:HasAnnotation]->(:Annotations {fullname: 'Exon(exon-XM_005268303.5-30)'})
WITH collect(size(u.sequence)) AS trivial
MATCH (state:States)
WITH trivial, max(state.id) + 1 AS source, max(state.id) + 2 AS sink
CALL (source, sink) {
  MATCH (a:States)-[e:To]->(n:States)
  WHERE
    NOT EXISTS {
      (n)-[:Of]->(:Unitigs)-[:HasAnnotation]->(b:Annotations)
      WHERE b.type = 'Exon'
    } OR
    EXISTS { (n)-[:Of]->(:Unitigs)-[:HasAnnotation]->(:Annotations {fullname: 'Exon(exon-XM_005268303.5-30)'}) }
  RETURN a.id AS tail, n.id AS head, e.weight AS weight
  UNION ALL
  MATCH (su:Unitigs)<-[:Of]-(s:States), (su)-[:HasAnnotation]->(:Annotations {fullname: 'Exon(exon-XM_005268303.5-29)'})
  RETURN source AS tail, s.id AS head, size(su.sequence) AS weight
  UNION ALL
  MATCH (t:States)-[:Of]->(:Unitigs)-[:HasAnnotation]->(:Annotations {fullname: 'Exon(exon-XM_005268303.5-30)'})
  RETURN t.id AS tail, sink AS head, 0 AS weight
  UNION ALL
  UNWIND [source, sink] AS tail
  RETURN tail, null AS head, 0 AS weight
}
WITH trivial, source, sink,
  gds.graph.project('reachability_between_annotations', tail, head, {relationshipProperties: {weight: weight}})
    AS projection
OPTIONAL CALL gds.shortestPath.dijkstra.stream('reachability_between_annotations', {
  sourceNode: source, targetNode: sink, relationshipWeightProperty: 'weight'
})
YIELD totalCost
WITH trivial, collect(toInteger(totalCost)) AS paths
CALL gds.graph.drop('reachability_between_annotations') YIELD graphName
UNWIND trivial + paths AS length
RETURN length
ORDER BY length
LIMIT 1;
