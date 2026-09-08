INSTALL sqlite;

LOAD sqlite;

SET
	sqlite_all_varchar = true;

ATTACH ':DBNAME.sqlite' AS sqlite;

ATTACH ':DBNAME.duckdb' AS duckdb;

USE duckdb;

CREATE TABLE nodes AS
SELECT
	*
FROM
	sqlite.nodes;

CREATE TABLE edges AS
SELECT
	*
FROM
	sqlite.edges;

CREATE TABLE colors AS
SELECT
	*
FROM
	sqlite.colors;

CREATE TABLE sequences AS
SELECT
	*
FROM
	sqlite.sequences;

CREATE TABLE degrees AS
SELECT
	*
FROM
	sqlite.degrees;

CREATE TABLE annotations AS
SELECT
	*
FROM
	sqlite.annotations;

EXPORT DATABASE ':DBNAME_parquet' (FORMAT parquet);
