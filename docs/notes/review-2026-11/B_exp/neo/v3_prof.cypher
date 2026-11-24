PROFILE MATCH (ctop:Colours {name: 'BS007347.1'}), (cdown:Colours {name: 'BS010629.1'})
CALL (ctop) { MATCH (ctop)<-[:HasColour]-(u:Unitigs) RETURN collect(u.node) AS topn }
CALL (cdown) { MATCH (cdown)<-[:HasColour]-(u:Unitigs) RETURN collect(u.node) AS downn }
WITH topn, downn, [n IN topn WHERE n IN downn] AS both
MATCH (reg:Annotations {fullname: 'Gene(gene-GU280_gp02)'})<-[:HasAnnotation]-(src:Unitigs)
WHERE src.node IN both
WITH topn, downn, both, collect(src.node) AS ends
UNWIND ends AS e
MATCH (src:Unitigs {node: e})<-[:Of]-(srcsgn:States)
MATCH top = (srcsgn) (
		()-[:To]->(intermsgn:States)
		WHERE intermsgn.node IN topn AND NOT intermsgn.node IN downn
	)* ()-[:To]->(tgtsgn:States WHERE tgtsgn.node IN ends),
	(tgtsgn)-[:Of]->(tgt:Unitigs)
WHERE src.node < tgt.node
	AND size(nodes(top)) = COUNT { UNWIND nodes(top) AS x WITH DISTINCT x RETURN x }
WITH topn, downn, src, tgt, srcsgn, tgtsgn, collect([x IN nodes(top) | x.node]) AS toplists
MATCH down = (srcsgn) (
		()-[:To]->(intermsgn:States)
		WHERE intermsgn.node IN downn AND NOT intermsgn.node IN topn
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
