-- Parametric query: substitute <SOURCE> from bubbles.params.
-- Endpoints of bubbles rooted at node id <SOURCE>: all nodes t reachable from
-- <SOURCE> by (at least) two edge-disjoint directed paths (see
-- queries/queries.md's "On directed paths"), i.e. no single edge removal
-- disconnects t from <SOURCE> (Menger, edge version). <SOURCE> itself is included.
--
-- constrained_reachable(target, removed_edge): target is reachable from <SOURCE>
-- by a directed path in the graph with edge `removed_edge` deleted -- same
-- leftsign/rightsign tracking as reachability_oneend_nodes.sql. A node
-- qualifies iff it stays reachable for every deleted edge, i.e. its distinct
-- (target, removed_edge) row count equals the edge count; DISTINCT is needed
-- before that count now, since a node can be reached via more than one
-- sign-state for the same removed_edge.
WITH RECURSIVE constrained_reachable(target, removed_edge, leftsign, rightsign) AS (
		SELECT <SOURCE>, id, NULL, NULL
		FROM edges
	UNION
		SELECT edges.target, constrained_reachable.removed_edge,
			COALESCE(
				CAST(constrained_reachable.leftsign AS INT),
				CAST(edges.leftsign AS INT)
			),
			edges.rightsign
		FROM constrained_reachable
			JOIN edges ON constrained_reachable.target = edges.source
				AND (constrained_reachable.rightsign = edges.leftsign
				     OR constrained_reachable.rightsign IS NULL
				     OR edges.leftsign IS NULL)
		WHERE edges.id != constrained_reachable.removed_edge
) SELECT target AS name
FROM (SELECT DISTINCT target, removed_edge FROM constrained_reachable)
GROUP BY target
HAVING COUNT(*) = (SELECT COUNT(*) FROM edges);
