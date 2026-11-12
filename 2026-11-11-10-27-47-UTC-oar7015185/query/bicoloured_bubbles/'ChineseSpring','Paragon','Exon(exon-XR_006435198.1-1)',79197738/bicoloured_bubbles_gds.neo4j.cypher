MATCH (state:States)
WITH max(state.id) + 1 AS m, 10000000 AS k
WITH m, k, COLLECT {
	MATCH (s:States)-[:Of]->(su:Unitigs)
	WHERE EXISTS { (su)-[:HasColour]->(:Colours {name: 'ChineseSpring'}) } AND
		EXISTS { (su)-[:HasColour]->(:Colours {name: 'Paragon'}) } AND
		EXISTS { (su)-[:HasAnnotation]->(:Annotations {fullname: 'Exon(exon-XR_006435198.1-1)'}) }
	RETURN s.id
} AS endpoints
CALL (m, endpoints) {
	UNWIND ['top', 'down'] AS side
	UNWIND endpoints AS s
	UNWIND [[2 * m, s], [s + m, 2 * m + 1]] AS edge
	RETURN side, edge[0] AS tail, edge[1] AS head
	UNION ALL
	MATCH (a:States)-[:To]->(b:States), (a)-[:Of]->(au:Unitigs), (b)-[:Of]->(bu:Unitigs)
	WITH a, b,
		EXISTS { (au)-[:HasColour]->(:Colours {name: 'ChineseSpring'}) } AS atop,
		EXISTS { (au)-[:HasColour]->(:Colours {name: 'Paragon'}) } AS adown,
		EXISTS { (bu)-[:HasColour]->(:Colours {name: 'ChineseSpring'}) } AS btop,
		EXISTS { (bu)-[:HasColour]->(:Colours {name: 'Paragon'}) } AS bdown
	UNWIND [['top', atop AND btop], ['down', adown AND bdown]] AS kept
	WITH a, b, btop, bdown, kept
	WHERE kept[1]
	RETURN kept[0] AS side, a.id AS tail, CASE WHEN btop AND bdown THEN b.id + m ELSE b.id END AS head
	UNION ALL
	UNWIND ['top', 'down'] AS side
	UNWIND [2 * m, 2 * m + 1] AS tail
	RETURN side, tail, null AS head
}
WITH m, k, side, gds.graph.project('bicoloured_bubbles_' + side, tail, head) AS projection
OPTIONAL CALL gds.shortestPath.yens.stream('bicoloured_bubbles_' + side, {
	sourceNode: 2 * m, targetNode: 2 * m + 1, k: k, concurrency: 1
})
YIELD nodeIds
WITH m, k, side, collect(nodeIds) AS paths
CALL gds.graph.drop('bicoloured_bubbles_' + side) YIELD graphName
WITH m, k, collect({side: side, paths: paths}) AS sides
// an error rather than an output Yen's may have truncated at k paths
WITH m, sides, CASE WHEN any(x IN sides WHERE size(x.paths) >= k) THEN 1 / (m - m) END AS truncated
WHERE truncated IS NULL
UNWIND sides AS x
UNWIND x.paths AS p
WITH x.side AS side, head(p[1..-1]) AS srcsgn, last(p[1..-1]) - m AS tgtsgn,
	[i IN p[1..-1] | (i % m) / 2] AS nodelist
WHERE head(nodelist) < last(nodelist)
WITH srcsgn, tgtsgn,
	collect(CASE side WHEN 'top' THEN nodelist END) AS toplists,
	collect(CASE side WHEN 'down' THEN nodelist END) AS downlists
WHERE size(toplists) > 0 AND size(downlists) > 0
WITH toplists, downlists,
	any(l IN toplists WHERE size(l) > 2) AS toplong, any(l IN downlists WHERE size(l) > 2) AS downlong
UNWIND [l IN toplists | {colorname: 'ChineseSpring', nodelist: l, otherlong: downlong}] +
	[l IN downlists | {colorname: 'Paragon', nodelist: l, otherlong: toplong}] AS path
WITH path
WHERE size(path.nodelist) > 2 OR path.otherlong
RETURN head(path.nodelist) AS sourcenode, last(path.nodelist) AS targetnode, path.colorname AS colorname,
	'[' + reduce(s = toString(head(path.nodelist)), x IN tail(path.nodelist) | s + ', ' + toString(x)) + ']' AS nodelist;
