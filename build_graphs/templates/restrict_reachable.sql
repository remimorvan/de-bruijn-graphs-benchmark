PRAGMA foreign_keys = ON;

CREATE TEMP TABLE reachable_nodes AS
WITH RECURSIVE
	reachable (node, dist) AS (
		SELECT
			:SOURCE,
			0
		UNION
		SELECT
			edges1.target,
			reachable.dist + 1
		FROM
			reachable
			JOIN edges1 ON reachable.node = edges1.source
			AND reachable.dist < :MAXDIST
	)
SELECT DISTINCT
	node
FROM
	reachable;

-- Cascades to edges1/node_data1/edge_data1 via their ON DELETE CASCADE FKs.
DELETE FROM nodes1
WHERE
	name NOT IN (
		SELECT
			node
		FROM
			reachable_nodes
	);

-- graph_info1's key/value columns are JSON-encoded text, so string keys are
-- stored with their literal quote characters (e.g. the key for "size" is the
-- 6-character string `"size"`, not `size`).
UPDATE graph_info1
SET
	value = CAST(
		(
			SELECT
				COUNT(*)
			FROM
				nodes1
		) AS TEXT
	)
WHERE
	KEY = '"size"';

UPDATE graph_info1
SET
	value = CAST(
		(
			SELECT
				COUNT(*)
			FROM
				edges1
		) AS TEXT
	)
WHERE
	KEY = '"edge_size"';

UPDATE graph_info1
SET
	value = '":OUTNAME"'
WHERE
	KEY = '"name"';

VACUUM;
