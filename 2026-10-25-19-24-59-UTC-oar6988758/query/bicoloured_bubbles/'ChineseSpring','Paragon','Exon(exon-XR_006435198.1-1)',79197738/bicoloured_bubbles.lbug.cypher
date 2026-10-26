MATCH (src:Unitigs)<-[:Of]-(srcsgn:States)-[top:To* ACYCLIC 1..79197738 (_, intermsgn | WHERE
		EXISTS { MATCH (intermsgn)-[:Of]->(:Unitigs)-[:HasColour]->(:Colours {name: 'ChineseSpring'}) } AND
		NOT EXISTS { MATCH (intermsgn)-[:Of]->(:Unitigs)-[:HasColour]->(:Colours {name: 'Paragon'}) }
	)]->(tgtsgn:States)-[:Of]->(tgt:Unitigs),
	(src)-[:HasColour]->(:Colours {name: 'ChineseSpring'}),
	(src)-[:HasColour]->(:Colours {name: 'Paragon'}),
	(src)-[:HasAnnotation]->(:Annotations {fullname: 'Exon(exon-XR_006435198.1-1)'}),
	(tgt)-[:HasColour]->(:Colours {name: 'ChineseSpring'}),
	(tgt)-[:HasColour]->(:Colours {name: 'Paragon'}),
	(tgt)-[:HasAnnotation]->(:Annotations {fullname: 'Exon(exon-XR_006435198.1-1)'})
WHERE src.node < tgt.node
WITH src, tgt, srcsgn, tgtsgn, collect([src.node] + properties(nodes(top), 'node') + [tgt.node]) AS toplists
MATCH (srcsgn)-[down:To* ACYCLIC 1..79197738 (_, intermsgn | WHERE
		EXISTS { MATCH (intermsgn)-[:Of]->(:Unitigs)-[:HasColour]->(:Colours {name: 'Paragon'}) } AND
		NOT EXISTS { MATCH (intermsgn)-[:Of]->(:Unitigs)-[:HasColour]->(:Colours {name: 'ChineseSpring'}) }
	)]->(tgtsgn)
WITH src, tgt, srcsgn, tgtsgn, toplists, collect([src.node] + properties(nodes(down), 'node') + [tgt.node]) AS downlists
WITH src, tgt, toplists, downlists,
	ANY(l IN toplists WHERE size(l) > 2) AS toplong, ANY(l IN downlists WHERE size(l) > 2) AS downlong
UNWIND list_concat(
	list_transform(toplists, l -> {colorname: 'ChineseSpring', nodelist: l, otherlong: downlong}),
	list_transform(downlists, l -> {colorname: 'Paragon', nodelist: l, otherlong: toplong})
) AS path
WITH src, tgt, path
WHERE size(path.nodelist) > 2 OR path.otherlong
RETURN src.node AS sourcenode, tgt.node AS targetnode, path.colorname AS colorname,
	'[' + list_to_string(', ', path.nodelist) + ']' AS nodelist;
