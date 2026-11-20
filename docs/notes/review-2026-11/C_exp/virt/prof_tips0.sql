profile ('SPARQL
PREFIX : <http://dbgbench/>

SELECT  ?unitig
WHERE {
    ?port_u :unitig ?unitig .
    ?port_n :unitig ?neigh .
    { ?port_u :successor ?port_n } UNION { ?port_n :successor ?port_u }
}
GROUP BY (?unitig)
HAVING (COUNT (DISTINCT ?neigh) = 1)');
