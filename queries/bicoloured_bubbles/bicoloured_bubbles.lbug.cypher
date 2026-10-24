MATCH (src:Unitigs)<-[:Of]-(srcsgn:States)-[top:To* ACYCLIC 1..:MAXDEPTH (_, intermsgn | WHERE
		EXISTS { MATCH (intermsgn)-[:Of]->(:Unitigs)-[:HasColour]->(:Colours {name: :COLORTOP}) } AND
		NOT EXISTS { MATCH (intermsgn)-[:Of]->(:Unitigs)-[:HasColour]->(:Colours {name: :COLORDOWN}) }
	)]->(tgtsgn:States)-[:Of]->(tgt:Unitigs),
	(src)-[:HasColour]->(:Colours {name: :COLORTOP}),
	(src)-[:HasColour]->(:Colours {name: :COLORDOWN}),
	(src)-[:HasAnnotation]->(:Annotations {fullname: :REGION}),
	(tgt)-[:HasColour]->(:Colours {name: :COLORTOP}),
	(tgt)-[:HasColour]->(:Colours {name: :COLORDOWN}),
	(tgt)-[:HasAnnotation]->(:Annotations {fullname: :REGION})
WHERE src.node < tgt.node
WITH src, tgt, srcsgn, tgtsgn, collect([src.node] + properties(nodes(top), 'node') + [tgt.node]) AS toplists
MATCH (srcsgn)-[down:To* ACYCLIC 1..:MAXDEPTH (_, intermsgn | WHERE
		EXISTS { MATCH (intermsgn)-[:Of]->(:Unitigs)-[:HasColour]->(:Colours {name: :COLORDOWN}) } AND
		NOT EXISTS { MATCH (intermsgn)-[:Of]->(:Unitigs)-[:HasColour]->(:Colours {name: :COLORTOP}) }
	)]->(tgtsgn)
WITH src, tgt, srcsgn, tgtsgn, toplists, collect([src.node] + properties(nodes(down), 'node') + [tgt.node]) AS downlists
WITH src, tgt, toplists, downlists,
	ANY(l IN toplists WHERE size(l) > 2) AS toplong, ANY(l IN downlists WHERE size(l) > 2) AS downlong
UNWIND list_concat(
	list_transform(toplists, l -> {colorname: :COLORTOP, nodelist: l, otherlong: downlong}),
	list_transform(downlists, l -> {colorname: :COLORDOWN, nodelist: l, otherlong: toplong})
) AS path
WITH src, tgt, path
WHERE size(path.nodelist) > 2 OR path.otherlong
RETURN src.node AS sourcenode, tgt.node AS targetnode, path.colorname AS colorname,
	'[' + list_to_string(', ', path.nodelist) + ']' AS nodelist;
