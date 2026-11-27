MATCH (src:Unitigs)<-[:Of]-(srcsgn:States)-[top:To* ACYCLIC 1..211639352 (_, intermsgn | WHERE
		EXISTS { MATCH (intermsgn)-[:Of]->(u:Unitigs), (cin:Colours {name: 'FT262'}), (cout:Colours {name: 'MorexV3'})
			WHERE list_contains(u.colours, cin.id) AND NOT list_contains(u.colours, cout.id) }
	)]->(tgtsgn:States)-[:Of]->(tgt:Unitigs),
	(ctop:Colours {name: 'FT262'}),
	(cdown:Colours {name: 'MorexV3'}),
	(src)-[:HasAnnotation]->(:Annotations {fullname: 'Exon(exon-XR_006631023.1-4)'}),
	(tgt)-[:HasAnnotation]->(:Annotations {fullname: 'Exon(exon-XR_006631023.1-4)'})
WHERE src.node < tgt.node
	AND list_contains(src.colours, ctop.id) AND list_contains(src.colours, cdown.id)
	AND list_contains(tgt.colours, ctop.id) AND list_contains(tgt.colours, cdown.id)
WITH src, tgt, srcsgn, tgtsgn, collect([src.node] + properties(nodes(top), 'node') + [tgt.node]) AS toplists
MATCH (srcsgn)-[down:To* ACYCLIC 1..211639352 (_, intermsgn | WHERE
		EXISTS { MATCH (intermsgn)-[:Of]->(u:Unitigs), (cin:Colours {name: 'MorexV3'}), (cout:Colours {name: 'FT262'})
			WHERE list_contains(u.colours, cin.id) AND NOT list_contains(u.colours, cout.id) }
	)]->(tgtsgn)
WITH src, tgt, srcsgn, tgtsgn, toplists, collect([src.node] + properties(nodes(down), 'node') + [tgt.node]) AS downlists
WITH src, tgt, toplists, downlists,
	ANY(l IN toplists WHERE size(l) > 2) AS toplong, ANY(l IN downlists WHERE size(l) > 2) AS downlong
UNWIND list_concat(
	list_transform(toplists, l -> {colorname: 'FT262', nodelist: l, otherlong: downlong}),
	list_transform(downlists, l -> {colorname: 'MorexV3', nodelist: l, otherlong: toplong})
) AS path
WITH src, tgt, path
WHERE size(path.nodelist) > 2 OR path.otherlong
RETURN src.node AS sourcenode, tgt.node AS targetnode, path.colorname AS colorname,
	'[' + list_to_string(', ', path.nodelist) + ']' AS nodelist;
