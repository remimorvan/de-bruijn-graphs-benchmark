OPTIONAL MATCH
  (u:Unitigs)-[:HasAnnotation]->(:Annotations {fullname: 'Exon(exon-XM_045124797.1-9)'}),
  (u)-[:HasAnnotation]->(:Annotations {fullname: 'Exon(exon-XM_045115616.1-14)'})
WITH collect(size(u.sequence)) AS trivial
OPTIONAL MATCH
  (su:Unitigs)<-[:Of]-(s:States),
  (su)-[:HasAnnotation]->(:Annotations {fullname: 'Exon(exon-XM_045124797.1-9)'}),
  (t:States)-[:Of]->(:Unitigs)-[:HasAnnotation]->(:Annotations {fullname: 'Exon(exon-XM_045115616.1-14)'}),
  path = (s) (
    ()-[:To]->(n:States)
    WHERE
      NOT EXISTS {
        (n)-[:Of]->(:Unitigs)-[:HasAnnotation]->(a:Annotations)
        WHERE a.type = 'Exon'
      } OR
      EXISTS { (n)-[:Of]->(:Unitigs)-[:HasAnnotation]->(:Annotations {fullname: 'Exon(exon-XM_045115616.1-14)'}) }
  )* ()-[:To]->(t)
WITH trivial, collect(size(su.sequence) + reduce(total = 0, e IN relationships(path) | total + e.weight)) AS paths
UNWIND trivial + paths AS length
RETURN length
ORDER BY length
LIMIT 1;
