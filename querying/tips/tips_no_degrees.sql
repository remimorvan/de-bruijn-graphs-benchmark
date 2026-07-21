SELECT COUNT(*) FROM (
	SELECT *
	FROM edges
	GROUP BY source
	HAVING COUNT(target) = 1
);