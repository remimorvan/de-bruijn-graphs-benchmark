WITH paths AS (
    SELECT * FROM GRAPH_TABLE (dbg
        MATCH (x:State)-[e0:Step]->(y:State)-[e1:Step]->(z:State)
        COLUMNS (x.id AS xid, y.id AS yid, z.id AS zid,
                 x.node AS source, z.node AS target,
                 y.node AS middle, y.length AS middlelength))
    WHERE source <= target
      AND middlelength = (SELECT 2 * k - 1 FROM graph_info)
      AND xid <> yid AND xid <> zid AND yid <> zid)
SELECT p.source, p.target, p.middle AS firstpath, q.middle AS secondpath
FROM paths p JOIN paths q ON p.xid = q.xid AND p.zid = q.zid
WHERE p.middle < q.middle;
