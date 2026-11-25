CREATE TEMP TABLE query_vertices AS
SELECT v.rowid::BIGINT AS idx, v.id, v.node, v.length,
       EXISTS (SELECT 1 FROM annotations a JOIN annotation_names n ON n.id = a.annotationid
               WHERE a.node = v.node AND n.fullname = 'Exon(exon-NM_001385417.1-12)') AS is_left,
       EXISTS (SELECT 1 FROM annotations a JOIN annotation_names n ON n.id = a.annotationid
               WHERE a.node = v.node AND n.fullname = 'Exon(exon-NM_001385417.1-11)') AS is_right,
       EXISTS (SELECT 1 FROM annotations a JOIN annotation_names n ON n.id = a.annotationid
               WHERE a.node = v.node AND n.type = 'Exon') AS is_blocked
FROM pgq_vertices v;

CREATE TEMP TABLE query_edges AS
SELECT a.idx AS source, b.idx AS target, e.weight
FROM pgq_edges e
JOIN query_vertices a ON a.id = e.source
JOIN query_vertices b ON b.id = e.target
WHERE NOT a.is_right AND (b.is_right OR NOT b.is_blocked)
UNION ALL
SELECT (SELECT count(*) FROM query_vertices)::BIGINT, idx, length
FROM query_vertices WHERE is_left
UNION ALL
SELECT idx, (SELECT count(*) + 1 FROM query_vertices)::BIGINT, 0::BIGINT
FROM query_vertices WHERE is_right
UNION ALL
SELECT count(*)::BIGINT, count(*)::BIGINT, 0::BIGINT FROM query_vertices
UNION ALL
SELECT count(*) + 1::BIGINT, count(*) + 1::BIGINT, 0::BIGINT FROM query_vertices;

CREATE TEMP TABLE csr_vertices AS
SELECT idx FROM query_vertices
UNION ALL SELECT count(*)::BIGINT FROM query_vertices
UNION ALL SELECT count(*) + 1::BIGINT FROM query_vertices;

CREATE TEMP TABLE csr_vertex_init AS
SELECT sum(create_csr_vertex(0, (SELECT count(*) FROM csr_vertices), degree.idx, degree.cnt))::BIGINT AS initialized
FROM (SELECT v.idx, count(e.source)::BIGINT AS cnt
      FROM csr_vertices v LEFT JOIN query_edges e ON e.source = v.idx
      GROUP BY v.idx) degree;

CREATE TEMP TABLE csr_edge_init AS
SELECT sum(create_csr_edge(0, (SELECT count(*) FROM csr_vertices),
                          (SELECT initialized FROM csr_vertex_init),
                          (SELECT count(*) FROM query_edges),
                          e.source, e.target, e.rowid, e.weight)) AS initialized
FROM query_edges e;

SELECT distance
FROM (
    SELECT cheapest_path_length(0, (SELECT count(*) FROM csr_vertices),
                                (SELECT count(*) FROM query_vertices),
                                (SELECT count(*) + 1 FROM query_vertices)) AS distance
) distances
WHERE distance IS NOT NULL;
