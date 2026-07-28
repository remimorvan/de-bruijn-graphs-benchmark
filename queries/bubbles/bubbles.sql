-- Parametric query: substitute <SOURCE> from bubbles.params.
-- Endpoints of bubbles rooted at node id <SOURCE>: all nodes t reachable from
-- <SOURCE> by (at least) two edge-disjoint paths, i.e. no single edge removal
-- disconnects t from <SOURCE> (Menger, edge version). <SOURCE> itself is included.
--
-- constrained_reachable(target, removed_edge): target is reachable from <SOURCE>
-- in the graph with edge `removed_edge` deleted. A node qualifies iff it stays
-- reachable for every deleted edge, i.e. its row count equals the edge count.
WITH RECURSIVE constrained_reachable(target, removed_edge) AS (
		SELECT <SOURCE>, id
		FROM edges
	UNION
		SELECT edges.target, constrained_reachable.removed_edge
		FROM constrained_reachable
			JOIN edges ON constrained_reachable.target = edges.source
		WHERE edges.id != constrained_reachable.removed_edge
) SELECT target AS name
FROM constrained_reachable
GROUP BY target
HAVING COUNT(*) = (SELECT COUNT(*) FROM edges);
