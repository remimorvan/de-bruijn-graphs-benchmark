profile ('SPARQL
PREFIX : <http://dbgbench/>
SELECT ?source ?target ?firstpath ?secondpath
WHERE {
    ?firstpath :sequence ?fstseq .
    FILTER (STRLEN(?fstseq) = 61)
    ?secondpath :sequence ?secseq .
    FILTER (STRLEN(?secseq) = 61)
    ?srcport :unitig ?source .
    ?tgtport :unitig ?target .
    ?fstport :unitig ?firstpath .
    ?secport :unitig ?secondpath .
    ?srcport :successor ?fstport .
    ?fstport :successor ?tgtport .
    ?srcport :successor ?secport .
    ?secport :successor ?tgtport .
    FILTER (STR(?source) <= STR(?target))
    FILTER (STR(?firstpath) < STR(?secondpath))
    FILTER (?srcport != ?tgtport && ?srcport != ?fstport && ?srcport != ?secport && ?tgtport != ?fstport && ?tgtport != ?secport)
}
');
