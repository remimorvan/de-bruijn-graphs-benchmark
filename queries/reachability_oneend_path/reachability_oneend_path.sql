-- Parametric: substitute <SOURCE> from reachability_oneend_path.params.
-- All nodes reachable from <SOURCE> (unbounded), each with A shortest path
-- (">"-separated node ids) and its length. bound.n caps the recursion the
-- same way as reachability_oneend_dist.sql (see there for why a bound is
-- needed at all on this project's symmetric graphs).
--
-- Unlike plain distance, "path" differs per row even at the same dist, so
-- UNION can't dedup detours -- without the instr() "already visited" guard,
-- every walk (not just simple paths) would get its own row, exponential on
-- a symmetric graph. The guard restricts expansion to simple paths.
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
reachable(node, path, dist) AS (
		SELECT <SOURCE>, CAST(<SOURCE> AS TEXT), 0
	UNION
		SELECT edges.target, reachable.path || '>' || edges.target, reachable.dist + 1
		FROM reachable
			JOIN edges ON reachable.node = edges.source
			CROSS JOIN bound
		WHERE reachable.dist < bound.n
			AND instr('>' || reachable.path || '>', '>' || CAST(edges.target AS TEXT) || '>') = 0
)
SELECT node, MIN(path) AS path, MIN(dist) AS length
FROM reachable r
WHERE dist = (SELECT MIN(dist) FROM reachable r2 WHERE r2.node = r.node)
GROUP BY node;
