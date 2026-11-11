MATCH (src:Unitigs)<-[:Of]-(srcsgn:States)-[top:To* ACYCLIC 1..7564054 (_, intermsgn | WHERE
		EXISTS { MATCH (intermsgn)-[:Of]->(:Unitigs)-[:HasColour]->(:Colours {name: 'GRCh38'}) } AND
		NOT EXISTS { MATCH (intermsgn)-[:Of]->(:Unitigs)-[:HasColour]->(:Colours {name: 'HG002_mat'}) }
	)]->(tgtsgn:States)-[:Of]->(tgt:Unitigs),
	(src)-[:HasColour]->(:Colours {name: 'GRCh38'}),
	(src)-[:HasColour]->(:Colours {name: 'HG002_mat'}),
	(src)-[:HasAnnotation]->(:Annotations {fullname: 'Exon(exon-NM_001013355.2-2)'}),
	(tgt)-[:HasColour]->(:Colours {name: 'GRCh38'}),
	(tgt)-[:HasColour]->(:Colours {name: 'HG002_mat'}),
	(tgt)-[:HasAnnotation]->(:Annotations {fullname: 'Exon(exon-NM_001013355.2-2)'})
WHERE src.node < tgt.node
WITH src, tgt, srcsgn, tgtsgn, collect([src.node] + properties(nodes(top), 'node') + [tgt.node]) AS toplists
MATCH (srcsgn)-[down:To* ACYCLIC 1..7564054 (_, intermsgn | WHERE
		EXISTS { MATCH (intermsgn)-[:Of]->(:Unitigs)-[:HasColour]->(:Colours {name: 'HG002_mat'}) } AND
		NOT EXISTS { MATCH (intermsgn)-[:Of]->(:Unitigs)-[:HasColour]->(:Colours {name: 'GRCh38'}) }
	)]->(tgtsgn)
WITH src, tgt, srcsgn, tgtsgn, toplists, collect([src.node] + properties(nodes(down), 'node') + [tgt.node]) AS downlists
WITH src, tgt, toplists, downlists,
	ANY(l IN toplists WHERE size(l) > 2) AS toplong, ANY(l IN downlists WHERE size(l) > 2) AS downlong
UNWIND list_concat(
	list_transform(toplists, l -> {colorname: 'GRCh38', nodelist: l, otherlong: downlong}),
	list_transform(downlists, l -> {colorname: 'HG002_mat', nodelist: l, otherlong: toplong})
) AS path
WITH src, tgt, path
WHERE size(path.nodelist) > 2 OR path.otherlong
RETURN src.node AS sourcenode, tgt.node AS targetnode, path.colorname AS colorname,
	'[' + list_to_string(', ', path.nodelist) + ']' AS nodelist;
