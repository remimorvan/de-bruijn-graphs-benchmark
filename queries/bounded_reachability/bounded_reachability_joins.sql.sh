#! /bin/bash
set -euo pipefail

# ---
# Generates a JOIN-ONLY bounded-reachability query (no recursive CTE).
# Usage: bounded_reachability_joins.sql.sh <SOURCE> <MAXDIST>
# Emits SQL returning each reachable node with its minimum distance, as a
# UNION ALL over chains of d edge self-joins for d = 0..MAXDIST (join count
# grows with MAXDIST). Enumerates *walks* (nodes may repeat), so it blows up
# quickly with MAXDIST -- the intended contrast to the recursive-CTE version.
# Each consecutive pair in the chain is additionally joined on strand
# consistency (e{j-1}.rightsign = e{j}.leftsign, or either NULL as a
# wildcard) so the chain is a directed path per queries/queries.md's "On
# directed paths", not just a walk over the raw edge relation.
# ---

SOURCE="$1"
MAXDIST="$2"

printf 'SELECT node, MIN(dist) FROM (\n'
for (( d=0; d<=MAXDIST; d++ )); do
	(( d > 0 )) && printf '\tUNION ALL\n'
	if (( d == 0 )); then
		printf '\tSELECT %s AS node, 0 AS dist\n' "$SOURCE"
	else
		# Chain of d edges: e1 JOIN e2 ON e1.target=e2.source (+ sign) JOIN ... JOIN ed.
		fromclause="edges e1"
		for (( j=2; j<=d; j++ )); do
			prev=$(( j - 1 ))
			fromclause+=" JOIN edges e$j ON e$prev.target = e$j.source"
			fromclause+=" AND (e$prev.rightsign = e$j.leftsign OR e$prev.rightsign IS NULL OR e$j.leftsign IS NULL)"
		done
		printf '\tSELECT e%d.target AS node, %d AS dist FROM %s WHERE e1.source = %s\n' \
		    "$d" "$d" "$fromclause" "$SOURCE"
	fi
done
printf ') GROUP BY node;\n'
