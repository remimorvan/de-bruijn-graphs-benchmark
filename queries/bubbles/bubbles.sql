-- Parametric query: substitute :SOURCE from bubbles.params.
-- Endpoints of bubbles rooted at node id :SOURCE: all nodes t != :SOURCE
-- joined to :SOURCE by two distinct directed paths (see queries/queries.md's
-- "On directed paths") sharing no state (node, sign) but their endpoints.
-- Menger, vertex version in the 3-port graph, with the correction for
-- adjacent endpoints: t qualifies iff either there is an edge :SOURCE -> t
-- and t stays reachable when that edge is barred on the first step, or there
-- is no such edge and t stays reachable whatever single state is deleted.
WITH RECURSIVE
	removable_states (node, sign) AS (
		-- every state a directed path can occupy, i.e. every (head, rightsign) of
		-- an edge, minus the start state :SOURCE/NULL
		SELECT DISTINCT
			edges.target,
			edges.rightsign
		FROM
			edges
		WHERE
			NOT (
				edges.target = :SOURCE
				AND edges.rightsign IS NULL
			)
	),
	state_count (node, k) AS (
		-- number of removable states each node owns
		SELECT
			node,
			COUNT(*)
		FROM
			removable_states
		GROUP BY
			node
	),
	reachable_without_first (target, sign, blocked) AS (
		-- all states (`target`, `sign`) reachable from :SOURCE when the edge
		-- `blocked`, one of the edges leaving :SOURCE, is barred on the first
		-- step only
		SELECT
			:SOURCE,
			NULL,
			id
		FROM
			edges
		WHERE
			source = :SOURCE
		UNION
		SELECT
			edges.target,
			edges.rightsign,
			reachable_without_first.blocked
		FROM
			reachable_without_first
			JOIN edges ON reachable_without_first.target = edges.source
			AND (
				reachable_without_first.sign = edges.leftsign
				OR reachable_without_first.sign IS NULL
				OR edges.leftsign IS NULL
			)
		WHERE
			NOT (
				reachable_without_first.target = :SOURCE
				AND reachable_without_first.sign IS NULL
				AND edges.id = reachable_without_first.blocked
			)
	),
	constrained_reachable_state (target, sign, removed_node, removed_sign) AS (
		-- all states (`target`, `sign`) reachable from :SOURCE in the 3-port graph
		-- with the single state (`removed_node`, `removed_sign`) deleted. NULL is
		-- a state here (an unannotated edge), not a missing value, hence the
		-- spelled-out sign test.
		SELECT
			:SOURCE,
			NULL,
			node,
			sign
		FROM
			removable_states
		UNION
		SELECT
			edges.target,
			edges.rightsign,
			constrained_reachable_state.removed_node,
			constrained_reachable_state.removed_sign
		FROM
			constrained_reachable_state
			JOIN edges ON constrained_reachable_state.target = edges.source
			AND (
				constrained_reachable_state.sign = edges.leftsign
				OR constrained_reachable_state.sign IS NULL
				OR edges.leftsign IS NULL
			)
		WHERE
			NOT (
				edges.target = constrained_reachable_state.removed_node
				AND (
					(
						edges.rightsign IS NULL
						AND constrained_reachable_state.removed_sign IS NULL
					)
					OR (
						edges.rightsign IS NOT NULL
						AND constrained_reachable_state.removed_sign IS NOT NULL
						AND edges.rightsign = constrained_reachable_state.removed_sign
					)
				)
			)
	)
SELECT
	node
FROM
	(
		-- (1) an edge :SOURCE -> `target`, plus a path not starting with it
		SELECT
			reachable_without_first.target AS node
		FROM
			reachable_without_first
			JOIN edges ON edges.id = reachable_without_first.blocked
			AND edges.target = reachable_without_first.target
		UNION
		-- (2) no edge :SOURCE -> `target`, and `target` is still reachable
		-- under the deletion of every state that is not one of its own
		SELECT
			cr.target
		FROM
			(
				SELECT DISTINCT
					target,
					removed_node,
					removed_sign
				FROM
					constrained_reachable_state
				WHERE
					removed_node != target
			) AS cr
			LEFT JOIN state_count ON state_count.node = cr.target
		WHERE
			NOT EXISTS (
				SELECT
					1
				FROM
					edges
				WHERE
					edges.source = :SOURCE
					AND edges.target = cr.target
			)
		GROUP BY
			cr.target,
			state_count.k
		HAVING
			COUNT(*) = (
				SELECT
					COUNT(*)
				FROM
					removable_states
			) - COALESCE(state_count.k, 0)
	) AS bubble
WHERE
	node != :SOURCE;
