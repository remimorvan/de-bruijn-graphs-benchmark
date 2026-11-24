profile ('SPARQL
PREFIX : <http://dbgbench/>
SELECT ?source ?target ?firstpath ?secondpath
WHERE {
    ?srcport :unitig ?source .
    ?tgtport :unitig ?target .
    ?fstport :unitig ?firstpath .
    ?secport :unitig ?secondpath .

    ?srcport :successor ?fstport .
    ?fstport :successor ?tgtport .
    ?srcport :successor ?secport .
    ?secport :successor ?tgtport .

    ?firstpath :sequence ?fstseq .
    ?secondpath :sequence ?secseq .

    :GraphInfo :k ?k .

    FILTER (STRLEN(?fstseq) = 2 * ?k - 1 && STRLEN(?secseq) = 2 * ?k - 1
        && STR(?source) <= STR(?target) && STR(?firstpath) < STR(?secondpath)
        && ?srcport != ?tgtport && ?srcport != ?fstport && ?srcport != ?secport && ?tgtport != ?fstport && ?tgtport != ?secport)
}');
