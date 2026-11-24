COPY (
	SELECT
		n.node,
		n.sequence,
		coalesce(c.colours, []) AS colours,
		coalesce(c.abundances, []) AS abundances
	FROM
		read_csv(':DBNAME_csv/nodes.csv', header = true, delim = ',', quote = '"', escape = '"', all_varchar = true) n
		LEFT JOIN (
			SELECT
				node,
				list(colorid::INTEGER ORDER BY colorid::INTEGER) AS colours,
				list(abundance::INTEGER ORDER BY colorid::INTEGER) AS abundances
			FROM
				read_csv(':DBNAME_csv/colors.csv', header = true, delim = ',', quote = '"', escape = '"', all_varchar = true)
			GROUP BY node
		) c USING (node)
) TO ':OUT' (HEADER);
