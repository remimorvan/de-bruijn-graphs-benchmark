COPY Unitigs FROM ( LOAD FROM "cleaning_dbg_csv/node_data.csv" (header = true)
RETURN name,
	MAX(CASE WHEN key = -1 THEN value END) AS sequence,
	CAST(
		ROUND(CAST(MAX(CASE WHEN key = -10 THEN value END) AS DOUBLE), 0)
	AS INT64) AS color_erroneous,
	CAST(
		ROUND(CAST(MAX(CASE WHEN key = -11 THEN value END) AS DOUBLE), 0)
	AS INT64) AS color_perfect,
	CAST(
		ROUND(CAST(MAX(CASE WHEN key = -13 THEN value END) AS DOUBLE), 0)
	AS INT64) AS color_transcriptome
);
