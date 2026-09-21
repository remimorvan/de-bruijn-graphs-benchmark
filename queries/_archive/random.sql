CREATE TABLE edges (sourcE INT, target INT);

INSERT INTO
	edges
SELECT
	CAST(RANDOM() * 10 AS INT),
	CAST(RANDOM() * 10 AS INT)
FROM
	generate_series (1, 100);

SELECT
	*
FROM
	edges;