MATCH (s:States) RETURN count(*) AS states;
MATCH (u:Unitigs) RETURN count(*) AS unitigs;
MATCH (src:Unitigs)-[:HasColour]->(:Colours {name: 'BS007347.1'}), (src)-[:HasColour]->(:Colours {name: 'BS010629.1'}) RETURN count(*) AS bicoloured;
MATCH (src:Unitigs)-[:HasColour]->(:Colours {name: 'BS007347.1'}), (src)-[:HasColour]->(:Colours {name: 'BS010629.1'}), (src)-[:HasAnnotation]->(:Annotations {fullname: 'Gene(gene-GU280_gp02)'}) RETURN count(*) AS endpoints;
MATCH (src:Unitigs)-[:HasColour]->(c:Colours) WHERE c.name IN ['BS007347.1','BS010629.1'] WITH src, count(*) AS n WHERE n = 1 RETURN count(*) AS singlecoloured;
MATCH (c:Colours) RETURN count(*) AS colours;
