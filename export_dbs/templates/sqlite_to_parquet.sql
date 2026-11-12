.echo on

SET preserve_insertion_order = false;

INSTALL sqlite;

LOAD sqlite;

ATTACH ':DBNAME.sqlite' AS sqlite (TYPE sqlite);

ATTACH ':DBNAME.duckdb' AS duckdb;

USE duckdb;

CREATE TABLE nodes (
	node INTEGER NOT NULL PRIMARY KEY,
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
	source INTEGER NOT NULL REFERENCES nodes(node),
	target INTEGER NOT NULL REFERENCES nodes(node),
	leftsign TINYINT NOT NULL CHECK (leftsign IN (-1, 1)),
	rightsign TINYINT NOT NULL CHECK (rightsign IN (-1, 1)),
	PRIMARY KEY (source, target)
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
	id INTEGER NOT NULL PRIMARY KEY,
	type VARCHAR NOT NULL,
	name VARCHAR NOT NULL,
	fullname VARCHAR NOT NULL UNIQUE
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

CREATE TEMP TABLE annotations_staging AS
SELECT
	node,
	annotationid
FROM
	sqlite.annotations;

CREATE TABLE annotations (
	node INTEGER NOT NULL REFERENCES nodes(node),
	annotationid INTEGER NOT NULL REFERENCES annotation_names(id),
	PRIMARY KEY (node, annotationid)
);

INSERT INTO
	annotations
SELECT
	node,
	annotationid
FROM
	annotations_staging;

DROP TABLE annotations_staging;

CREATE TABLE color_names (
	id INTEGER NOT NULL PRIMARY KEY,
	name VARCHAR NOT NULL UNIQUE
);

INSERT INTO
	color_names
SELECT
	id,
	name
FROM
	sqlite.color_names;

CREATE TEMP TABLE colors_staging AS
SELECT
	node,
	colorid,
	abundance
FROM
	sqlite.colors;

CREATE TABLE colors (
	node INTEGER NOT NULL REFERENCES nodes(node),
	colorid INTEGER NOT NULL REFERENCES color_names(id),
	abundance INTEGER NOT NULL CHECK (abundance <> 0),
	PRIMARY KEY (node, colorid)
);

INSERT INTO
	colors
SELECT
	node,
	colorid,
	abundance
FROM
	colors_staging;

DROP TABLE colors_staging;

CREATE TABLE graph_info (
	name VARCHAR NOT NULL PRIMARY KEY,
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
