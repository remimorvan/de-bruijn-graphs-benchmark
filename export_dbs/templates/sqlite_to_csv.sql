INSTALL sqlite;

LOAD sqlite;

ATTACH ':DBNAME.sqlite' AS db (TYPE sqlite);

USE db;

SET
	sqlite_all_varchar = true;

COPY edges TO ':DBNAME_csv/edges.csv' (HEADER, DELIMITER ',');

COPY nodes TO ':DBNAME_csv/nodes.csv' (HEADER, DELIMITER ',');

COPY colors TO ':DBNAME_csv/colors.csv' (HEADER, DELIMITER ',');

COPY colors_by_line TO ':DBNAME_csv/colors_by_line.csv' (HEADER, DELIMITER ',');

COPY color_names TO ':DBNAME_csv/color_names.csv' (HEADER, DELIMITER ',');

COPY sequences TO ':DBNAME_csv/sequences.csv' (HEADER, DELIMITER ',');

COPY annotations TO ':DBNAME_csv/annotations.csv' (HEADER, DELIMITER ',');

COPY graph_info TO ':DBNAME_csv/graph_info.csv' (HEADER, DELIMITER ',');

-- Property-graph stage disabled: not yet ported to the current schema.
-- COPY pg_unitigs TO ':DBNAME_csv/pg_unitigs.csv' (HEADER, DELIMITER ',');
--
-- COPY pg_to TO ':DBNAME_csv/pg_to.csv' (HEADER, DELIMITER ',');
--
-- COPY pg_annotations TO ':DBNAME_csv/pg_annotations.csv' (HEADER, DELIMITER ',');
