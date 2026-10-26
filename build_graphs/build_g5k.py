#!/usr/bin/env python3
"""
Builds the vizitig graphs of a config file one after the other, on the
node's local disk (local_root), and moves each one's .db, compressed into a
.db.gz, and .<graph>.log into <vizitig_dir>/data (default ~/.vizitig/data),
leaving its k-mer index behind. A graph already there (.db or .db.gz) is
skipped. Launched by build_g5k.oar.

Usage: build_g5k.py CONFIG

Config format: docs/benchmark.md.
"""

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from utils.config import Build, ConfigError, load_build_config
from utils.console import bold, dim, format_ms, green, red, yellow
from utils.execution import stop_group
from utils.full_pipeline import STOP_GRACE_S, local_root_path, local_root_problem
from utils.run import handle_stop_signals

USAGE = "Usage: build_g5k.py CONFIG"


def build(b: Build, root: Path, dest: Path) -> bool:
    """Builds `b` in `root`, then moves its .db, if built, compressed into a .db.gz, and its log into `dest`;
    whether it was built."""
    vizitig_dir, tmp = root / "vizitig", root / "tmp"
    (vizitig_dir / "data").mkdir(parents=True)
    tmp.mkdir()
    env = {**os.environ, "VIZITIG_DIR": str(vizitig_dir), "TMPDIR": str(tmp),
           "VIZITIG_TMP_DIR": str(tmp) + os.sep}
    proc = subprocess.Popen(b.command(), stdin=subprocess.DEVNULL, env=env, start_new_session=True)
    try:
        proc.wait()
    except BaseException:
        stop_group(proc, STOP_GRACE_S)
        raise
    stop_group(proc, STOP_GRACE_S)
    db = vizitig_dir / "data" / f"{b.graph}.db"
    built = proc.returncode == 0 and db.is_file()
    dest.mkdir(parents=True, exist_ok=True)
    log = vizitig_dir / "data" / f".{b.graph}.log"
    if log.is_file():
        shutil.copyfile(log, dest / log.name)
    if built:
        gz = db.with_name(f"{db.name}.gz")
        if subprocess.run(["pigz", str(db)], stdin=subprocess.DEVNULL).returncode:
            print(red(f"{b.graph}: pigz failed on {db}"), flush=True)
            return False
        part = dest / f"{gz.name}.part"
        try:
            shutil.copyfile(gz, part)
            part.rename(dest / gz.name)
        finally:
            part.unlink(missing_ok=True)
    return built


def main() -> None:
    handle_stop_signals()
    if len(sys.argv) != 2 or sys.argv[1].startswith("-"):
        print(USAGE, file=sys.stderr)
        sys.exit(2)
    try:
        config = load_build_config(Path(sys.argv[1]))
    except ConfigError as exc:
        sys.exit(f"build_g5k.py: {exc}")
    dest = config.vizitig_dir / "data"
    root = local_root_path(config.local_root)
    problem = local_root_problem(root)
    if problem is not None:
        sys.exit(f"build_g5k.py: {problem}")

    outcomes: list[tuple[str, str]] = []
    todo = []
    for b in config.builds:
        if (dest / f"{b.graph}.db").exists() or (dest / f"{b.graph}.db.gz").exists():
            outcomes.append((b.graph, yellow(f"skipped: already in {dest}")))
        else:
            todo.append(b)
    failed = False
    try:
        for b in todo:
            print(bold(f"Building {b.graph}") + dim(f" ({' '.join([b.script, *([b.arg] if b.arg else [])])}, "
                                                    f"in {root})"), flush=True)
            start = time.perf_counter()
            try:
                built = build(b, root, dest)
            except OSError as exc:
                print(red(f"{b.graph}: {exc}"), flush=True)
                built = False
            finally:
                shutil.rmtree(root, ignore_errors=True)
            took = format_ms((time.perf_counter() - start) * 1000)
            failed |= not built
            outcomes.append((b.graph, green(f"built in {took}") if built else red(f"FAILED after {took}")))
            print(flush=True)
    except KeyboardInterrupt:
        outcomes.append(("", red("interrupted: nothing more was built")))
        failed = True
    finally:
        shutil.rmtree(root, ignore_errors=True)
    print(bold(f"Graphs in {dest}:"))
    for graph, outcome in outcomes:
        print(f"  {graph}  {outcome}" if graph else f"  {outcome}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
