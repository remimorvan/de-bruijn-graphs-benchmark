COPY (
	SELECT
		n.node AS "node:ID(Unitigs){id-type:long}",
		n.sequence,
		coalesce(c.colours, '') AS "colours:int[]",
		coalesce(c.abundances, '') AS "abundances:int[]"
	FROM
		read_csv(':DBNAME_csv/nodes.csv', header = true, delim = ',', quote = '"', escape = '"', all_varchar = true) n
		LEFT JOIN (
			SELECT
				node,
				array_to_string(list(colorid ORDER BY colorid::INTEGER), ';') AS colours,
				array_to_string(list(abundance ORDER BY colorid::INTEGER), ';') AS abundances
			FROM
				read_csv(':DBNAME_csv/colors.csv', header = true, delim = ',', quote = '"', escape = '"', all_varchar = true)
			GROUP BY node
		) c USING (node)
) TO ':OUT/unitigs.csv' (HEADER);

COPY (
	SELECT
		id AS "id:ID(States){id-type:long}",
		node AS "node:long",
		sign AS "sign:int"
	FROM
		read_csv(':DBNAME_csv/states.csv', header = true, delim = ',', quote = '"', escape = '"', all_varchar = true)
) TO ':OUT/states.csv' (HEADER);

COPY (
	SELECT
		id AS ":START_ID(States)",
		node AS ":END_ID(Unitigs)"
	FROM
		read_csv(':DBNAME_csv/state_unitigs.csv', header = true, delim = ',', quote = '"', escape = '"', all_varchar = true)
) TO ':OUT/of.csv' (HEADER);

COPY (
	SELECT
		source AS ":START_ID(States)",
		target AS ":END_ID(States)",
		weight AS "weight:int"
	FROM
		read_csv(':DBNAME_csv/signed_edges.csv', header = true, delim = ',', quote = '"', escape = '"', all_varchar = true)
) TO ':OUT/to.csv' (HEADER);

COPY (
	SELECT
		id AS "id:ID(Annotations){id-type:long}",
		type,
		name,
		fullname
	FROM
		read_csv(':DBNAME_csv/annotation_names.csv', header = true, delim = ',', quote = '"', escape = '"', all_varchar = true)
) TO ':OUT/annotations.csv' (HEADER);

COPY (
	SELECT
		node AS ":START_ID(Unitigs)",
		annotationid AS ":END_ID(Annotations)"
	FROM
		read_csv(':DBNAME_csv/annotations.csv', header = true, delim = ',', quote = '"', escape = '"', all_varchar = true)
) TO ':OUT/has_annotation.csv' (HEADER);

COPY (
	SELECT
		id AS "id:ID(Colours){id-type:long}",
		name
	FROM
		read_csv(':DBNAME_csv/color_names.csv', header = true, delim = ',', quote = '"', escape = '"', all_varchar = true)
) TO ':OUT/colours.csv' (HEADER);

COPY (
	SELECT
		name AS "name:ID(GraphInfo)",
		k AS "k:int"
	FROM
		read_csv(':DBNAME_csv/graph_info.csv', header = true, delim = ',', quote = '"', escape = '"', all_varchar = true)
) TO ':OUT/graph_info.csv' (HEADER);
