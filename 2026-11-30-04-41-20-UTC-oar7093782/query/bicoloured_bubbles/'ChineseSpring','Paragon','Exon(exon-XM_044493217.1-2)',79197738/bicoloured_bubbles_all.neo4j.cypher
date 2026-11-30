MATCH (ctop:Colours {name: 'ChineseSpring'}), (cdown:Colours {name: 'Paragon'}), (reg:Annotations {fullname: 'Exon(exon-XM_044493217.1-2)'})
// LIMIT keeps the planner from moving the colour tests out of the path search
WITH ctop, cdown, reg LIMIT 1
MATCH (src:Unitigs)-[:HasAnnotation]->(reg)
WHERE ctop.id IN src.colours AND cdown.id IN src.colours
MATCH (src)<-[:Of]-(srcsgn:States)
MATCH top = (srcsgn) (
		()-[:To]->(intermsgn:States)
		WHERE EXISTS { MATCH (intermsgn)-[:Of]->(u:Unitigs) WHERE ctop.id IN u.colours AND NOT cdown.id IN u.colours }
	)* ()-[:To]->(tgtsgn:States WHERE
		EXISTS { MATCH (tgtsgn)-[:Of]->(u:Unitigs)-[:HasAnnotation]->(reg) WHERE ctop.id IN u.colours AND cdown.id IN u.colours }
	),
	(tgtsgn)-[:Of]->(tgt:Unitigs)
WHERE src.node < tgt.node
	AND size(nodes(top)) = COUNT { UNWIND nodes(top) AS x WITH DISTINCT x RETURN x }
WITH ctop, cdown, src, tgt, srcsgn, tgtsgn, collect([x IN nodes(top) | x.node]) AS toplists
MATCH down = (srcsgn) (
		()-[:To]->(intermsgn:States)
		WHERE EXISTS { MATCH (intermsgn)-[:Of]->(u:Unitigs) WHERE cdown.id IN u.colours AND NOT ctop.id IN u.colours }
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
