.headers on
.mode csv
.separator "," "\n"
.once ":OUT"
SELECT
	n.node,
	n.sequence,
	'[' || coalesce(group_concat(c.colorid, ', ' ORDER BY c.colorid), '') || ']' AS colours,
	'[' || coalesce(group_concat(c.abundance, ', ' ORDER BY c.colorid), '') || ']' AS abundances
FROM
	nodes n
	LEFT JOIN colors c ON c.node = n.node
GROUP BY
	n.node;
