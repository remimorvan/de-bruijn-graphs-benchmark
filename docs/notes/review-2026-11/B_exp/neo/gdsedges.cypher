MATCH (a:States)-[:To]->(b:States), (a)-[:Of]->(au:Unitigs), (b)-[:Of]->(bu:Unitigs)
WITH a, b,
	EXISTS { (au)-[:HasColour]->(:Colours {name: 'BS007347.1'}) } AS atop,
	EXISTS { (au)-[:HasColour]->(:Colours {name: 'BS010629.1'}) } AS adown,
	EXISTS { (bu)-[:HasColour]->(:Colours {name: 'BS007347.1'}) } AS btop,
	EXISTS { (bu)-[:HasColour]->(:Colours {name: 'BS010629.1'}) } AS bdown
RETURN count(*), sum(CASE WHEN atop AND btop THEN 1 ELSE 0 END) AS topedges, sum(CASE WHEN adown AND bdown THEN 1 ELSE 0 END) AS downedges;
