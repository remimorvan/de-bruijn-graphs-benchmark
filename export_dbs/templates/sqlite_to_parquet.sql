.echo on

SET preserve_insertion_order = false;

INSTALL sqlite;

LOAD sqlite;

ATTACH ':DBNAME.sqlite' AS sqlite (TYPE sqlite);

ATTACH ':DBNAME.duckdb' AS duckdb;

USE duckdb;

CREATE TABLE nodes (
	node INTEGER NOT NULL,
	sequence VARCHAR NOT NULL
);

INSERT INTO
	nodes
SELECT
	node,
	sequence
FROM
	sqlite.nodes;

CREATE TABLE edges (
	source INTEGER NOT NULL,
	target INTEGER NOT NULL,
	leftsign TINYINT NOT NULL CHECK (leftsign IN (-1, 1)),
	rightsign TINYINT NOT NULL CHECK (rightsign IN (-1, 1))
);

INSERT INTO
	edges
SELECT
	source,
	target,
	leftsign,
	rightsign
FROM
	sqlite.edges;

CREATE TABLE annotation_names (
	id INTEGER NOT NULL,
	type VARCHAR NOT NULL,
	name VARCHAR NOT NULL,
	fullname VARCHAR NOT NULL
);

INSERT INTO
	annotation_names
SELECT
	id,
	type,
	name,
	fullname
FROM
	sqlite.annotation_names;

CREATE TABLE annotations (
	node INTEGER NOT NULL,
	annotationid INTEGER NOT NULL
);

INSERT INTO
	annotations
SELECT
	node,
	annotationid
FROM
	sqlite.annotations;

CREATE TABLE color_names (
	id INTEGER NOT NULL,
	name VARCHAR NOT NULL
);

INSERT INTO
	color_names
SELECT
	id,
	name
FROM
	sqlite.color_names;

CREATE TABLE colors (
	node INTEGER NOT NULL,
	colorid INTEGER NOT NULL,
	abundance INTEGER NOT NULL CHECK (abundance <> 0)
);

INSERT INTO
	colors
SELECT
	node,
	colorid,
	abundance
FROM
	sqlite.colors;

CREATE TABLE graph_info (
	name VARCHAR NOT NULL,
	k INTEGER NOT NULL
);

INSERT INTO
	graph_info
SELECT
	name,
	k
FROM
	sqlite.graph_info;

EXPORT DATABASE ':DBNAME_parquet' (FORMAT parquet);
