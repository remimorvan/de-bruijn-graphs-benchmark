PROFILE MATCH (src:Unitigs)<-[:Of]-(srcsgn:States),
	(src)-[:HasColour]->(:Colours {name: 'BS007347.1'}),
	(src)-[:HasColour]->(:Colours {name: 'BS010629.1'}),
	(src)-[:HasAnnotation]->(:Annotations {fullname: 'Gene(gene-GU280_gp02)'})
MATCH top = (srcsgn) (
		()-[:To]->(intermsgn:States)
		WHERE
			EXISTS { (intermsgn)-[:Of]->(:Unitigs)-[:HasColour]->(:Colours {name: 'BS007347.1'}) } AND
			NOT EXISTS { (intermsgn)-[:Of]->(:Unitigs)-[:HasColour]->(:Colours {name: 'BS010629.1'}) }
	)* ()-[:To]->(tgtsgn:States WHERE
		EXISTS { (tgtsgn)-[:Of]->(:Unitigs)-[:HasColour]->(:Colours {name: 'BS007347.1'}) } AND
		EXISTS { (tgtsgn)-[:Of]->(:Unitigs)-[:HasColour]->(:Colours {name: 'BS010629.1'}) } AND
		EXISTS { (tgtsgn)-[:Of]->(:Unitigs)-[:HasAnnotation]->(:Annotations {fullname: 'Gene(gene-GU280_gp02)'}) }
	),
	(tgtsgn)-[:Of]->(tgt:Unitigs)
WHERE src.node < tgt.node
	AND size(nodes(top)) = COUNT { UNWIND nodes(top) AS x WITH DISTINCT x RETURN x }
WITH src, tgt, srcsgn, tgtsgn, collect([x IN nodes(top) | x.node]) AS toplists
MATCH down = (srcsgn) (
		()-[:To]->(intermsgn:States)
		WHERE
			EXISTS { (intermsgn)-[:Of]->(:Unitigs)-[:HasColour]->(:Colours {name: 'BS010629.1'}) } AND
			NOT EXISTS { (intermsgn)-[:Of]->(:Unitigs)-[:HasColour]->(:Colours {name: 'BS007347.1'}) }
	)* ()-[:To]->(tgtsgn)
WHERE size(nodes(down)) = COUNT { UNWIND nodes(down) AS x WITH DISTINCT x RETURN x }
WITH src, tgt, srcsgn, tgtsgn, toplists, collect([x IN nodes(down) | x.node]) AS downlists
WITH src, tgt, toplists, downlists,
	any(l IN toplists WHERE size(l) > 2) AS toplong, any(l IN downlists WHERE size(l) > 2) AS downlong
UNWIND [l IN toplists | {colorname: 'BS007347.1', nodelist: l, otherlong: downlong}] +
	[l IN downlists | {colorname: 'BS010629.1', nodelist: l, otherlong: toplong}] AS path
WITH src, tgt, path
WHERE size(path.nodelist) > 2 OR path.otherlong
RETURN src.node AS sourcenode, tgt.node AS targetnode, path.colorname AS colorname,
	'[' + reduce(s = toString(head(path.nodelist)), x IN tail(path.nodelist) | s + ', ' + toString(x)) + ']' AS nodelist;
