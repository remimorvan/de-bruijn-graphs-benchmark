CALL var_length_extend_max_depth=40;
MATCH (src:Unitigs)-[:HasColour]->(:Colours {name: 'BS007347.1'}),
	(src)-[:HasColour]->(:Colours {name: 'BS010629.1'}),
	(src)-[:HasAnnotation]->(:Annotations {fullname: 'Gene(gene-GU280_gp02)'}),
	(src)<-[:Of]-(srcsgn:States)
WITH src, srcsgn
MATCH (srcsgn)-[top:To* ACYCLIC 1..40 (_, intermsgn | WHERE
		EXISTS { MATCH (intermsgn)-[:Of]->(:Unitigs)-[:HasColour]->(:Colours {name: 'BS007347.1'}) } AND
		NOT EXISTS { MATCH (intermsgn)-[:Of]->(:Unitigs)-[:HasColour]->(:Colours {name: 'BS010629.1'}) }
	)]->(tgtsgn:States)
RETURN count(*);
