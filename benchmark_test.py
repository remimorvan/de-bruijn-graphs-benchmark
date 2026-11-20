#!/usr/bin/env python3
"""
The test benchmark, for a laptop: runs the selected .sql/.cypher/.py/.sparql/.dl
queries of queries/ against graphs already exported into dbs/ ($DBG_DBS_DIR), on the
selected engines among sqlite3, duckdb15, duckdb20, duckpgq, lbug, neo4j,
nx_sqlite_signed, nx_sqlite_signed_ram, virtuoso, qlever, souffle and
souffle_interpreted, and records
timings, per-experiment row counts and output hashes, the queries as they were
run, and cross-engine mismatches.
Graphs, classes and engines are picked interactively, or read from a config
file and, for the graphs, the command line. Each run writes to its own ../results/<YYYY-MM-DD-HH-MM-SS-UTC>
directory, named after the time the run started; --results-dir sends one
run's output elsewhere instead.

Usage: benchmark_test.py timeout_min [--repeat N] [--no-evict] [--no-commit]
                          [--results-dir DIR] [--docker]
       benchmark_test.py --config FILE [GRAPH ...] [--no-commit] [--results-dir DIR] [--docker]

--docker runs virtuoso in its Docker container (export_dbs/create_virtuoso_containers.py)
rather than from tools/ (install/virtuoso.sh).

Full reference (flag semantics, config format, run directory layout, .params
file format) is in docs/benchmark.md and .agents/benchmark.md.
"""

import math
import sys
from pathlib import Path

from utils.config import ConfigError, load_config, timeout_problems
from utils.console import dim, interactive_select
from utils.engines import ALL_ENGINES, SIGNED_SQLITE_SUFFIX
from utils.execution import warm_up
from utils.query_specs import discover_queries
from utils.run import Selection, extract_valued_flag, parse_results_flags, run
from utils.run_state import CODE_DIR as HERE, STATE, Timeouts

# Where each experiment's raw output is captured, inside the run directory
# and deleted once the run ends.
SCRATCH_DIRNAME = ".scratch"


def _parse_positive_int(value: str, flag: str) -> int:
    try:
        n = int(value)
    except ValueError:
        print(f"benchmark_test.py: {flag} must be an integer, got '{value}'", file=sys.stderr)
        sys.exit(2)
    if n <= 0:
        print(f"benchmark_test.py: {flag} must be positive, got '{value}'", file=sys.stderr)
        sys.exit(2)
    return n


def discover_graphs() -> list[str]:
    return sorted(p.name[: -len(".sqlite")] for p in STATE.db_dir.glob("*.sqlite")
                  if not p.name.endswith(SIGNED_SQLITE_SUFFIX))


def main() -> None:
    argv, run_dir, no_commit, scratch_results = parse_results_flags(sys.argv)
    argv, config_arg = extract_valued_flag(argv, "--config")
    docker = "--docker" in argv
    argv = [a for a in argv if a != "--docker"]
    measuring_flags = [a for a in argv if a in ("--no-evict", "--repeat")]
    usage = (f"Usage: {argv[0]} timeout_min [--repeat N] [--no-evict] [--no-commit] "
             f"[--results-dir DIR] [--docker]\n       {argv[0]} --config FILE [GRAPH ...] [--no-commit] "
             f"[--results-dir DIR] [--docker]")
    try:
        specs = discover_queries()
    except ValueError as exc:
        sys.exit(f"benchmark_test.py: {exc}")
    all_classes = sorted({s.queryclass for s in specs})
    all_graphs = discover_graphs()

    if config_arg is not None:
        flags = measuring_flags or [a for a in argv[1:] if a.startswith("-")]
        if flags:
            print(f"benchmark_test.py: with --config, what is measured comes from the file and the graphs only; "
                  f"unexpected argument '{flags[0]}'", file=sys.stderr)
            print(usage, file=sys.stderr)
            sys.exit(2)
        config_path = Path(config_arg)
        try:
            config = load_config(config_path, argv[1:])
        except ConfigError as exc:
            sys.exit(f"benchmark_test.py: {exc}")
        missing = [g for g in config.graphs if g not in all_graphs]
        unknown = [c for c in config.classes or [] if c not in all_classes]
        if missing:
            sys.exit(f"benchmark_test.py: graphs not in {STATE.db_dir}: {', '.join(missing)}")
        if unknown:
            sys.exit(f"benchmark_test.py: unknown query classes: {', '.join(unknown)}")
        problems = timeout_problems(config.timeouts, specs)
        if problems:
            sys.exit(f"benchmark_test.py: {config_path}: class_timeout_min: {'; '.join(problems)}")
        graphs, classes, engines = config.graphs, config.classes or all_classes, config.engines
        timeouts, repeat, evict = config.timeouts, config.repeat, config.evict
        config_file: Path | None = config_path
    else:
        evict = "--no-evict" not in argv
        argv = [a for a in argv if a != "--no-evict"]
        argv, repeat_arg = extract_valued_flag(argv, "--repeat")
        if len(argv) > 2:
            print(f"benchmark_test.py: unexpected argument '{argv[2]}' -- the db and queries "
                  f"directories are fixed at {HERE}; use --results-dir to send the "
                  "results elsewhere", file=sys.stderr)
            print(usage, file=sys.stderr)
            sys.exit(2)
        if len(argv) < 2:
            print(usage, file=sys.stderr)
            sys.exit(2)
        try:
            timeout_min = float(argv[1])
        except ValueError:
            timeout_min = math.nan
        if not math.isfinite(timeout_min) or timeout_min <= 0:
            print(f"benchmark_test.py: timeout_min must be a positive number, got '{argv[1]}'", file=sys.stderr)
            sys.exit(2)
        timeouts = Timeouts(timeout_min * 60)
        repeat = _parse_positive_int(repeat_arg, "--repeat") if repeat_arg is not None else 1
        graphs = interactive_select("Select databases (graphs) to run", all_graphs)
        classes = interactive_select("Select query classes to run", all_classes)
        engines = interactive_select("Select engines to run", list(ALL_ENGINES))
        config_file = None

    # multi-threaded Soufflé crashes now and then on Apple M (.agents/benchmark.md)
    STATE.souffle_threads = 1
    print(dim("Warming up the engines..."))
    warm_up(engines, docker)
    print()
    run(Selection(graphs=graphs, classes=classes, engines=engines, specs=specs, timeouts=timeouts,
                  repeat=repeat, evict=evict, run_dir=run_dir,
                  scratch_dir=run_dir / SCRATCH_DIRNAME, no_commit=no_commit,
                  scratch_results=scratch_results, known_graphs=all_graphs, config=config_file,
                  virtuoso_docker=docker))


if __name__ == "__main__":
    main()
