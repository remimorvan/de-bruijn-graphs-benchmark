CREATE NODE TABLE States (id INT64 PRIMARY KEY, node INT, sign INT8);
CREATE REL TABLE To (FROM States TO States, weight INT) WITH (storage_direction='fwd');
COPY States FROM "states.csv" (header = true);
COPY To FROM "to.csv" (header = true);
MATCH (s:States) RETURN count(*);
