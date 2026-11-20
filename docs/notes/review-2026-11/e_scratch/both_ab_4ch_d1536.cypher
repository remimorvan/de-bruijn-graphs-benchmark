CREATE NODE TABLE Unitigs (node INT PRIMARY KEY, sequence STRING);
CREATE NODE TABLE Colours (id INT PRIMARY KEY, name STRING);
COPY Unitigs FROM "/Users/rmorvan/research/de-bruijn-graphs-benchmark/code/dbs/covid_002048g_k31_f1_csv/nodes.csv" (header = true);
COPY Colours FROM "/Users/rmorvan/research/de-bruijn-graphs-benchmark/code/dbs/covid_002048g_k31_f1_csv/color_names.csv" (header = true);
CREATE REL TABLE HasColour (FROM Unitigs TO Colours , abundance INT);
COPY HasColour FROM "/private/tmp/claude-501/-Users-rmorvan-research-de-bruijn-graphs-benchmark-code/992fbf47-82bb-475f-adce-7ef4c9c5931a/scratchpad/review/e_scratch/chunk_aa.csv /private/tmp/claude-501/-Users-rmorvan-research-de-bruijn-graphs-benchmark-code/992fbf47-82bb-475f-adce-7ef4c9c5931a/scratchpad/review/e_scratch/chunk_ab.csv /private/tmp/claude-501/-Users-rmorvan-research-de-bruijn-graphs-benchmark-code/992fbf47-82bb-475f-adce-7ef4c9c5931a/scratchpad/review/e_scratch/chunk_ac.csv /private/tmp/claude-501/-Users-rmorvan-research-de-bruijn-graphs-benchmark-code/992fbf47-82bb-475f-adce-7ef4c9c5931a/scratchpad/review/e_scratch/chunk_ad.csv " (header = true);
MATCH ()-[h:HasColour]->() RETURN count(*);
