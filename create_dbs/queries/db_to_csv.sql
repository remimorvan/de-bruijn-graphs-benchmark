INSTALL sqlite;
LOAD sqlite;
ATTACH 'DBNAME.db' AS db (TYPE sqlite);
USE db;
SET sqlite_all_varchar=true;
COPY edges1 TO 'DBNAME_csv/edges1.csv' (HEADER, DELIMITER ',');
COPY nodes1 TO 'DBNAME_csv/nodes1.csv' (HEADER, DELIMITER ',');
COPY node_data1 TO 'DBNAME_csv/node_data1.csv' (HEADER, DELIMITER ',');