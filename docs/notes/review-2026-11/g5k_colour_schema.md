# #4 colour schema: G5k test (grvingt, Nancy)

STATUS: DONE 2026-11-20 06:15; results copied to scratchpad/q4/g5k/. All hashes equal base vs branch; Neo4j 1.1-15x faster; lbug MEMLIMIT in both.

- Dir on Nancy: ~/colour-schema-20261120/{base,branch}/code (git archive of 5629d23 / a51dccd; venv, tools -> ~/de-bruijn-graphs-benchmark/code), config ~/colour-schema-20261120/cs.toml (bicoloured_bubbles; lbug, neo4j; rest = benchmark_full.toml).
- Results: ~/colour-schema-20261120/res-<base|branch>-<graph>/
- Jobs (-S, grvingt, 16 h, --no-commit), largest first:
  7055709 base covid 8192 | 7055710 branch covid 8192
  7055711 base covid 2048 | 7055712 branch covid 2048
  7055713 base chr21      | 7055714 branch chr21
- Compare: export.csv (lbug, neo4j: time, peak RSS), databases.csv (sizes), time.csv/result.csv for bicoloured_bubbles; hashes base vs branch.
