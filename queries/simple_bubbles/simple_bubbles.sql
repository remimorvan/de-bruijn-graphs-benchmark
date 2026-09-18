-- Simple bubbles correspond to a single-base mutation
-- i.e. there are paths x -> y -> z and x -> y' -> z
--       y
--     ↗   ↘
--   x       z
--     ↘   ↗
--       y'
-- where y < y' both have size (2k-1).
SELECT
	aboveleft.source AS source,
	aboveright.target AS target,
	aboveleft.target AS firstpath,
	belowleft.target AS secondpath
FROM
	edges AS aboveleft
	JOIN edges AS aboveright ON aboveleft.target = aboveright.source
	JOIN edges AS belowleft ON belowleft.source = aboveleft.source
	JOIN edges AS belowright ON belowleft.target = belowright.source
	JOIN sequences AS sequencesabove ON aboveleft.target = sequencesabove.node
	JOIN sequences AS sequencesbelow ON belowleft.target = sequencesbelow.node
WHERE
	aboveright.target = belowright.target
	AND aboveleft.rightsign = aboveright.leftsign
	AND belowleft.rightsign = belowright.leftsign
	AND aboveleft.leftsign = belowleft.leftsign
	AND aboveright.rightsign = belowright.rightsign
	AND LENGTH(sequencesbelow.sequence) = (SELECT 2 * k - 1 FROM graph_info)
	AND LENGTH(sequencesabove.sequence) = (SELECT 2 * k - 1 FROM graph_info)
	AND aboveleft.target < belowleft.target;
