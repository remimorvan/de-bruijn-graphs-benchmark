profile ('SPARQL
PREFIX : <http://dbgbench/>
SELECT ?unitig
WHERE {
    ?port_u :unitig ?unitig .
    ?port_u :successor ?port_n .
}
GROUP BY (?unitig)
HAVING (COUNT (?port_n) = 1)');
