CREATE NODE TABLE Unitigs (name INT PRIMARY KEY, <COLORSEQUENCE>, sequence STRING);
CREATE REL TABLE To (FROM Unitigs TO Unitigs);
COPY Unitigs FROM "./<DBNAME>_csv/pg_unitigs.csv" (header = true);
COPY To FROM "./<DBNAME>_csv/pg_to.csv" (header = true);