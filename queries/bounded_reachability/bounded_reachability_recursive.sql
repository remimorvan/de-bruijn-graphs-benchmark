-- Parametric query: substitute <SOURCE>/<MAXDIST> from bounded_reachability.params.
-- All nodes reachable from node id <SOURCE> by a directed path of length at
-- most <MAXDIST> (see queries/queries.md's "On directed paths"), together
-- with their minimum distance. Same leftsign/rightsign tracking as
-- reachability_oneend_dist.sql, but no extra "4 *" bound-inflation is needed
-- here: <MAXDIST> is an explicit user-supplied cap, not a derived one.
-- <MAXDIST> is the maximum distance (inclusive): the recursion expands a node only
-- while its distance is < <MAXDIST>, so its successors (distance +1) reach up to <MAXDIST>.
WITH RECURSIVE reachable(node, leftsign, rightsign, dist) AS (
		SELECT <SOURCE>,
			NULL,
		    NULL,
			0
	UNION
		SELECT edges.target,
			COALESCE(
				CAST(reachable.leftsign AS INT),
				CAST(edges.leftsign AS INT)
			),
			edges.rightsign,
			reachable.dist + 1
		FROM reachable
			JOIN edges ON reachable.node = edges.source
				AND (reachable.rightsign = edges.leftsign
				     OR reachable.rightsign IS NULL
				     OR edges.leftsign IS NULL)
				AND reachable.dist < <MAXDIST>
) SELECT node, MIN(dist) FROM reachable GROUP BY node;
