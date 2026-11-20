CALL var_length_extend_max_depth=400;
MATCH (src:Unitigs)-[:HasColour]->(:Colours {name: 'BS007347.1'}),
	(src)-[:HasColour]->(:Colours {name: 'BS010629.1'}),
	(src)-[:HasAnnotation]->(:Annotations {fullname: 'Gene(gene-GU280_gp02)'}),
	(src)<-[:Of]-(srcsgn:States)
WITH src, srcsgn
MATCH (srcsgn)-[top:To* ACYCLIC 1..400 (r, _ | WHERE r.weight > 40)]->(tgtsgn:States)
RETURN count(*);
