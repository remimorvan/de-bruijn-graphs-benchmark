CREATE NODE TABLE Unitigs (node INT PRIMARY KEY, sequence STRING);
CREATE NODE TABLE Colours (id INT PRIMARY KEY, name STRING);
COPY Unitigs FROM "/Users/rmorvan/research/de-bruijn-graphs-benchmark/code/dbs/covid_002048g_k31_f1_csv/nodes.csv" (header = true);
COPY Colours FROM "/Users/rmorvan/research/de-bruijn-graphs-benchmark/code/dbs/covid_002048g_k31_f1_csv/color_names.csv" (header = true);
CREATE REL TABLE HasColour (FROM Unitigs TO Colours , abundance INT) WITH (storage_direction='fwd');
COPY HasColour FROM "/Users/rmorvan/research/de-bruijn-graphs-benchmark/code/dbs/covid_002048g_k31_f1_csv/colors.csv" (header = true);
MATCH ()-[h:HasColour]->() RETURN count(*);
