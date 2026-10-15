INSTALL sqlite;

LOAD sqlite;

ATTACH ':DBNAME.sqlite' AS db (TYPE sqlite);

USE db;

SET
	sqlite_all_varchar = true;

COPY edges TO ':DBNAME_csv/edges.csv' (HEADER, DELIMITER ',');

COPY nodes TO ':DBNAME_csv/nodes.csv' (HEADER, DELIMITER ',');

COPY colors TO ':DBNAME_csv/colors.csv' (HEADER, DELIMITER ',');

COPY color_names TO ':DBNAME_csv/color_names.csv' (HEADER, DELIMITER ',');

COPY annotation_names TO ':DBNAME_csv/annotation_names.csv' (HEADER, DELIMITER ',');

COPY annotations TO ':DBNAME_csv/annotations.csv' (HEADER, DELIMITER ',');

COPY graph_info TO ':DBNAME_csv/graph_info.csv' (HEADER, DELIMITER ',');

COPY (
	SELECT
		2 * CAST(nodes.node AS BIGINT) + signs.code AS id,
		nodes.node,
		signs.sign
	FROM
		nodes
		CROSS JOIN (
			VALUES
				(1, 0),
				(-1, 1)
		) AS signs (sign, code)
) TO ':DBNAME_csv/states.csv' (HEADER, DELIMITER ',');

COPY (
	SELECT
		2 * CAST(nodes.node AS BIGINT) + signs.code AS id,
		nodes.node
	FROM
		nodes
		CROSS JOIN (
			VALUES
				(0),
				(1)
		) AS signs (code)
) TO ':DBNAME_csv/state_unitigs.csv' (HEADER, DELIMITER ',');

COPY (
	SELECT
		2 * CAST(edges.source AS BIGINT) + CAST(CAST(edges.leftsign AS INTEGER) = -1 AS INTEGER) AS source,
		2 * CAST(edges.target AS BIGINT) + CAST(CAST(edges.rightsign AS INTEGER) = -1 AS INTEGER) AS target,
		LENGTH(nodes.sequence) - CAST(graph_info.k AS INTEGER) + 1 AS weight
	FROM
		edges
		JOIN nodes ON nodes.node = edges.target
		CROSS JOIN graph_info
) TO ':DBNAME_csv/signed_edges.csv' (HEADER, DELIMITER ',');
