ATTACH ':SOURCE' AS src (READ_ONLY);

-- every weight below is positive
CREATE TEMP TABLE checks AS
SELECT
	CASE
		WHEN (SELECT count(*) FROM src.graph_info) <> 1
		OR (SELECT min(k) FROM src.graph_info) < 1 THEN error('expected exactly one positive graph_info.k')
		WHEN EXISTS (
			SELECT 1 FROM src.nodes CROSS JOIN src.graph_info WHERE length(nodes.sequence) < graph_info.k
		) THEN error('a unitig is shorter than k')
	END;

CREATE TABLE graph_info (
	name VARCHAR NOT NULL,
	k INTEGER NOT NULL
);

INSERT INTO graph_info SELECT name, k FROM src.graph_info;

CREATE TABLE annotation_names (
	id INTEGER NOT NULL,
	type VARCHAR NOT NULL,
	name VARCHAR NOT NULL,
	fullname VARCHAR NOT NULL
);

INSERT INTO annotation_names SELECT id, type, name, fullname FROM src.annotation_names;

CREATE TABLE annotations (
	node INTEGER NOT NULL,
	annotationid INTEGER NOT NULL
);

INSERT INTO annotations SELECT node, annotationid FROM src.annotations;

-- the signed graph: state 2 * node + (sign = -1), as in the CSV export's States
CREATE TABLE pgq_vertices AS
SELECT
	2 * CAST(node AS BIGINT) + CAST(sign = -1 AS BIGINT) AS id,
	node,
	sign,
	length(sequence)::BIGINT AS length
FROM
	src.nodes
	CROSS JOIN (VALUES (1), (-1)) AS signs (sign);

-- weight: the nucleobases the target adds to a path
CREATE TABLE pgq_edges AS
SELECT
	2 * CAST(e.source AS BIGINT) + CAST(e.leftsign = -1 AS BIGINT) AS source,
	2 * CAST(e.target AS BIGINT) + CAST(e.rightsign = -1 AS BIGINT) AS target,
	(length(n.sequence) - g.k + 1)::BIGINT AS weight
FROM
	src.edges AS e
	JOIN src.nodes AS n ON n.node = e.target
	CROSS JOIN src.graph_info AS g;

-- one row per unitig: its sequence, and its colours and abundances as lists sorted by colour id
CREATE TABLE pgq_unitigs AS
SELECT
	n.node,
	n.sequence,
	coalesce(c.colours, []) AS colours,
	coalesce(c.abundances, []) AS abundances
FROM
	src.nodes AS n
	LEFT JOIN (
		SELECT
			node,
			list(colorid ORDER BY colorid) AS colours,
			list(abundance ORDER BY colorid) AS abundances
		FROM src.colors
		GROUP BY node
	) AS c USING (node);

CREATE TABLE pgq_colours AS
SELECT id, name FROM src.color_names;

-- Of: each state to its unitig, read from pgq_vertices itself
CREATE PROPERTY GRAPH dbg
VERTEX TABLES (
	pgq_vertices LABEL State,
	pgq_unitigs LABEL Unitig,
	pgq_colours LABEL Colour
)
EDGE TABLES (
	pgq_edges SOURCE KEY (source) REFERENCES pgq_vertices (id)
	DESTINATION KEY (target) REFERENCES pgq_vertices (id)
	LABEL Step,
	pgq_vertices AS pgq_of SOURCE KEY (id) REFERENCES pgq_vertices (id)
	DESTINATION KEY (node) REFERENCES pgq_unitigs (node)
	LABEL Of
);

DETACH src;

CHECKPOINT;
