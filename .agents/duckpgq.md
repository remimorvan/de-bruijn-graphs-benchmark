# DuckPGQ: history

How the engine works is in `.agents/benchmark.md`, `export.md`, `install.md`
and `queries.md`; this file keeps what led there.

## Origin

Charles Paperman's branch `duckpgq_integration` (commit `e6fcb76`,
2026-11-04) added the engine, merged into `code` on 2026-11-07 with these
changes (user decisions):

- It ran each query in a Python worker (DuckDB's Python package), timing
  Python's start and `import duckdb`; the engine now runs on the
  `duckdb-2.0` CLI, as `duckdb20`, with the same resource cap.
- It loaded the extension by path with `allow_unsigned_extensions`, after a
  SHA-256 check; it now loads it by name from a signed install
  (`install.md`).
- Its export copied the whole `.duckdb` and added the PGQ tables; it now
  holds only the tables the queries read.
- Its `bicoloured_bubbles_hybrid.duckpgq.sql` (DuckDB's recursive CTE over a
  `GRAPH_TABLE` adjacency) was dropped, the class declared not expressible
  (`queries.md`), and its checker `utils/check_duckpgq.py` (synthetic
  fixtures compared with DuckDB) dropped too.

## The branch's local runs (2026-10-27)

With the Python worker, before these changes. Report:
<https://paperman.name/data/duckpgq.html>, protocol:
<https://paperman.name/data/duckpgq-details.html>. Three repetitions, 60 s
timeout, cgroups without swap or CPU quota, 12 threads:

| graphs | cgroup cap | failures | equal hashes |
|---|---:|---|---:|
| covid 128 and 512 | 8 GiB | none | 10/10 |
| human chr1 | 8 GiB | DuckPGQ simple bubbles: OOM | 4/4 |
| human chr1 | 16 GiB | DuckPGQ simple bubbles: TIMEOUT | 4/4 |

DuckDB's automatic `memory_limit` followed the cap (6.3 then 12.7 GiB), so
the two chr1 runs did not share an internal buffer limit.
