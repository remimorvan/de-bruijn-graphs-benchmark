-- Parametric query: substitute <SOURCE> from reachability_oneend_nodes.params.
-- All nodes reachable from node id <SOURCE> by a directed path (unbounded;
-- see queries/queries.md's "On directed paths") -- transitive closure under
-- the strand-consistency join, not plain graph reachability.
-- Unlike reachability_oneend_dist.sql, this needs no distance bound: UNION
-- dedups a (node, leftsign, rightsign) row against any prior identical row,
-- so once every reachable (node, sign-state) has been found once, no new
-- rows appear and the recursion reaches a fixpoint on its own -- even though
-- the graph stores every adjacency symmetrically (every edge part of a
-- 2-cycle). leftsign/rightsign of the empty path (just <SOURCE>) are NULL;
-- extending a path composes it with one more edge, joining on rightsign =
-- edges.leftsign (or either NULL, a wildcard) and keeping the path's
-- original leftsign (or, if the path was still empty, adopting the new
-- edge's leftsign) -- see queries/queries.md.
WITH RECURSIVE reachable(node, leftsign, rightsign) AS (
		SELECT <SOURCE>, NULL, NULL
	UNION
		SELECT edges.target,
			COALESCE(
				CAST(reachable.leftsign AS INT),
				CAST(edges.leftsign AS INT)
			),
			edges.rightsign
		FROM reachable
			JOIN edges ON reachable.node = edges.source
				AND (reachable.rightsign = edges.leftsign
				     OR reachable.rightsign IS NULL
				     OR edges.leftsign IS NULL)
) SELECT DISTINCT node FROM reachable;
