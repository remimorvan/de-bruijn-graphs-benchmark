-- Parametric query: substitute <COLOUR_A>/<COLOUR_B> from bicolouration.params.
-- All nodes having both colour A and colour B (abundance of each strictly positive).
-- Colour names are quoted identifiers (they may contain dots).
-- CAST(... AS REAL) is required for DuckDB: its export stores columns as VARCHAR
-- (sqlite_all_varchar=true), and DuckDB's binder rejects "col" >= 1 on VARCHAR.
-- The cast is a no-op for correctness on SQLite (same result).
-- CAST(name AS INTEGER) makes the output type explicit rather than incidental:
-- `name` is a VARCHAR in DuckDB's export but an INT in SQLite's, so without
-- this the two engines' raw output would carry different (if often
-- textually-equal) column types.
SELECT CAST(name AS INTEGER) AS name
FROM colors
WHERE CAST("<COLOUR_A>" AS REAL) >= 1 AND CAST("<COLOUR_B>" AS REAL) >= 1;
