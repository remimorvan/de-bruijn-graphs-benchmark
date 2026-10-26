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
	JOIN nodes AS nodesabove ON aboveleft.target = nodesabove.node
	JOIN nodes AS nodesbelow ON belowleft.target = nodesbelow.node
WHERE
	aboveright.target = belowright.target
	AND aboveleft.rightsign = aboveright.leftsign
	AND belowleft.rightsign = belowright.leftsign
	AND aboveleft.leftsign = belowleft.leftsign
	AND aboveright.rightsign = belowright.rightsign
	AND LENGTH(nodesbelow.sequence) = (
		SELECT
			2 * k - 1
		FROM
			graph_info
	)
	AND LENGTH(nodesabove.sequence) = (
		SELECT
			2 * k - 1
		FROM
			graph_info
	)
	AND aboveleft.source <= aboveright.target
	AND aboveleft.target < belowleft.target
	AND (aboveleft.source, aboveleft.leftsign) <> (aboveleft.target, aboveleft.rightsign)
	AND (aboveleft.source, aboveleft.leftsign) <> (belowleft.target, belowleft.rightsign)
	AND (aboveleft.source, aboveleft.leftsign) <> (aboveright.target, aboveright.rightsign)
	AND (aboveleft.target, aboveleft.rightsign) <> (aboveright.target, aboveright.rightsign)
	AND (belowleft.target, belowleft.rightsign) <> (aboveright.target, aboveright.rightsign);
