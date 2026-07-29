-- Parametric query: substitute <SOURCE>/<TARGET> from reachability_twoends.params.
-- Tests whether <TARGET> is reachable from <SOURCE>: returns <TARGET> if a path
-- exists (it appears in the transitive closure of <SOURCE>), otherwise no rows.
WITH RECURSIVE reachable(node) AS (
		SELECT <SOURCE>
	UNION
		SELECT edges.target
		FROM reachable
			JOIN edges ON reachable.node = edges.source
) SELECT <SOURCE>, node FROM reachable WHERE node = <TARGET>;
