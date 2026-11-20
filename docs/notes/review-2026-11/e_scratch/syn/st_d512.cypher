CREATE NODE TABLE States (id INT64 PRIMARY KEY, node INT, sign INT8);
COPY States FROM "states.csv" (header = true);
MATCH (s:States) RETURN count(*);
