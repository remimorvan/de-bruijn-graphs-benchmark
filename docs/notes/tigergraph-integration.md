# TigerGraph Community integration

## Removed (2026-11-10)

TigerGraph was removed (user decision): the licence of its Community
edition forbids running or publishing benchmarks. From TigerGraph's
"Enterprise, Enterprise Evaluation, and Community Edition License Agreement"
(https://www.tigergraph.com/license-agreement/, updated 5 March 2026):

```
3(c): You may not (and may not permit any third party to) use any Licensed
Software for any benchmarking purposes including running benchmark tests or
publishing benchmark, performance, or comparison tests or results, in whole
or in part.

3(h): While you may run benchmark testing with the Licensed Software under an
Enterprise License, you may not disclose, publicly display, publish, share or
provide to any third party your benchmark, performance, or comparison tests or
results, in whole or in part. You are not permitted to run, share or publish
benchmark or comparison tests for the Licensed Software with an Enterprise
Evaluation License or the Community Edition License.
```

So even an Enterprise licence would not allow publishing results. Which version of the agreement came with the pinned 4.2.4 image was not
checked.

All TigerGraph code was removed from the `code` branch: engines, exporter,
installer, Docker server and client, full mode's stage and cgroup setup,
`benchmark_g5k.oar`'s Docker setup, `configs/tigergraph.toml`, and its
entries in `plot_results/engines.toml` (recorded runs with TigerGraph times
now plot without them). The last commit with the integration is the parent
of the commit that removed it.
The `.gsql` queries are kept in `queries/_archive/<class>/`. The sections
below describe the integration as it was.

## Specification

Use TigerGraph Community 4.2.4, the latest stable Community release listed
on https://dl.tigergraph.com/ on 21 October 2026. Do not use the 4.3 release
candidate or a floating `latest` image. Pin the Docker image digest.

Export from the same SQLite/CSV snapshot as the other engines. Keep unitig,
state, annotation, colour and graph metadata ids unchanged. Signed states
are `2 * node + (sign == -1)`, and a transition's weight is the target
unitig's length minus `k - 1`. Reverse traversal edges are physical indexes,
not additional logical transitions. Compiling installed GSQL queries is
part of export, outside query timing.

CSV fields are converted to JSON lines for bulk loading. Live checks found
that 4.2.4's bulk JSON loader retains escapes in string values. Attributes
containing quotes, backslashes or control characters are therefore restored
through batched JSON upserts during export. The CSV values remain the
source of truth; request parameters use their original values. Vertex and
edge counts are checked before installing queries. Installation, conversion,
restoration and validation are all included in export time.

Support tips, simple bubbles and reachability between annotations. Preserve
the result columns, integer values and duplicate multiplicities of the
existing implementations. Do not change existing query algorithms.
Bicoloured bubbles were added on 2026-11-09 (`bicoloured_bubbles.gsql`),
once the class had its `.params` and a `.py` baseline. Both modes
return the same rows as sqlite3, duckdb20 and nx_sqlite_signed on covid
128 and 512 (10 rows each; Nancy, 2026-11-09).

Two engines share each `.gsql` source: `tigergraph` runs installed compiled
queries, and `tigergraph_interpreted` submits anonymous `INTERPRET QUERY`
source on every call. `INSTALL QUERY` is ahead-of-time compilation, not a
JIT compilation on every request. Interpretation is included in timing;
installation is included in export. Both modes use the same recorder and
are compared with each other and with the existing engines.

Time a fresh Python standard-library HTTP client, including startup,
request, response transfer and CSV encoding. Exclude server startup and
result sorting/hashing, as for Neo4j. Restart the server before each query
(file and parameter row; before each class until 2026-11-07), and use the existing OS cache eviction after startup. TigerGraph
initializes its services before timing and may populate internal graph
memory. OS eviction does not clear that memory. The proportion of the
graph resident in RAM is not measured; do not claim a cold-data comparison.
Repetitions keep the server running. Do not run untimed graph queries before a measurement.

Apply the benchmark deadline to the client and a server timeout to every
request. On client timeout, failure or interruption, stop the isolated
container before proceeding, ensuring no server-side query survives.
Preserve TIMEOUT, OOM, DISKFULL, ERROR and SKIPPED recording. Do not report
the HTTP client's RSS as database memory. Record the exact image and
container resource configuration. No extra memory cap is imposed, matching
the uncapped CLI engines; Neo4j sizes its separate heap/page-cache budget
from available memory and records it.

All persistent database files must live under `$DBG_DBS_DIR` (on the node's
local disk in full mode). Containers are temporary, labelled, isolated per
export/run, and removed on exit. Never use or replace existing containers.
Require a local Linux x86-64 Docker daemon; Docker Desktop and remote
daemons do not share the benchmark's filesystem/cache semantics.

`benchmark_g5k.oar` ensures the pinned image is installed on the execution
node before launching the benchmark when either mode is selected. An image
installed on a frontend is not automatically available in a compute node's
Docker daemon. This setup is outside export and query timing. Direct runs
must run `bash install/tigergraph.sh` on their execution host first; runtime
containers use `--pull=never`.

Normal exit, timeout and handled interruption remove the server container.
A SIGKILL or machine/job failure can leave a container running, as with
the existing Neo4j server lifecycle. Benchmark startup reports any already
running containers carrying this integration's label, and opening an export
still owned by a container is refused. Inspect them with
`docker ps -a --filter label=org.dbgbench.tigergraph=true` before reusing
the machine for measurements.

## Plan and review

1. Resolve the pinned image and validate its lifecycle on synthetic data.
2. Add schema/loading, installed queries, export and cleanup integration.
3. Add discovery, execution, cancellation, environment and plot support.
4. Compare every supported query with SQLite on synthetic signed graphs,
   including loops, opposite signs, duplicate projections, blocked
   endpoints, unreachable annotations and zero-edge reachability.
5. Exercise missing exports, failed startup, timeout and malformed replies;
   verify repetitions and hashes use the existing recorder.
6. Review timing spans, startup/cache differences, cancellation, resource
   reporting and full-mode local paths before considering measurements usable.

## Validation performed

On native Linux x86-64 with Docker and the pinned Community 4.2.4 image:

- 12 standard-library unit tests pass, covering discovery, shared export
  selection, response validation, duplicate rows, parameter encoding,
  escaped strings, readiness, stale/missing exports, startup cleanup,
  timeout recording and graph-file eviction selection.
- The live synthetic fixture has 12 unitigs and 21 signed transitions.
  Both modes match SQLite in 22 direct result-and-hash comparisons: tips,
  simple bubbles and nine reachability cases, including opposite signs,
  blocked paths/endpoints, zero-edge paths, missing annotations,
  disconnected endpoints and quoted multiline labels.
- The actual benchmark runner completed 60 successful measurements
  (three engines, ten cases, two repetitions), with no result mismatches.
  These are correctness/recording checks, not performance results: the run
  exposed cache traversal of service files, which was subsequently fixed.
- The final targeted cache check covered 636 regular graph files with no
  eviction errors. A real long-running interpreted query then recorded
  TIMEOUT, stopped repetitions and removed the server container. This
  confirms cancellation independently of the HTTP client's termination.
- Python compilation, shell syntax checks and `git diff --check` pass.
  The installer also succeeds with an already cached image.

Reproduce with a local Docker daemon accessible to your user:

```
bash install/tigergraph.sh
python3 -m unittest discover -s tests -v
python3 tests/check_tigergraph_live.py --runner --timeout-check
```

The live checker prints and retains its temporary fixtures and results.
No project genome data or vizitig graph is modified. Grid'5000 deployment,
large biological graphs and rootless Docker have not been validated here.

## Sources

- https://www.tigergraph.com/docs/tigergraph-server/4.2/release-notes/
- https://www.tigergraph.com/docs/tigergraph-server/4.2/getting-started/docker
- https://www.tigergraph.com/docs/gsql-ref/4.2/ddl-and-loading/defining-a-graph-schema
- https://www.tigergraph.com/docs/tigergraph-server/4.2/api/

## Pipeline integration review, 23 October 2026

Rebase target: `origin/code` at `5e3ab41`. Preserve upstream's dynamic
Neo4j memory sizing and its refusal to measure alongside orphaned servers.
Apply the same refusal to labelled TigerGraph benchmark containers.

TigerGraph uses the existing OS eviction code, with its graph data files
supplied through `engine_data_files`, like the other engines. No separate
cache subsystem, in-container eviction or new warm-up policy is added.
The live-store permission/disappearance warnings observed in exploratory
runs remain reported by the common mechanism. They are not suppressed or
relabelled as guaranteed cold measurements.

Prepare a ten-minute, five-repetition comparison config with the existing
SQL, Cypher and NetworkX engines plus both TigerGraph modes. Require only
the selected engines' dependencies in the OAR launcher. Keep installation
outside query/export timing and retain source snapshots, query hashes,
results hashes, failures, local-disk checks and whole-node checks.
Validate the full export pipeline on a temporary biological graph and
exercise timeout/cancellation on synthetic data before reporting readiness.
Grid'5000 Docker availability remains an execution-host prerequisite, not
a claim established by local validation.


## Measurement verdict

The previous biological runs are exploratory. The runner currently times
CLI process startup plus the query, and a fresh TigerGraph HTTP client
against a server initialized outside timing. It requests OS eviction once
per query class, then repeats without eviction. It neither quantifies graph
residency nor resets internal server data caches. A five-repetition median
therefore does not establish either a uniformly cold comparison or a
controlled warmed-up comparison. Fixing export/lifecycle issues does not remove that methodological
difference.

The existing server-ready latency metric is legitimate when stated as
such: client included, service initialization excluded, OS eviction per
class, first repetition included in the median. This is the existing
Neo4j protocol, not a new TigerGraph-only timing policy. For publication,
state that metric explicitly and calibrate the first/subsequent passages
and server memory/cache behaviour. Startup-plus-first-query and controlled
warm steady state are optional additional scenarios, not prerequisites
for all valid measurements. This review preserves the existing timing
protocol rather than silently changing it.

The current implementation is intended to be technically integrated, not
to certify the existing timings as unbiased. No scientific query algorithm
has been changed during this review.

## Prepared campaign

Use `configs/tigergraph.toml` with graph names on the command line. It
selects the four classes and eight engines (SQLite, DuckDB,
LadybugDB, Neo4j, both NetworkX/SQLite backends, and both TigerGraph modes),
600 seconds per execution and five repetitions. Compilation is ahead of
time during export, not JIT compilation inside a query measurement.

After installing the dependencies on the frontend, submit one whole-node
job per graph, for example:

```
oarsub -l host=1,walltime=48:00:00 -S "./benchmark_g5k.oar configs/tigergraph.toml human_chr21_k31_f1 --no-commit"
```

Use the same command with `human_chr01_k31_f1` for chr1. The 48-hour
reservation covers the query-only worst case of 34 implementations/cases
times five successful repetitions just below 600 seconds (28 h 20 min),
plus exports and server restarts. The default 16-hour walltime is not an
upper bound for this expanded matrix; checkpoint interruption still keeps
the completed rows. Actual runtimes should be calibrated first. This
estimate predates `bicoloured_bubbles` in the config.

The execution node needs a native local Linux x86-64 Docker daemon
accessible to the user; the launcher installs/checks the pinned image on
that node. This prerequisite and rootless Docker still require Grid'5000
validation. Do not treat a laptop run with `--not-whole-node` as a final
whole-node measurement. Commit/review the code and record the pinned
vizitig environment before a reproducible performance campaign; this
working branch remains uncommitted as requested by repository policy.

Virtuoso is not selected: its existing full-pipeline output callback has
an incompatible signature (`_virtuoso_db` takes one argument, stages pass
two), and its paths/engine-stage mapping need separate review. Global mypy
also reports existing Virtuoso/RDF/plot errors and scans ignored local
scratch scripts. The new TigerGraph files are checked separately.


The independent review also identified the HTTP response-size limit and
the cleanup-failure recording path. Record the actual
`GSQL.QueryResponseMaxSizeByte` at every server start; unlike CLI output,
HTTP output has a separate cap and a cap rejection remains ERROR. Do not
silently raise it. If cleanup fails after a failed request, record the
original TIMEOUT/OOM/ERROR, log CLEANUP and abort the run rather than
continuing beside potentially active server work.

## Independent methodology audit

A second agent compared the worktree with both the original `code` base
`a548c27` and the rebased `origin/code` `5e3ab41`, read-only. It found no
general drift in timing spans, repetition policy or shared recording.
Server initialization outside timing and the surviving internal cache
were already documented for Neo4j in the base branch. TigerGraph extends
that policy; claims of uniformly cold data or fully resident graphs would
be unsupported. NetworkX's RAM copy, unlike server initialization, remains
inside its existing timed process. Keep those architectural differences
explicit when interpreting results.

The review's concrete new issues were the response-size cap and failure
recording when cleanup raises; both now have explicit handling. Server
memory peaks remain unmeasured. A GPE death without an explicit memory
error can be recorded as ERROR, not reliably OOM. Do not infer a cause
without evidence or promise exhaustive OOM classification.

Configs without an `engines` list select all registered engines and now
include TigerGraph: they require Docker and the pinned image. Use an
explicit engine list to exclude it. The rebase also changes Neo4j's memory
budget from fixed values to upstream's dynamic sizing; results made with
those different budgets are not directly interchangeable.


## Final verification after removing the extra cache mechanism

The in-container eviction experiment and its dedicated tests were removed
at the author's request. `choose_eviction`, `evict`, `execute`,
`save_result` and `finalize` are textually identical to `origin/code`
`5e3ab41`. TigerGraph only supplies its regular graph-file paths to the
common eviction mechanism. The independent agent verified this again.
No query algorithm/source was changed during this review; the three GSQL
sources match the pre-rebase backup byte for byte.

- 16 unit tests pass, including OAR dependency selection, orphan refusal,
  preservation of failed-query rows on cleanup errors, and ownership
  restoration after interrupted shutdown.
- New/changed TigerGraph and prerequisite modules pass targeted mypy;
  Python compilation, shell syntax and diff whitespace checks pass.
  Global mypy remains affected by existing Virtuoso/RDF/plot issues and
  ignored local scratch scripts, described above.
- 22 direct synthetic comparisons and 60 runner measurements agree after
  rebase. That intermediate check exposed an optional-directory warning
  in the subsequently removed helper; it is not a performance result.
- With only the common cache mechanism restored, the live timeout check
  covered 604 regular files without eviction errors, recorded TIMEOUT,
  stopped repetitions and removed the server container.
- The full pipeline on the temporary six-genome COVID graph completed
  all selected exports and 68 successful measurements: eight engines,
  three classes, two annotation parameter cases, two repetitions (Neo4j
  has two reachability implementations). No errors, result mismatches or
  eviction warnings; normal deletion succeeded.
- Existing biological-run data is accepted by the normal plot pipeline;
  the two TigerGraph series are recognised and all three figures render.

Full correctness run:
`dbs/tigergraph-review-jtf1vuj9/results/2026-10-23-13-34-24-UTC/`.
Review logs: `dbs/tigergraph-review-jtf1vuj9/review/` (both gitignored).
These checks are local integration validation, not new final performance
measurements or Grid'5000 validation. Old biological results are retained.
A pre-rebase stash is retained as a recovery copy. No commit or push was
made; the feature branch is based on `5e3ab41` with reviewable working-tree
changes.
