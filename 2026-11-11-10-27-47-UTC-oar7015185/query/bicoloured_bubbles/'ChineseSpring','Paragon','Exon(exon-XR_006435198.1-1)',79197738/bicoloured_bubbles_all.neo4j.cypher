MATCH (src:Unitigs)<-[:Of]-(srcsgn:States),
	(src)-[:HasColour]->(:Colours {name: 'ChineseSpring'}),
	(src)-[:HasColour]->(:Colours {name: 'Paragon'}),
	(src)-[:HasAnnotation]->(:Annotations {fullname: 'Exon(exon-XR_006435198.1-1)'})
MATCH top = (srcsgn) (
		()-[:To]->(intermsgn:States)
		WHERE
			EXISTS { (intermsgn)-[:Of]->(:Unitigs)-[:HasColour]->(:Colours {name: 'ChineseSpring'}) } AND
			NOT EXISTS { (intermsgn)-[:Of]->(:Unitigs)-[:HasColour]->(:Colours {name: 'Paragon'}) }
	)* ()-[:To]->(tgtsgn:States WHERE
		EXISTS { (tgtsgn)-[:Of]->(:Unitigs)-[:HasColour]->(:Colours {name: 'ChineseSpring'}) } AND
		EXISTS { (tgtsgn)-[:Of]->(:Unitigs)-[:HasColour]->(:Colours {name: 'Paragon'}) } AND
		EXISTS { (tgtsgn)-[:Of]->(:Unitigs)-[:HasAnnotation]->(:Annotations {fullname: 'Exon(exon-XR_006435198.1-1)'}) }
	),
	(tgtsgn)-[:Of]->(tgt:Unitigs)
WHERE src.node < tgt.node
	AND size(nodes(top)) = COUNT { UNWIND nodes(top) AS x WITH DISTINCT x RETURN x }
WITH src, tgt, srcsgn, tgtsgn, collect([x IN nodes(top) | x.node]) AS toplists
MATCH down = (srcsgn) (
		()-[:To]->(intermsgn:States)
		WHERE
			EXISTS { (intermsgn)-[:Of]->(:Unitigs)-[:HasColour]->(:Colours {name: 'Paragon'}) } AND
			NOT EXISTS { (intermsgn)-[:Of]->(:Unitigs)-[:HasColour]->(:Colours {name: 'ChineseSpring'}) }
	)* ()-[:To]->(tgtsgn)
WHERE size(nodes(down)) = COUNT { UNWIND nodes(down) AS x WITH DISTINCT x RETURN x }
WITH src, tgt, srcsgn, tgtsgn, toplists, collect([x IN nodes(down) | x.node]) AS downlists
WITH src, tgt, toplists, downlists,
	any(l IN toplists WHERE size(l) > 2) AS toplong, any(l IN downlists WHERE size(l) > 2) AS downlong
UNWIND [l IN toplists | {colorname: 'ChineseSpring', nodelist: l, otherlong: downlong}] +
	[l IN downlists | {colorname: 'Paragon', nodelist: l, otherlong: toplong}] AS path
WITH src, tgt, path
WHERE size(path.nodelist) > 2 OR path.otherlong
RETURN src.node AS sourcenode, tgt.node AS targetnode, path.colorname AS colorname,
	'[' + reduce(s = toString(head(path.nodelist)), x IN tail(path.nodelist) | s + ', ' + toString(x)) + ']' AS nodelist;
