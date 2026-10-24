MATCH (src:Unitigs)<-[:Of]-(srcsgn:States)-[top:To* ACYCLIC 1..:MAXDEPTH (_, intermsgn | WHERE
		EXISTS { MATCH (intermsgn)-[:Of]->(:Unitigs)-[:HasColour]->(:Colours {name: :COLORTOP}) } AND
		NOT EXISTS { MATCH (intermsgn)-[:Of]->(:Unitigs)-[:HasColour]->(:Colours {name: :COLORDOWN}) }
	)]->(tgtsgn:States)-[:Of]->(tgt:Unitigs),
	(src)-[:HasColour]->(:Colours {name: :COLORTOP}),
	(src)-[:HasColour]->(:Colours {name: :COLORDOWN}),
	(tgt)-[:HasColour]->(:Colours {name: :COLORTOP}),
	(tgt)-[:HasColour]->(:Colours {name: :COLORDOWN})
WHERE src.node < tgt.node
WITH src, tgt, srcsgn, tgtsgn, collect([src.node] + properties(nodes(top), 'node') + [tgt.node]) AS toplists
MATCH (srcsgn)-[down:To* ACYCLIC 1..:MAXDEPTH (_, intermsgn | WHERE
		EXISTS { MATCH (intermsgn)-[:Of]->(:Unitigs)-[:HasColour]->(:Colours {name: :COLORDOWN}) } AND
		NOT EXISTS { MATCH (intermsgn)-[:Of]->(:Unitigs)-[:HasColour]->(:Colours {name: :COLORTOP}) }
	)]->(tgtsgn)
WITH src, tgt, srcsgn, tgtsgn, toplists, collect([src.node] + properties(nodes(down), 'node') + [tgt.node]) AS downlists
UNWIND list_concat(
	list_transform(toplists, l -> {colorname: :COLORTOP, nodelist: l, other: downlists}),
	list_transform(downlists, l -> {colorname: :COLORDOWN, nodelist: l, other: toplists})
) AS path
WITH src, tgt, path
WHERE size(path.nodelist) > 2 OR ANY(o IN path.other WHERE size(o) > 2)
RETURN src.node AS sourcenode, tgt.node AS targetnode, path.colorname AS colorname,
	'[' + list_to_string(', ', path.nodelist) + ']' AS nodelist;
