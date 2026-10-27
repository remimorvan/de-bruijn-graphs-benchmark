"""A run's configuration file (TOML): what it measures, and for a full run,
where its graphs come from and where it works; and build_g5k.py's, the graphs
it builds. Formats in docs/benchmark.md."""

import math
import subprocess
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from utils.engines import ALL_ENGINES
from utils.query_specs import QuerySpec, read_groups, read_placeholders
from utils.run_state import CODE_DIR, Timeouts

BUILD_DIR = CODE_DIR / "build_graphs"
DEFAULT_VIZITIG_DIR = "~/.vizitig"
DEFAULT_LOCAL_ROOT = "/tmp/dbg-bench-{job}"
DEFAULT_BUILD_LOCAL_ROOT = "/tmp/dbg-build-{job}"
SOURCES = ("export", "build")
# the keys of a config's top level, which a TOML table written above them would swallow
TOP_LEVEL_KEYS = ("graphs", "classes", "engines", "timeout_min", "repeat", "evict", "full")


class ConfigError(Exception):
    pass


@dataclass
class Build:
    """The graph `graph` that build_graphs/`script` builds when given `arg` (None: no argument)."""
    script: str
    arg: str | None
    graph: str

    def command(self) -> list[str]:
        return [str(BUILD_DIR / self.script), *([] if self.arg is None else [self.arg])]


@dataclass
class FullConfig:
    source: str          # "export": copy the vizitig graphs from vizitig_dir; "build": build them
    vizitig_dir: Path
    local_root: str      # "{job}" stands for $OAR_JOB_ID
    export_timeout_s: float | None  # each export stage's cap; None: no cap
    memory_gib: int | None  # the resource cap (utils/resource_cap.py); None for both: no cap
    threads: int | None


@dataclass
class Config:
    path: Path
    graphs: list[str]
    builds: dict[str, Build]   # graph -> its build, for the graphs given as builds
    classes: list[str] | None  # None: every class
    engines: list[str]         # in ALL_ENGINES order
    timeouts: Timeouts
    repeat: int
    evict: bool
    full: FullConfig | None


@dataclass
class BuildConfig:
    path: Path
    builds: list[Build]
    vizitig_dir: Path    # where the built graphs go
    local_root: str      # "{job}" stands for $OAR_JOB_ID


def _take(table: dict[str, Any], key: str, kind: type | tuple[type, ...], where: str, default: Any = None,
          required: bool = False) -> Any:
    if key not in table:
        if required:
            raise ConfigError(f"{where}: missing '{key}'")
        return default
    value = table.pop(key)
    if not isinstance(value, kind) or (isinstance(value, bool) and kind in (int, float, (int, float))):
        raise ConfigError(f"{where}: '{key}' has the wrong type ({type(value).__name__})")
    return value


