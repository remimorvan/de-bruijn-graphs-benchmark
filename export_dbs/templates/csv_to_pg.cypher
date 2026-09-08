CREATE NODE TABLE Unitigs (name INT PRIMARY KEY<COLORSEQUENCE>, sequence STRING);
CREATE REL TABLE To (FROM Unitigs TO Unitigs, leftsign INT8, rightsign INT8);
CREATE NODE TABLE Annotations (name STRING PRIMARY KEY);
CREATE REL TABLE HasAnnotation (FROM Unitigs TO Annotations);
COPY Unitigs FROM "./<DBNAME>_csv/pg_unitigs.csv" (header = true);
COPY To FROM "./<DBNAME>_csv/pg_to.csv" (header = true);
COPY Annotations FROM "./<DBNAME>_csv/pg_annotations.csv" (header = true);
COPY HasAnnotation FROM "./<DBNAME>_csv/annotations.csv" (header = true);