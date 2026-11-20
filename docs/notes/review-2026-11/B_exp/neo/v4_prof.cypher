PROFILE MATCH (ctop:Colours {name: 'BS007347.1'}), (cdown:Colours {name: 'BS010629.1'}), (reg:Annotations {fullname: 'Gene(gene-GU280_gp02)'})
WITH ctop, cdown, reg LIMIT 1
MATCH (src:Unitigs)-[:HasAnnotation]->(reg)
WHERE EXISTS { (src)-[:HasColour]->(ctop) } AND EXISTS { (src)-[:HasColour]->(cdown) }
MATCH (src)<-[:Of]-(srcsgn:States)
WITH ctop, cdown, reg, src, srcsgn LIMIT 1000000000
MATCH top = (srcsgn) (
		()-[:To]->(intermsgn:States)
		WHERE
			EXISTS { (intermsgn)-[:Of]->(:Unitigs)-[:HasColour]->(ctop) } AND
			NOT EXISTS { (intermsgn)-[:Of]->(:Unitigs)-[:HasColour]->(cdown) }
	)* ()-[:To]->(tgtsgn:States WHERE
		EXISTS { (tgtsgn)-[:Of]->(:Unitigs)-[:HasColour]->(ctop) } AND
		EXISTS { (tgtsgn)-[:Of]->(:Unitigs)-[:HasColour]->(cdown) } AND
		EXISTS { (tgtsgn)-[:Of]->(:Unitigs)-[:HasAnnotation]->(reg) }
	),
	(tgtsgn)-[:Of]->(tgt:Unitigs)
WHERE src.node < tgt.node
	AND size(nodes(top)) = COUNT { UNWIND nodes(top) AS x WITH DISTINCT x RETURN x }
WITH ctop, cdown, src, tgt, srcsgn, tgtsgn, collect([x IN nodes(top) | x.node]) AS toplists
MATCH down = (srcsgn) (
		()-[:To]->(intermsgn:States)
		WHERE
			EXISTS { (intermsgn)-[:Of]->(:Unitigs)-[:HasColour]->(cdown) } AND
			NOT EXISTS { (intermsgn)-[:Of]->(:Unitigs)-[:HasColour]->(ctop) }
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
