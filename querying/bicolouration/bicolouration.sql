-- Parametric query: substitute <COLOUR_A>/<COLOUR_B> from bicolouration.params.
-- All nodes having both colour A and colour B (abundance of each strictly positive).
-- Colour names are quoted identifiers (they may contain dots).
-- CAST(... AS REAL) is required for DuckDB: its export stores columns as VARCHAR
-- (sqlite_all_varchar=true), and DuckDB's binder rejects "col" >= 1 on VARCHAR.
-- The cast is a no-op for correctness on SQLite (same result).
SELECT name
FROM colors
WHERE CAST("<COLOUR_A>" AS REAL) >= 1 AND CAST("<COLOUR_B>" AS REAL) >= 1;
