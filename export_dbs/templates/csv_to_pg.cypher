CREATE NODE TABLE Unitigs (node INT PRIMARY KEY, sequence STRING);
CREATE REL TABLE To (FROM Unitigs TO Unitigs, leftsign INT8, rightsign INT8);
CREATE NODE TABLE Annotations (id INT PRIMARY KEY, type STRING, name STRING, fullname STRING);
CREATE REL TABLE HasAnnotation (FROM Unitigs TO Annotations);
CREATE NODE TABLE Colours (id INT PRIMARY KEY, name STRING);
CREATE REL TABLE HasColour (FROM Unitigs TO Colours, abundance INT);
CREATE NODE TABLE GraphInfo (name STRING PRIMARY KEY, k INT);

COPY Unitigs FROM "./:DBNAME_csv/sequences.csv" (header = true);
COPY To FROM "./:DBNAME_csv/edges.csv" (header = true);
COPY Annotations FROM "./:DBNAME_csv/annotation_names.csv" (header = true, parallel = false);
COPY HasAnnotation FROM "./:DBNAME_csv/annotations.csv" (header = true);
COPY Colours FROM "./:DBNAME_csv/color_names.csv" (header = true);
COPY HasColour FROM "./:DBNAME_csv/colors_by_line.csv" (header = true);
COPY GraphInfo FROM "./:DBNAME_csv/graph_info.csv" (header = true);
