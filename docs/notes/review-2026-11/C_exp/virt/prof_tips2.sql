profile ('SPARQL
PREFIX : <http://dbgbench/>
SELECT ?unitig
WHERE {
    ?port_u :unitig ?unitig .
    ?port_u :successor ?port_n .
    ?port_n :unitig ?neigh .
}
GROUP BY (?unitig)
HAVING (COUNT (DISTINCT ?neigh) = 1)');
