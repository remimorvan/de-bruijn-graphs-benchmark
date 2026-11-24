"""Where a benchmark run reads and writes, and the state it keeps while it
runs: set once by benchmark_test.py or benchmark_full.py, then read by the
other modules as `STATE.<field>`."""

import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, TextIO

if TYPE_CHECKING:
    from utils.console import Progress
    from utils.neo4j_server import Neo4jMemory, Neo4jServer
    from utils.qlever_server import QLeverMemory, QLeverServer
    from utils.recording import Row
    from utils.virtuoso_docker import VirtuosoContainer
    from utils.virtuoso_server import VirtuosoMemory, VirtuosoServer

CODE_DIR = Path(__file__).resolve().parent.parent  # code worktree root
PYTHON = CODE_DIR / "venv" / "bin" / "python"      # venv with vizitig + networkx
SCIPY_PYTHON = CODE_DIR / "tools" / "scipy-venv" / "bin" / "python"  # utils/diameter.py's, by install/scipy.sh
# queries/ is fixed rather than relative to the caller, so where a run was
# launched from doesn't change what ran. results/ is the worktree beside this
# one, not a directory inside it.
RESULTS_DIR = CODE_DIR.parent / "results"
QUERIESDIR = CODE_DIR / "queries"
DBS_DIR = CODE_DIR / "dbs"


def db_dir() -> Path:
    """The exports' directory: $DBG_DBS_DIR, by default dbs/ in the code worktree."""
    return Path(os.environ.get("DBG_DBS_DIR", CODE_DIR / "dbs")).resolve()


@dataclass
class Timeouts:
    """A run's timeouts, in seconds: `by_class` maps a class to its timeout,
    or to its groups' timeouts; `default_s` is every other query's."""
    default_s: float
    by_class: dict[str, float | dict[str, float]] = field(default_factory=dict)

    def for_query(self, queryclass: str, group: str) -> float:
        value = self.by_class.get(queryclass, self.default_s)
        return value.get(group, self.default_s) if isinstance(value, dict) else value

    def overrides(self) -> list[tuple[str, float]]:
        """The timeouts of `by_class`, each named `<class>` or `<class>.<group>`."""
        named: list[tuple[str, float]] = []
        for queryclass, value in self.by_class.items():
            if isinstance(value, dict):
                named += [(f"{queryclass}.{group}", s) for group, s in value.items()]
            else:
                named.append((queryclass, value))
        return named

    def max_s(self) -> float:
        return max([self.default_s, *(s for _, s in self.overrides())])


@dataclass
class RunState:
    db_dir: Path = field(default_factory=db_dir)
    query_dir: Path = Path()
    scratch_dir: Path = Path()
    timeouts: Timeouts = field(default_factory=lambda: Timeouts(0.0))
    # The running query's timeout and group, set before each combo by run_engine_block.
    timeout_s: float = 0.0
    group: str = ""
    # The running combo's original, if the <symmetric> line made it by swapping that combo.
    swap_of: tuple[str, ...] | None = None
    # The graph's swapped combos per class (combo_swaps), set before its engine blocks.
    swaps: dict[str, dict[tuple[str, ...], tuple[str, ...]]] = field(default_factory=dict)
    repeat: int = 1  # runs of each query
    # Soufflé's -j if not the usable CPUs: 1 in benchmark_test.py, for multi-threaded Soufflé crashes on Apple M
    souffle_threads: int | None = None
    errlog: TextIO = sys.stderr  # errors.log, once open
    env_log: Path = Path()
    selected_engines: set[str] = field(default_factory=set)
    # Per-class metadata, read once before any graph runs.
    placeholders: dict[str, list[str]] = field(default_factory=dict)
    output_types: dict[str, list[str]] = field(default_factory=dict)
    # class -> {selected engine with no file for it: NOT_EXPRESSIBLE or NOT_IMPLEMENTED}
    not_run: dict[str, dict[str, str]] = field(default_factory=dict)
    # One row per run of a query, in the order they ran.
    rows: "list[Row]" = field(default_factory=list)
    mismatch_log_blocks: list[str] = field(default_factory=list)
    # Command lines already recorded for one .py query file, keyed by the .cmd
    # path they are written to: one per database, accumulated across the run.
    py_cmds: dict[Path, list[str]] = field(default_factory=dict)
    # How each query starts cold: "fadvise", "purge", or None (off, or no
    # method), with eviction_note saying which for environment.log.
    eviction: str | None = None
    eviction_note: str = ""
    # The engine block running, redrawn by execute() while a query runs.
    progress: "Progress | None" = None
    # (graph, engine) -> (export stage, its status) for an engine whose database
    # a failed export left missing: its queries get that status, unrun.
    lost_exports: dict[tuple[str, str], tuple[str, str]] = field(default_factory=dict)
    # The server (or container) of the running neo4j, virtuoso or qlever block, None outside
    # it or if it did not start (server_failure then says why), and whether a query
    # that timed out may still run on it.
    server: "Neo4jServer | VirtuosoServer | VirtuosoContainer | QLeverServer | None" = None
    server_failure: str = ""
    server_stale: bool = False
    # The neo4j blocks' heap and page cache, sized once per run; None without neo4j.
    neo4j_memory: "Neo4jMemory | None" = None
    # Theirs for `_gds` queries (gds_memory), sized with it.
    neo4j_gds_memory: "Neo4jMemory | None" = None
    # Whether virtuoso runs in Docker (benchmark_test.py --docker) rather than from tools/.
    virtuoso_docker: bool = False
    # The virtuoso blocks' buffers and query memory, sized once per run; None without virtuoso.
    virtuoso_memory: "VirtuosoMemory | None" = None
    # The qlever blocks' memory limit, sized once per run; None without qlever.
    qlever_memory: "QLeverMemory | None" = None


STATE = RunState()
