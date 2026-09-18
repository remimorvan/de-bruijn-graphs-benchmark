-- Parametric query: substitute :SOURCE from reachability_oneend_nodes.params.
-- All nodes reachable from node id :SOURCE by a directed path (unbounded;
-- see queries/queries.md's "On directed paths") -- transitive closure under
-- the strand-consistency join, not plain graph reachability.
-- Unlike reachability_oneend_dist.sql, this needs no distance bound: UNION
-- dedups a (node, sign) row against any prior identical row, so once every
-- reachable (node, sign) state has been found once, no new rows appear and
-- the recursion reaches a fixpoint on its own -- even though the graph
-- stores every adjacency symmetrically (every edge part of a 2-cycle).
-- `sign` is the last sign of the path reaching `node` -- the sign the next
-- edge's leftsign must match -- same state as signed_graph.py's signed graph
-- (encode_state/SIGNS): both signs for the empty path (just :SOURCE), then
-- each step's edges.rightsign.
WITH RECURSIVE
	reachable (node, sign) AS (
		SELECT
			:SOURCE,
			1
		UNION
		SELECT
			:SOURCE,
			-1
		UNION
		SELECT
			edges.target,
			edges.rightsign
		FROM
			reachable
			JOIN edges ON reachable.node = edges.source
			AND reachable.sign = edges.leftsign
	)
SELECT DISTINCT
	node
FROM
	reachable;
