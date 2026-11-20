SELECT source, target, firstpath, secondpath
FROM GRAPH_TABLE (dbg
    MATCH (x:State)-[e0:Step]->(y:State)-[e1:Step]->(z:State),
          (x:State)-[e2:Step]->(yp:State)-[e3:Step]->(z:State)
    WHERE y.length = 61 AND yp.length = 61
    COLUMNS (x.id AS xid, y.id AS yid, yp.id AS ypid, z.id AS zid,
             x.node AS source, z.node AS target,
             y.node AS firstpath, yp.node AS secondpath)) bubbles
WHERE source <= target AND firstpath < secondpath
  AND xid <> yid AND xid <> ypid AND xid <> zid
  AND yid <> zid AND ypid <> zid;
