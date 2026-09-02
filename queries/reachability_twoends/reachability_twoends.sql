-- Parametric query: substitute :SOURCE/:TARGET from reachability_twoends.params.
-- Tests whether :TARGET is reachable from :SOURCE by a directed path (see
-- queries/queries.md's "On directed paths"): returns :TARGET if such a path
-- exists, otherwise no rows. Same sign tracking as reachability_oneend_nodes.sql
-- -- see there for why UNION alone (on the full (node, sign) row) still
-- reaches a fixpoint.
WITH RECURSIVE
	reachable (node, sign) AS (
		SELECT
			:SOURCE,
			NULL
		UNION
		SELECT
			edges.target,
			edges.rightsign
		FROM
			reachable
			JOIN edges ON reachable.node = edges.source
			AND (
				reachable.sign = edges.leftsign
				OR reachable.sign IS NULL
				OR edges.leftsign IS NULL
			)
	)
SELECT DISTINCT
	:SOURCE,
	node
FROM
	reachable
WHERE
	node = :TARGET;
