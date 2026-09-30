MATCH (x:Unitigs)-[xy1]->(y1:Unitigs)-[y1z]->(z:Unitigs),
	(x:Unitigs)-[xy2]->(y2:Unitigs)-[y2z]->(z:Unitigs),
	(g:GraphInfo)
WHERE y1.node < y2.node
	AND SIZE(y1.sequence) = 2 * g.k - 1
	AND SIZE(y2.sequence) = 2 * g.k - 1
	AND xy1.rightsign = y1z.leftsign
	AND xy2.rightsign = y2z.leftsign
	AND xy1.leftsign = xy2.leftsign
	AND y1z.rightsign = y2z.rightsign
RETURN x.node, z.node, y1.node, y2.node;