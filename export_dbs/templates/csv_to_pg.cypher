CREATE NODE TABLE Unitigs (node INT PRIMARY KEY, sequence STRING);
CREATE NODE TABLE States (id INT64 PRIMARY KEY, node INT, sign INT8);
CREATE REL TABLE Of (FROM States TO Unitigs);
CREATE REL TABLE To (FROM States TO States, weight INT);
CREATE NODE TABLE Annotations (id INT PRIMARY KEY, type STRING, name STRING, fullname STRING);
CREATE REL TABLE HasAnnotation (FROM Unitigs TO Annotations);
CREATE NODE TABLE Colours (id INT PRIMARY KEY, name STRING);
CREATE REL TABLE HasColour (FROM Unitigs TO Colours, abundance INT);
CREATE NODE TABLE GraphInfo (name STRING PRIMARY KEY, k INT);

COPY Unitigs FROM "./:DBNAME_csv/nodes.csv" (header = true);
COPY States FROM "./:DBNAME_csv/states.csv" (header = true);
COPY Of FROM "./:DBNAME_csv/state_unitigs.csv" (header = true);
COPY To FROM "./:DBNAME_csv/signed_edges.csv" (header = true);
COPY Annotations FROM "./:DBNAME_csv/annotation_names.csv" (header = true, parallel = false);
COPY HasAnnotation FROM "./:DBNAME_csv/annotations.csv" (header = true);
COPY Colours FROM "./:DBNAME_csv/color_names.csv" (header = true);
COPY HasColour FROM "./:DBNAME_csv/colors.csv" (header = true);
COPY GraphInfo FROM "./:DBNAME_csv/graph_info.csv" (header = true);
