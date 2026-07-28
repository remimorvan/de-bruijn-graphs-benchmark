-- Parametric query: substitute <SOURCE> from reachability_oneend.params.
-- All nodes reachable from node id <SOURCE> (unbounded; transitive closure).
WITH RECURSIVE reachable(node) AS (
		SELECT <SOURCE>
	UNION
		SELECT edges.target
		FROM reachable
			JOIN edges ON reachable.node = edges.source
) SELECT node FROM reachable;
