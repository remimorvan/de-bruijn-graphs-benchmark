-- Parametric: substitute <SOURCE> from reachability_oneend_path.params.
-- All nodes reachable from <SOURCE> by a directed path (unbounded; see
-- queries/queries.md's "On directed paths"), each with A shortest such path
-- (">"-separated node ids) and its length. bound.n caps the recursion the
-- same way as reachability_oneend_dist.sql (see there for why a bound is
-- needed at all on this project's symmetric graphs, and for the *4 factor).
--
-- Unlike plain distance, "path" differs per row even at the same dist, so
-- UNION can't dedup detours -- without the instr() "already visited" guard,
-- every walk (not just simple paths) would get its own row, exponential on
-- a symmetric graph. The guard restricts expansion to paths simple in
-- (node, rightsign) space: rightsign is the path-so-far's exit sign, i.e.
-- exactly the state that determines which edges can extend it next (see
-- queries/queries.md) -- so revisiting a node is fine as long as the
-- rightsign differs (a genuinely different continuation), only revisiting
-- the same (node, rightsign) pair is a true cycle. leftsign doesn't affect
-- future extensions (it's fixed by the first edge, carried along only as
-- the composite path's own leftsign), so it's excluded from the guard.
-- The final SELECT keeps each node's minimum-dist rows, then picks one path
-- via MIN(path); which shortest path wins is arbitrary, hence `path` is
-- <digest-exclude>d in this class's .params.
WITH RECURSIVE
bound(n) AS (
	SELECT COUNT(*) FROM (
		WITH RECURSIVE bound_reachable(node) AS (
				SELECT <SOURCE>
			UNION
				SELECT edges.target
				FROM bound_reachable
					JOIN edges ON bound_reachable.node = edges.source
		) SELECT node FROM bound_reachable
	)
),
reachable(node, path, states, leftsign, rightsign, dist) AS (
		SELECT <SOURCE>,
			CAST(<SOURCE> AS TEXT),
			CAST(<SOURCE> AS TEXT) || ':N',
			NULL,
			NULL,
			0
	UNION
		SELECT edges.target,
		       reachable.path || '>' || edges.target,
		       reachable.states || '>' || edges.target || ':'
		           || COALESCE(CAST(edges.rightsign AS TEXT), 'N'),
		       COALESCE(
				CAST(reachable.leftsign AS INT),
				CAST(edges.leftsign AS INT)),
		       edges.rightsign,
		       reachable.dist + 1
		FROM reachable
			JOIN edges ON reachable.node = edges.source
				AND (reachable.rightsign = edges.leftsign
				     OR reachable.rightsign IS NULL
				     OR edges.leftsign IS NULL)
			CROSS JOIN bound
		WHERE reachable.dist < 4 * bound.n
			AND instr('>' || reachable.states || '>',
			          '>' || CAST(edges.target AS TEXT) || ':'
			              || COALESCE(CAST(edges.rightsign AS TEXT), 'N') || '>') = 0
)
SELECT node, MIN(path) AS path, MIN(dist) AS length
FROM reachable r
WHERE dist = (SELECT MIN(dist) FROM reachable r2 WHERE r2.node = r.node)
GROUP BY node;
