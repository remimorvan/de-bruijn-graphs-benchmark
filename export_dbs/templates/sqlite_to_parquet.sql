INSTALL sqlite;

LOAD sqlite;

ATTACH ':DBNAME.sqlite' AS sqlite (TYPE sqlite);

ATTACH ':DBNAME.duckdb' AS duckdb;

USE duckdb;

CREATE TABLE nodes (node INTEGER NOT NULL PRIMARY KEY);

INSERT INTO
	nodes
SELECT
	node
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

CREATE TABLE sequences (
	node INTEGER NOT NULL PRIMARY KEY REFERENCES nodes(node),
	sequence VARCHAR NOT NULL
);

INSERT INTO
	sequences
SELECT
	node,
	sequence
FROM
	sqlite.sequences;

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
	annotation
FROM
	sqlite.annotations;

CREATE TABLE annotations (
	node INTEGER NOT NULL REFERENCES nodes(node),
	annotation INTEGER NOT NULL REFERENCES annotation_names(id),
	PRIMARY KEY (node, annotation)
);

INSERT INTO
	annotations
SELECT
	node,
	annotation
FROM
	annotations_staging;

DROP TABLE annotations_staging;

CREATE TABLE color_names (
	idx INTEGER NOT NULL PRIMARY KEY,
	name VARCHAR NOT NULL UNIQUE
);

INSERT INTO
	color_names
SELECT
	idx,
	name
FROM
	sqlite.color_names;

CREATE TABLE colors (
	node INTEGER NOT NULL PRIMARY KEY REFERENCES nodes(node),
	colors_array INTEGER[] NOT NULL
);

INSERT INTO
	colors
SELECT
	node,
	CAST(colors_array AS INTEGER[])
FROM
	sqlite.colors;

CREATE TEMP TABLE colors_by_line_staging AS
SELECT
	node,
	colorid,
	abundance
FROM
	sqlite.colors_by_line;

CREATE TABLE colors_by_line (
	node INTEGER NOT NULL REFERENCES nodes(node),
	colorid INTEGER NOT NULL REFERENCES color_names(idx),
	abundance INTEGER NOT NULL CHECK (abundance <> 0),
	PRIMARY KEY (node, colorid)
);

INSERT INTO
	colors_by_line
SELECT
	node,
	colorid,
	abundance
FROM
	colors_by_line_staging;

DROP TABLE colors_by_line_staging;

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

.read :VIEWS

EXPORT DATABASE ':DBNAME_parquet' (FORMAT parquet);
