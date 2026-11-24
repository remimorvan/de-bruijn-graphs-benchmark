CREATE NODE TABLE Unitigs (node INT PRIMARY KEY, sequence STRING, colours INT32[]);
COPY Unitigs FROM "/private/tmp/claude-501/-Users-rmorvan-research-de-bruijn-graphs-benchmark-code/992fbf47-82bb-475f-adce-7ef4c9c5931a/scratchpad/review/e_scratch/unitigs_list.csv" (header = true);
MATCH (u:Unitigs) RETURN sum(size(u.colours));
