CREATE TABLE pgq_vertices AS
SELECT 2 * CAST(node AS BIGINT) + CAST(sign = -1 AS BIGINT) AS id,
       node, sign, length(sequence)::BIGINT AS length
FROM nodes CROSS JOIN (VALUES (1), (-1)) AS signs(sign);
ALTER TABLE pgq_vertices ADD PRIMARY KEY (id);

CREATE TABLE pgq_edges AS
SELECT 2 * CAST(e.source AS BIGINT) + CAST(e.leftsign = -1 AS BIGINT) AS source,
       2 * CAST(e.target AS BIGINT) + CAST(e.rightsign = -1 AS BIGINT) AS target,
       (length(n.sequence) - g.k + 1)::BIGINT AS weight
FROM edges e JOIN nodes n ON n.node = e.target CROSS JOIN graph_info g;

CREATE PROPERTY GRAPH dbg
VERTEX TABLES (pgq_vertices LABEL State)
EDGE TABLES (pgq_edges SOURCE KEY (source) REFERENCES pgq_vertices (id)
                      DESTINATION KEY (target) REFERENCES pgq_vertices (id)
                      LABEL Step);
CHECKPOINT;