def _minutes_as_s(value: Any, where: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
        raise ConfigError(f"{where}: a timeout is a positive number of minutes, not {value!r}")
    return value * 60


def _class_timeouts(table: dict[str, Any], where: str) -> dict[str, float | dict[str, float]]:
    """The timeouts of `class_timeout_min`, in seconds."""
    by_class: dict[str, float | dict[str, float]] = {}
    for queryclass, value in table.items():
        if queryclass in TOP_LEVEL_KEYS:
            raise ConfigError(f"{where}: '{queryclass}' is inside [class_timeout_min]; write it above that table")
        sub = f"{where}: class_timeout_min.{queryclass}"
        if isinstance(value, dict):
            if not value:
                raise ConfigError(f"{sub}: an empty table")
            by_class[queryclass] = {group: _minutes_as_s(v, f"{sub}.{group}") for group, v in value.items()}
        else:
            by_class[queryclass] = _minutes_as_s(value, sub)
    return by_class


def timeout_problems(timeouts: Timeouts, specs: list[QuerySpec]) -> list[str]:
    """What `class_timeout_min` names that queries/ lacks: a class, or a group of its .params."""
    params = {s.queryclass: s.params for s in specs}
    problems = []
    for queryclass, value in timeouts.by_class.items():
        if queryclass not in params:
            problems.append(f"no query class {queryclass}")
            continue
        if not isinstance(value, dict):
            continue
        try:
            groups = read_groups(params[queryclass]) if read_placeholders(params[queryclass]) else set()
        except ValueError as exc:
            problems.append(str(exc))
            continue
        unknown = sorted(set(value) - groups)
        if unknown:
            problems.append(f"{queryclass} has no group {', '.join(unknown)} "
                            f"({'its groups: ' + ', '.join(sorted(groups)) if groups else 'it has none'})")
    return problems


def _strings(value: list[Any] | None, key: str, where: str) -> list[str] | None:
    if value is None:
        return None
    if not value or not all(isinstance(v, str) for v in value):
        raise ConfigError(f"{where}: '{key}' must be a non-empty list of strings")
    if len(set(value)) != len(value):
        raise ConfigError(f"{where}: '{key}' lists a name twice")
    return value


def resolve_build(script: str, arg: str | None, where: str) -> Build:
    """The build of `script` with `arg`, its graph named by `script --name`."""
    path = BUILD_DIR / script
    if not path.is_file():
        raise ConfigError(f"{where}: no build script {path}")
    cmd = [str(path), "--name", *([] if arg is None else [arg])]
    try:
        done = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as exc:
        raise ConfigError(f"{where}: {' '.join(cmd)}: {exc}") from exc
    name = done.stdout.strip()
    if done.returncode != 0 or not name or "\n" in name:
        raise ConfigError(f"{where}: {' '.join([script, *([] if arg is None else [arg])])} names no graph: "
                          f"{done.stderr.strip() or f'exit {done.returncode}'}")
    return Build(script, arg, name)


def _build_entry(entry: Any, where: str) -> list[tuple[str, str | None]]:
    """The (script, argument) pairs of a `graphs` entry [script] or [script, [arg, ...]]."""
    bad = ConfigError(f"{where}: a 'graphs' entry is a graph name, [script] or [script, [arg, ...]], "
                      f"not {entry!r}")
    if not isinstance(entry, list) or len(entry) not in (1, 2) or not isinstance(entry[0], str):
        raise bad
    script = entry[0]
    if not script or "/" in script:
        raise bad
    if len(entry) == 1:
        return [(script, None)]
    args = entry[1]
    if not isinstance(args, list) or not args or not all(isinstance(a, str) and a for a in args):
        raise bad
    return [(script, a) for a in args]


def _graphs(value: list[Any], where: str) -> tuple[list[str], dict[str, Build]]:
    """The graphs `graphs` lists, in order, and the build of each one given as a build."""
    if not value:
        raise ConfigError(f"{where}: 'graphs' must be a non-empty list")
    names: list[str] = []
    builds: dict[str, Build] = {}
    for entry in value:
        if isinstance(entry, str) and entry:
            names.append(entry)
            continue
        for script, arg in _build_entry(entry, where):
            build = resolve_build(script, arg, where)
            names.append(build.graph)
            builds[build.graph] = build
    twice = sorted({g for g in names if names.count(g) > 1})
    if twice:
        raise ConfigError(f"{where}: 'graphs' lists {', '.join(twice)} twice")
    return names, builds


def _read(path: Path) -> dict[str, Any]:
    try:
        return tomllib.loads(path.read_text())
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise ConfigError(f"{path}: {exc}") from exc


def load_config(path: Path, cli_graphs: list[str]) -> Config:
    """Reads and checks `path`, run on `cli_graphs` (the command line's graphs);
    raises ConfigError on anything unknown or ill-typed."""
    where = str(path)
    table = _read(path)
    graphs_value = _take(table, "graphs", list, where)
    classes = _strings(_take(table, "classes", list, where), "classes", where)
    engines = _strings(_take(table, "engines", list, where), "engines", where)
    unknown = [e for e in engines or [] if e not in ALL_ENGINES]
    if unknown:
        raise ConfigError(f"{where}: unknown engines {', '.join(unknown)} (known: {', '.join(ALL_ENGINES)})")
    timeout_s = _minutes_as_s(_take(table, "timeout_min", (int, float), where, required=True),
                              f"{where}: timeout_min")
    repeat = _take(table, "repeat", int, where, default=1)
    if repeat <= 0:
        raise ConfigError(f"{where}: 'repeat' must be positive")
    class_timeouts = _class_timeouts(_take(table, "class_timeout_min", dict, where, default={}), where)
    evict = _take(table, "evict", bool, where, default=True)
    full_table = _take(table, "full", dict, where)
    full = None
    if full_table is not None:
        sub = f"{where} [full]"
        source = _take(full_table, "source", str, sub, required=True)
        if source not in SOURCES:
            raise ConfigError(f"{sub}: 'source' must be one of {', '.join(SOURCES)}, not '{source}'")
        vizitig_dir = Path(_take(full_table, "vizitig_dir", str, sub, default=DEFAULT_VIZITIG_DIR)).expanduser()
        local_root = _take(full_table, "local_root", str, sub, default=DEFAULT_LOCAL_ROOT)
        export_timeout = _take(full_table, "export_timeout_min", (int, float), sub)
        export_timeout_s = None if export_timeout is None else _minutes_as_s(export_timeout,
                                                                             f"{sub}: export_timeout_min")
        memory_gib = _take(full_table, "memory_gib", int, sub)
        threads = _take(full_table, "threads", int, sub)
        if (memory_gib is None) != (threads is None):
            raise ConfigError(f"{sub}: 'memory_gib' and 'threads' go together")
        if memory_gib is not None and (memory_gib <= 0 or threads <= 0):
            raise ConfigError(f"{sub}: 'memory_gib' and 'threads' must be positive")
        if memory_gib is not None and source == "build":
            raise ConfigError(f"{sub}: no 'memory_gib' and 'threads' with source = \"build\": "
                              "builds are not capped")
        if full_table:
            raise ConfigError(f"{sub}: unknown keys {', '.join(full_table)}")
        full = FullConfig(source, vizitig_dir, local_root, export_timeout_s, memory_gib, threads)
    if table:
        raise ConfigError(f"{where}: unknown keys {', '.join(table)}")
    if full is not None and full.source == "build":
        if cli_graphs:
            raise ConfigError(f"{where}: with source = \"build\", the graphs come from its 'graphs', "
                              "not from the command line")
        if graphs_value is None:
            raise ConfigError(f"{where}: with source = \"build\", 'graphs' lists the builds")
        graphs, builds = _graphs(graphs_value, where)
        if len(builds) != len(graphs):
            raise ConfigError(f"{where}: with source = \"build\", every 'graphs' entry is "
                              "[script] or [script, [arg, ...]]")
    else:
        if graphs_value is not None:
            raise ConfigError(f"{where}: 'graphs' is only for source = \"build\"; "
                              "give the graphs on the command line")
        if not cli_graphs:
            raise ConfigError("no graph given on the command line")
        twice = sorted({g for g in cli_graphs if cli_graphs.count(g) > 1})
        if twice:
            raise ConfigError(f"the command line lists {', '.join(twice)} twice")
        graphs, builds = list(cli_graphs), {}
    return Config(path=path, graphs=graphs, builds=builds, classes=classes,
                  engines=[e for e in ALL_ENGINES if engines is None or e in engines],
                  timeouts=Timeouts(timeout_s, class_timeouts), repeat=repeat, evict=evict, full=full)


def load_build_config(path: Path) -> BuildConfig:
    """Reads and checks build_g5k.py's `path`; raises ConfigError on anything unknown or ill-typed."""
    where = str(path)
    table = _read(path)
    graphs, builds = _graphs(_take(table, "graphs", list, where, required=True), where)
    if len(builds) != len(graphs):
        raise ConfigError(f"{where}: every 'graphs' entry is [script] or [script, [arg, ...]]")
    vizitig_dir = Path(_take(table, "vizitig_dir", str, where, default=DEFAULT_VIZITIG_DIR)).expanduser()
    local_root = _take(table, "local_root", str, where, default=DEFAULT_BUILD_LOCAL_ROOT)
    if table:
        raise ConfigError(f"{where}: unknown keys {', '.join(table)}")
    return BuildConfig(path, [builds[g] for g in graphs], vizitig_dir, local_root)
