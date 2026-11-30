OPTIONAL MATCH
  (u:Unitigs)-[:HasAnnotation]->(:Annotations {fullname: 'Exon(exon-XR_006435369.1-12)'}),
  (u)-[:HasAnnotation]->(:Annotations {fullname: 'Exon(exon-XR_006435369.1-13)'})
WITH collect(size(u.sequence)) AS trivial
OPTIONAL MATCH
  (su:Unitigs)<-[:Of]-(s:States),
  (su)-[:HasAnnotation]->(:Annotations {fullname: 'Exon(exon-XR_006435369.1-12)'}),
  (t:States)-[:Of]->(:Unitigs)-[:HasAnnotation]->(:Annotations {fullname: 'Exon(exon-XR_006435369.1-13)'}),
  path = (s) (
    ()-[:To]->(n:States)
    WHERE
      NOT EXISTS {
        (n)-[:Of]->(:Unitigs)-[:HasAnnotation]->(a:Annotations)
        WHERE a.type = 'Exon'
      } OR
      EXISTS { (n)-[:Of]->(:Unitigs)-[:HasAnnotation]->(:Annotations {fullname: 'Exon(exon-XR_006435369.1-13)'}) }
  )* ()-[:To]->(t)
WITH trivial, collect(size(su.sequence) + reduce(total = 0, e IN relationships(path) | total + e.weight)) AS paths
UNWIND trivial + paths AS length
RETURN length
ORDER BY length
LIMIT 1;
