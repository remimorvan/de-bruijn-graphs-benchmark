INSTALL sqlite;
LOAD sqlite;
SET sqlite_all_varchar=true;

ATTACH 'DBNAME.db' AS sqlite;
ATTACH 'DBNAME.duckdb' AS duckdb;
USE duckdb;
CREATE TABLE nodes1 AS SELECT * FROM sqlite.nodes1;
CREATE TABLE edges1 AS SELECT * FROM sqlite.edges1;
CREATE TABLE node_data1 AS SELECT * FROM sqlite.node_data1;

EXPORT DATABASE 'DBNAME_parquet' (FORMAT parquet);