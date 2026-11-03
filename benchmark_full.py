#!/usr/bin/env python3
"""
The full benchmark, for a whole cluster node (Grid'5000, launched by
benchmark_g5k.oar): runs the queries of the config file's classes and
engines on the graphs given after it, like benchmark_test.py, but builds
what it queries.
Graph by graph, on the node's local disk: copies the vizitig graph from
~/.vizitig, decompressing a .db.gz (source = "export") or builds it (source = "build"), exports
what each engine reads just before its block, and deletes each export
once no later engine reads it.
Each of those steps is timed in export.csv.

Usage: benchmark_full.py CONFIG [GRAPH ...] [--no-commit] [--results-dir DIR] [--not-whole-node]

Config format and output: docs/benchmark.md; internals: .agents/benchmark.md.
"""

import os
import shutil
import sys
from pathlib import Path
from typing import NoReturn

from utils.config import ConfigError, load_config, timeout_problems
from utils.console import bold, dim, format_bytes
from utils.engines import TIGERGRAPH_ENGINES
from utils.execution import warm_up
from utils.full_pipeline import (FullHooks, LocalRoot, local_root_path, local_root_problem, selected_stages,
                                 vizitig_sources, whole_node_problem)
from utils.query_specs import discover_queries
from utils.resource_cap import CGROUP_ROOT, CapError, apply_cap
from utils.tigergraph import CGROUP_PARENT_ENV
from utils.run import Selection, handle_stop_signals, parse_results_flags, run
from utils.run_state import STATE

USAGE = "Usage: benchmark_full.py CONFIG [GRAPH ...] [--no-commit] [--results-dir DIR] [--not-whole-node]"


def fail(message: str) -> NoReturn:
    sys.exit(f"benchmark_full.py: {message}")


def main() -> None:
    handle_stop_signals()
    argv, run_dir, no_commit, scratch_results = parse_results_flags(sys.argv)
    if "OAR_JOB_ID" in os.environ:
        run_dir = run_dir.with_name(f"{run_dir.name}-oar{os.environ['OAR_JOB_ID']}")
    not_whole_node = "--not-whole-node" in argv
    argv = [a for a in argv if a != "--not-whole-node"]
    if len(argv) < 2 or any(a.startswith("-") for a in argv[1:]):
        print(USAGE, file=sys.stderr)
        sys.exit(2)
    try:
        config = load_config(Path(argv[1]), argv[2:])
    except ConfigError as exc:
        fail(str(exc))
    full = config.full
    if full is None:
        fail(f"{config.path} has no [full] table")
    try:
        specs = discover_queries()
    except ValueError as exc:
        fail(str(exc))
    all_classes = sorted({s.queryclass for s in specs})
    unknown = [c for c in config.classes or [] if c not in all_classes]
    if unknown:
        fail(f"unknown query classes: {', '.join(unknown)}")
    problems = timeout_problems(config.timeouts, specs)
    if problems:
        fail(f"{config.path}: class_timeout_min: {'; '.join(problems)}")
    if full.source == "export":
        sources = {g: vizitig_sources(full.vizitig_dir, g) for g in config.graphs}
        missing = [g for g, found in sources.items() if not found]
        if missing:
            fail(f"no vizitig graph in {full.vizitig_dir / 'data'} for {', '.join(missing)}")
        both = [g for g, found in sources.items() if len(found) > 1]
        if both:
            fail(f"both a .db and a .db.gz in {full.vizitig_dir / 'data'} for {', '.join(both)}; keep one")
    if not not_whole_node:
        problem = whole_node_problem()
        if problem is not None:
            fail(f"a full run needs a whole node: {problem} (--not-whole-node to run anyway)")
    root = LocalRoot(local_root_path(full.local_root))
    problem = local_root_problem(root.root)
    if problem is not None:
        fail(problem)

    cap = None
    try:
        if full.memory_gib is not None and full.threads is not None:
            try:
                cap = apply_cap(full.memory_gib, full.threads)
            except (CapError, OSError) as exc:
                fail(f"cannot cap the run at {full.memory_gib} GiB and {full.threads} threads: {exc}")
            print(f"Resource cap: {cap.describe()}")
        if cap is not None and set(config.engines) & set(TIGERGRAPH_ENGINES):
            # TigerGraph's containers are created under the capped cgroup
            parents = {str(path.relative_to(CGROUP_ROOT / controller)) for controller, path in cap.cgroups.items()}
            if len(parents) != 1:
                fail(f"the job's memory and cpuset cgroups differ ({', '.join(sorted(parents))}): "
                     "no single cgroup parent for TigerGraph's containers")
            os.environ[CGROUP_PARENT_ENV] = "/" + parents.pop()
        root.create()
        STATE.db_dir = root.dbs
        print(f"Local root {bold(str(root.root))}: "
              f"{format_bytes(shutil.disk_usage(root.root).free)} free")
        print(dim("Warming up the engines..."))
        warm_up(config.engines)
        print()
        run(Selection(graphs=config.graphs, classes=config.classes or all_classes, engines=config.engines,
                      specs=specs, timeouts=config.timeouts, repeat=config.repeat,
                      evict=config.evict, run_dir=run_dir, scratch_dir=root.scratch,
                      no_commit=no_commit, scratch_results=scratch_results, known_graphs=None,
                      run_fields=[("mode", "full, graphs " + (f"copied from {full.vizitig_dir}"
                                                              if full.source == "export" else "built")),
                                  ("local root", str(root.root)),
                                  ("export timeout", "none" if full.export_timeout_s is None
                                   else f"{full.export_timeout_s / 60:g} min"),
                                  ("export stages", ", ".join(selected_stages(config.engines))),
                                  ("resource cap", "none" if cap is None else cap.describe()),
                                  ("whole node",
                                   "not checked (--not-whole-node)" if not_whole_node else "checked")],
                      storage=[("local root", root.root)], config=config.path, count_before_engines=True),
            FullHooks(full, root, config.builds))
    finally:
        root.destroy()


if __name__ == "__main__":
    main()
