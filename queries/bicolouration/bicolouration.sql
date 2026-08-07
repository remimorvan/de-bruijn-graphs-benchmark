-- Parametric: substitute <COLOUR_A>/<COLOUR_B> from bicolouration.params.
-- All nodes having both colours (abundance of each strictly positive).
-- Colour names are quoted identifiers (may contain dots). CAST(...AS REAL)
-- is required for DuckDB (VARCHAR export, whose binder rejects "col">=1 on
-- VARCHAR; no-op on SQLite). CAST(name AS INTEGER) makes the output type
-- explicit, since `name` is VARCHAR in DuckDB's export but INT in SQLite's.
SELECT CAST(name AS INTEGER) AS name
FROM colors
WHERE CAST("<COLOUR_A>" AS REAL) >= 1 AND CAST("<COLOUR_B>" AS REAL) >= 1;
