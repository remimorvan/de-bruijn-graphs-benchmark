-- Parametric: substitute :SOURCE from reachability_oneend_path.params.
-- All nodes reachable from :SOURCE by a directed path (unbounded; see
-- queries/queries.md's "On directed paths"), each with A shortest such path
-- (">"-separated node ids) and its length. bound.n caps the recursion the
-- same way as reachability_oneend_dist.sql (see there for why a bound is
-- needed at all on this project's symmetric graphs, and for the *2 factor).
--
-- Unlike plain distance, "path" differs per row even at the same dist, so
-- UNION can't dedup detours -- without the instr() "already visited" guard,
-- every walk (not just simple paths) would get its own row, exponential on
-- a symmetric graph. The guard restricts expansion to paths simple in
-- (node, sign) space: sign is the path-so-far's last sign -- exactly
-- the state that determines which edges can extend it next (see
-- queries/queries.md, and signed_graph.py's signed graph) -- so
-- revisiting a node is fine as long as the sign differs (a genuinely
-- different continuation), only revisiting the same (node, sign) pair is a
-- true cycle.
-- The final SELECT keeps each node's minimum-dist rows, then picks one path
-- via MIN(path); which shortest path wins is arbitrary, hence `path` is
-- <digest-exclude>d in this class's .params.
WITH RECURSIVE
	bound (n) AS (
		SELECT
			COUNT(*)
		FROM
			nodes
	),
	reachable (node, path, states, sign, dist) AS (
		SELECT
			:SOURCE,
			CAST(:SOURCE AS TEXT),
			CAST(:SOURCE AS TEXT) || ':1',
			1,
			0
		UNION
		SELECT
			:SOURCE,
			CAST(:SOURCE AS TEXT),
			CAST(:SOURCE AS TEXT) || ':-1',
			-1,
			0
		UNION
		SELECT
			edges.target,
			reachable.path || '>' || edges.target,
			reachable.states || '>' || edges.target || ':' || edges.rightsign,
			edges.rightsign,
			reachable.dist + 1
		FROM
			reachable
			JOIN edges ON reachable.node = edges.source
			AND reachable.sign = edges.leftsign
			CROSS JOIN bound
		WHERE
			reachable.dist < 2 * bound.n
			AND INSTR(
				'>' || reachable.states || '>',
				'>' || CAST(edges.target AS TEXT) || ':' || CAST(edges.rightsign AS TEXT) || '>'
			) = 0
	)
SELECT
	node,
	MIN(path) AS path,
	MIN(dist) AS length
FROM
	reachable r
WHERE
	dist = (
		SELECT
			MIN(dist)
		FROM
			reachable r2
		WHERE
			r2.node = r.node
	)
GROUP BY
	node;
