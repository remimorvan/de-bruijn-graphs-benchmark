-- Parametric query: substitute <SOURCE>/<TARGET> from reachability_twoends.params.
-- Tests whether <TARGET> is reachable from <SOURCE> by a directed path (see
-- queries/queries.md's "On directed paths"): returns <TARGET> if such a path
-- exists, otherwise no rows. Same leftsign/rightsign tracking as
-- reachability_oneend_nodes.sql -- see there for why UNION alone (on the
-- full (node, leftsign, rightsign) row) still reaches a fixpoint.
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
) SELECT DISTINCT <SOURCE>, node FROM reachable WHERE node = <TARGET>;
