"""A run's configuration file (TOML): what it measures, and for a full run,
where its graphs come from and where it works. Format in docs/benchmark.md."""

import math
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from utils.engines import ALL_ENGINES

DEFAULT_VIZITIG_DIR = "~/.vizitig"
DEFAULT_LOCAL_ROOT = "/tmp/dbg-bench-{job}"
SOURCES = ("export", "build")


class ConfigError(Exception):
    pass


@dataclass
class FullConfig:
    source: str          # "export": copy the vizitig graphs from vizitig_dir; "build": build them
    vizitig_dir: Path
    local_root: str      # "{job}" stands for $OAR_JOB_ID


@dataclass
class Config:
    path: Path
    graphs: list[str]
    classes: list[str] | None  # None: every class
    engines: list[str]         # in ALL_ENGINES order
    timeout_min: float
    repeat: int
    faster: bool
    evict: bool
    full: FullConfig | None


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


def _strings(value: list[Any] | None, key: str, where: str) -> list[str] | None:
    if value is None:
        return None
    if not value or not all(isinstance(v, str) for v in value):
        raise ConfigError(f"{where}: '{key}' must be a non-empty list of strings")
    if len(set(value)) != len(value):
        raise ConfigError(f"{where}: '{key}' lists a name twice")
    return value


def load_config(path: Path) -> Config:
    """Reads and checks `path`; raises ConfigError on anything unknown or ill-typed."""
    where = str(path)
    try:
        table = tomllib.loads(path.read_text())
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise ConfigError(f"{where}: {exc}") from exc
    graphs = _strings(_take(table, "graphs", list, where, required=True), "graphs", where)
    assert graphs is not None
    classes = _strings(_take(table, "classes", list, where), "classes", where)
    engines = _strings(_take(table, "engines", list, where), "engines", where)
    unknown = [e for e in engines or [] if e not in ALL_ENGINES]
    if unknown:
        raise ConfigError(f"{where}: unknown engines {', '.join(unknown)} (known: {', '.join(ALL_ENGINES)})")
    timeout_min = float(_take(table, "timeout_min", (int, float), where, required=True))
    repeat = _take(table, "repeat", int, where, default=1)
    if not math.isfinite(timeout_min) or timeout_min <= 0 or repeat <= 0:
        raise ConfigError(f"{where}: 'timeout_min' and 'repeat' must be positive and finite")
    faster = _take(table, "faster", bool, where, default=False)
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
        if full_table:
            raise ConfigError(f"{sub}: unknown keys {', '.join(full_table)}")
        full = FullConfig(source, vizitig_dir, local_root)
    if table:
        raise ConfigError(f"{where}: unknown keys {', '.join(table)}")
    return Config(path=path, graphs=graphs, classes=classes,
                  engines=[e for e in ALL_ENGINES if engines is None or e in engines],
                  timeout_min=timeout_min, repeat=repeat, faster=faster, evict=evict, full=full)
