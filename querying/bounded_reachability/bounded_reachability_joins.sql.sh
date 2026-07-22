#! /bin/bash
set -euo pipefail

# ---
# Generates a JOIN-ONLY bounded-reachability query (no recursive CTE).
# Usage: bounded_reachability_joins.sql.sh <START> <K>
#   <START>: id of the source node S.
#   <K>:     maximum distance (inclusive).
#
# Emits, on stdout, the SQL that returns each reachable node with its minimum
# distance, as a UNION ALL over chains of d edge self-joins for d = 0..K:
# level d follows exactly d edges from <START>. The number of joins therefore
# grows with <K> (level d has d-1 joins; K levels in total).
#
# This enumerates *walks* (nodes may repeat along a chain), so unlike the
# recursive-CTE version it does not dedup between levels and blows up quickly
# with K -- which is precisely what makes it an interesting benchmark contrast.
# ---

START="$1"
K="$2"

printf 'SELECT node, MIN(dist) FROM (\n'
for (( d=0; d<=K; d++ )); do
	(( d > 0 )) && printf '\tUNION ALL\n'
	if (( d == 0 )); then
		printf '\tSELECT %s AS node, 0 AS dist\n' "$START"
	else
		# Chain of d edges: e1 JOIN e2 ON e1.target=e2.source JOIN ... JOIN ed.
		fromclause="edges e1"
		for (( j=2; j<=d; j++ )); do
			fromclause+=" JOIN edges e$j ON e$(( j-1 )).target = e$j.source"
		done
		printf '\tSELECT e%d.target AS node, %d AS dist FROM %s WHERE e1.source = %s\n' \
			"$d" "$d" "$fromclause" "$START"
	fi
done
printf ') GROUP BY node ORDER BY MIN(dist);\n'
