-- Parametric query: substitute :SOURCE from reachability_oneend_nodes.params.
-- All nodes reachable from node id :SOURCE by a directed path (unbounded;
-- see queries/queries.md's "On directed paths") -- transitive closure under
-- the strand-consistency join, not plain graph reachability.
-- Unlike reachability_oneend_dist.sql, this needs no distance bound: UNION
-- dedups a (node, sign) row against any prior identical row, so once every
-- reachable (node, sign-state) has been found once, no new rows appear and
-- the recursion reaches a fixpoint on its own -- even though the graph
-- stores every adjacency symmetrically (every edge part of a 2-cycle).
-- `sign` is the state a path arrives at `node` with -- the sign the next
-- edge's leftsign must match (or either is NULL, a wildcard) -- same "port"
-- state as port_graph.py's 3-port expansion (encode_state/PORTS): NULL for
-- the empty path (just :SOURCE), then each step's edges.rightsign.
WITH RECURSIVE
	reachable (node, sign) AS (
		SELECT
			:SOURCE,
			NULL
		UNION
		SELECT
			edges.target,
			edges.rightsign
		FROM
			reachable
			JOIN edges ON reachable.node = edges.source
			AND (
				reachable.sign = edges.leftsign
				OR reachable.sign IS NULL
				OR edges.leftsign IS NULL
			)
	)
SELECT DISTINCT
	node
FROM
	reachable;
