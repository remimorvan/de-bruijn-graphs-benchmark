-- Parametric query: substitute <SOURCE> from reachability_oneend_path.params.
-- All nodes reachable from node id <SOURCE> (unbounded), together with A
-- shortest path to each (as a ">"-separated sequence of node ids, starting
-- at <SOURCE>) and that path's length (in edges). See reachability_oneend_dist.sql
-- for why an explicit bound is needed at all: this project's graphs store
-- every adjacency symmetrically, so unbounded distance-tracking can't reach
-- a fixpoint on its own the way plain reachability does.
--
-- bound.n: same reachable-set-size bound as reachability_oneend_dist.sql.
-- reachable(node, path, dist): as it recurses, accumulates the path string
-- alongside distance. Unlike plain distance, "path" differs between rows for
-- the *same* node at the *same* dist whenever more than one shortest route
-- exists, so UNION can no longer dedup non-shortest detours the way it does
-- for reachability_oneend_dist.sql: without the "already visited" guard
-- below, every WALK (not just simple paths) that stays under the dist bound
-- would produce its own distinct path row -- and on a symmetric graph, where
-- every step can also go straight back the way it came, that's exponential
-- in the bound, not polynomial. The guard -- an instr() substring check
-- against the path-so-far, delimited by '>' on both sides so e.g. node 12
-- can't false-positive-match a check for node 2 -- restricts expansion to
-- genuine simple paths, which is what makes this tractable at all.
-- Final SELECT: for each node, keep only the rows achieving its true minimum
-- dist (the correlated subquery), then collapse remaining ties to one
-- deterministic-within-this-query representative via MIN(path). Which
-- specific shortest path gets picked when several exist is arbitrary and may
-- differ across engines/query variants -- exactly why `path` is declared
-- <digest-exclude> in this class's .params (only `node` and `length` are
-- compared for cross-engine agreement, not the exact path).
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
