SELECT
	source
FROM
	edges
GROUP BY
	source
HAVING
	COUNT(target) = 1;
