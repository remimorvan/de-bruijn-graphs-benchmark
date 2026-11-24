# Shared context for the review agents

User's goal: "give every engine the chance to show what it's capable of… to some extent. Results show
multiple OOMs between the different engines on the same query/graph, so I don't really care about making
the query 10% faster. I'm rather interested in things like 'you used a one-sided BFS here while a
two-sided one would be better', or 'you're only giving some engine 4GB of RAM while the others have 64GB.'"

Repo: /Users/rmorvan/research/de-bruijn-graphs-benchmark/code (branch `code`). Results worktree:
/Users/rmorvan/research/de-bruijn-graphs-benchmark/results (one dir per run: time.csv, result.csv,
errors.log, export.csv, query/ = queries as run, environment.log, config.toml).
Read first: code/AGENTS.md, docs/engines.md, docs/queries.md, docs/benchmark.md, and the relevant
.agents/*.md (queries.md, benchmark.md, export.md).

Full runs (Grid'5000, capped 64 GiB / 32 threads): results/2026-11-1[12]-*-oar* (one graph each:
covid 128/512/2048/8192/32768, human chr21/chr01, wheat chr2D/chr3B, barley chr1H). Laptop runs:
2026-11-13-17-51-29-UTC, 2026-11-16-14-42-02-UTC (covid 256/2048).

CAVEATS
- Export failures propagate to the queries of that engine (status copied, no query ran):
  covid_032768g: lbug export OOM, virtuoso export TIMEOUT (2h), qlever export TIMEOUT (2h);
  barley_chr1H: duckdb export OOM (57 GB), lbug OOM, virtuoso OOM, qlever OOM (peak RSS 5.6 GB!).
  So covid 32768's lbug/virtuoso/qlever and barley's duckdb*/lbug/virtuoso/qlever query failures are NOT
  query failures. Check export.csv before blaming a query.
- The 11-11/11-12 runs predate query changes: one-sided bicoloured SQL (11-17), two-sided DuckDB
  reachability (11-17), bidirectional Dijkstra .py (11-13), DuckDB exports without keys (later), etc.
  Diff the run's query/ files against current queries/ before blaming a query. `git log` on code
  branch shows the history.

RULES (strict)
- READ-ONLY on the repo and results: no edits, no commits, no builds, no vizitig graph changes, nothing
  under data/ or ~/.vizitig. You may run small experiments only in your own scratch subdir, on
  existing dbs/ exports read-only (dbs/ has covid 256/2048 exports locally, check `ls dbs`), with short
  timeouts; never run the full benchmark; never `sudo purge`.
- Never propose silently: every finding is a proposal for the user. Flag when a proposal would change
  query semantics/output (needs user decision) vs pure plan/config.
- Your output file is a running lab notebook: CREATE IT FIRST with a section skeleton and a
  `STATUS:` line, before any real work. Append after every substantive step (finding, failed idea,
  source checked) and update STATUS. Never hold a result only in context.
- Rank findings by how many failure/timeout cells they could plausibly flip (or how unfair the
  current setup is), NOT by % speedup. Ignore ~10-30% gains. For each finding give: evidence
  (file:line, run, errors.log excerpt), the proposal, whether it is expressible in the engine's own
  language/features, whether it changes semantics, and confidence.
- Things already decided by the user and recorded in .agents/*.md (e.g. "user decision") are not to be
  re-proposed unless you have new evidence; you may note them briefly as "known, decided".
