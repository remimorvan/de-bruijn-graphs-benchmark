-- Parametric query: substitute <COLOUR_A>/<COLOUR_B> from bicolouration.params.
-- All nodes having both colour A and colour B (abundance of each strictly positive).
-- Colour names are quoted identifiers (they may contain dots).
SELECT name
FROM colors
WHERE "<COLOUR_A>" >= 1 AND "<COLOUR_B>" >= 1;
