INSTALL sqlite;
LOAD sqlite;
SET sqlite_all_varchar=true;

ATTACH '<DBNAME>_sqlite.db' AS sqlite;
ATTACH '<DBNAME>.duckdb' AS duckdb;
USE duckdb;
CREATE TABLE nodes AS SELECT * FROM sqlite.nodes;
CREATE TABLE edges AS SELECT * FROM sqlite.edges;
CREATE TABLE node_data AS SELECT * FROM sqlite.node_data;
CREATE TABLE color_mapping AS SELECT * FROM sqlite.color_mapping;
CREATE TABLE colors AS SELECT * FROM sqlite.colors;
CREATE TABLE sequences AS SELECT * FROM sqlite.sequences;
CREATE TABLE degrees AS SELECT * FROM sqlite.degrees;

EXPORT DATABASE '<DBNAME>_parquet' (FORMAT parquet);