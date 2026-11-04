# DuckPGQ integration

## Specification

Add an explicit `duckpgq` engine on DuckDB 2.0.0 and the community
extension at commit `9c11bc192a`. Existing engine implementations stay
unchanged. Only `.duckpgq.sql` files run on this engine.

The separate `.duckpgq` export copies the normalized DuckDB database and
adds its signed vertices, weighted edges and persistent property graph.
State identifiers and edge weights follow the existing CSV export. The
source `.duckdb` file remains unchanged.

Each repetition starts a fresh Python worker, opens the export read-only,
loads the extension and activates its grammar. Timing includes all these
steps, SQL execution, any CSR construction and CSV serialization. Export
and graph metadata creation are outside query timing. Warm-up uses only an
in-memory connection. Existing eviction before each class is retained.

All result columns and multiplicities enter the existing normalization,
sorting and hashing. No comparison column is excluded. Existing process
group timeout handling, OOM detection and error recording apply. No extra
memory or CPU limit is introduced. DuckPGQ's native allocations need not
obey DuckDB's buffer-manager memory limit; a whole-process memory limit
must be applied externally when required.

Tips and simple bubbles use GRAPH_TABLE. Weighted reachability builds a
filtered CSR with a virtual multi-source vertex and uses the extension's
cheapest_path_length (Bellman-Ford). The bicoloured variant is explicitly
named hybrid: GRAPH_TABLE supplies adjacency and the existing DuckDB
recursive algorithm enumerates paths. Native ALL SHORTEST and non-WALK
path enumeration are not implemented by this extension version.

The community artifact fails signature validation with DuckDB's default
key verification. The dedicated worker permits unsigned extensions only
after checking the pinned binary SHA-256. It never downloads extensions
during a benchmark. Version, checksum and settings are recorded.

## Plan and validation

Install a pinned Python environment and platform-specific extension; add
the read-only worker and atomic exporter; connect discovery, execution,
export dependencies and environment records; add four query variants;
compare synthetic signed, weighted, cyclic and disconnected fixtures with
the existing DuckDB implementations. Check full result hashes, read-only
files, errors, timeouts, export dependencies and repeated results. Record
actual validation results here after review.

## Review and validation (Linux amd64)

Upstream source inspected at
`9c11bc192a071c9e44cef16cced90a22d7d7db2c`: the grammar documentation,
read-only persistence tests, path-mode tests and weighted scalar tests.
The binary reports extension version `9c11bc192a` through
`duckdb_extensions()`; the worker checks it as well as the binary hash.

`tools/duckpgq-venv/bin/python utils/check_duckpgq.py` passes 84 full-output
hash comparisons against the actual DuckDB 2.0 CLI, over 21 deterministic
synthetic fixtures. They include empty and edgeless graphs, absent sources,
sparse ids, cycles, signed edges, blocked nodes, multiple endpoints and a
weighted optimum with more hops. Distances also match an independent
Dijkstra oracle, including identical LEFT/RIGHT annotations.

The same check launches `benchmark_test.py` with temporary query/parameter
fixtures and `--no-commit --results-dir`: 16 measurements (four classes,
two engines, two repetitions), no mismatches; version/hash/settings are
present in the environment record. Fresh worker repetition hashes agree.
Read-only writes are refused, the original exports remain byte-identical,
an existing PGQ target is not overwritten, a timeout stops the worker,
SQL errors are classified as ERROR and a forced DuckDB allocation failure
as OOM. Dependency closure and retaining the shared DuckDB export until
PGQ conversion are checked. The timed spans, cold-start path, output
comparison and failure handling follow the specification above.

Installer rerun, Python compilation, shell syntax, config loading, plot
series mapping and `git diff --check` pass. Mypy with silent imported
modules and missing external packages ignored passes on 11 affected
Python modules. The plotting module retains its pre-existing `all_axes`
annotation error (also reproduced on the unchanged HEAD version).
macOS/arm64 runtime and the Grid'5000 full pipeline have not been
executed for this integration.

## Local graph runs (2026-10-27)

The same query implementations were run locally on the annotated Covid
128/512 and human chr1 exports. The published
[report](https://paperman.name/data/duckpgq.html) links the raw time/result
CSVs, environment records, query texts, cgroup counters and source hashes;
[the detailed appendix](https://paperman.name/data/duckpgq-details.html)
retains the full protocol. No query was changed between memory limits.

| Dataset | Cgroup cap | Recorded executions | Failures | Comparable cases with equal full-output hashes |
|---|---:|---:|---|---:|
| Covid 128 and 512 | 8 GiB | 60 | None | 10/10 |
| Human chr1 | 8 GiB | 28 | DuckPGQ simple_bubbles: OOM on repetition 1 | 4/4 |
| Human chr1 | 16 GiB | 28 | DuckPGQ simple_bubbles: TIMEOUT on repetition 1 | 4/4 |

Every configuration scheduled three repetitions with a 60 s query timeout;
a failure stopped its remaining repetitions. Successful outputs also
agreed between the chr1 memory-limit runs. The cgroups had swap disabled
and no CPU quota; both engines reported 12 threads. Their automatic
DuckDB memory_limit changed from 6.3 to 12.7 GiB with the cgroup cap, so
this was not a comparison at a fixed internal buffer limit. The chr1
cgroup counters recorded one OOM kill at 8 GiB and none at 16 GiB; its
peak reached the cap in both cases. The 8 GiB peak includes exports and
the 16 GiB peak includes input hashing, so neither is per-engine RSS.

The 16 GiB run reused the same read-only native exports. Input hashes
were checked before/after measurements. The simple-bubble query remains
a known scaling limitation; increasing the cgroup cap to 16 GiB did not
produce its result within the tested timeout. These local runs did not
exercise the full Grid'5000 export scheduler.
