-- Parametric query: substitute <START> from reachability.params.
-- All nodes reachable from node id <START> (unbounded; transitive closure).
WITH RECURSIVE reachable(node) AS (
		SELECT <START>
	UNION
		SELECT edges.target
		FROM reachable
			JOIN edges ON reachable.node = edges.source
) SELECT node FROM reachable;
