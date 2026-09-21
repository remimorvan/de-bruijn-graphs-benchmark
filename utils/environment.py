"""What a benchmark run ran on: engine and library versions, the machine, and
the databases queried. Written by benchmark.py to environment.log (and the
venv's package list to pip.log) in the run directory, before any experiment
starts, then completed with the run's duration when it ends.

Every probe here is best-effort: a tool that is missing or answers
unexpectedly yields "unavailable", never an exception -- recording the
environment must not be able to abort a benchmark.
"""

import csv
import os
import platform
import shutil
import subprocess
import textwrap
import time
from pathlib import Path

from utils.signed_graph import SIGNED_GRAPH_SUFFIX

PROBE_TIMEOUT_S = 10
UNAVAILABLE = "unavailable"
KEY_WIDTH = 14


def _run(*args, timeout=PROBE_TIMEOUT_S):
    """`args`' completed process; None if it could not be run or timed out.
    Distinct from a command that ran and printed nothing, which _cmd cannot
    express."""
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None


def _cmd(*args, timeout=PROBE_TIMEOUT_S) -> str | None:
    """`args`' stdout, stripped; None if it fails, times out or prints
    nothing."""
    proc = _run(*args, timeout=timeout)
    if proc is None:
        return None
    return proc.stdout.strip() or None if proc.returncode == 0 else None


def _py(python: Path, code: str) -> str | None:
    """`code`'s output, run by the venv interpreter."""
    return _cmd(str(python), "-c", code)


def _human_bytes(n: float | None) -> str:
    if n is None:
        return UNAVAILABLE
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return UNAVAILABLE


def _mtime(path: Path) -> str:
    try:
        return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(path.stat().st_mtime))
    except OSError:
        return UNAVAILABLE


def _kv(key: str, value: str | None) -> str:
    padded = key if len(key) < KEY_WIDTH else key + "  "
    return f"{padded.ljust(KEY_WIDTH)}{value if value else UNAVAILABLE}"


def _section(title: str, lines: list[str]) -> str:
    return f"[{title}]\n" + "\n".join(lines) + "\n"


# --- software ---------------------------------------------------------------

def git_lines(repo: Path) -> tuple[list[str], int | None]:
    """A checkout's branch, commit and whether it has uncommitted changes --
    a commit alone doesn't identify what ran if the tree is dirty -- with the
    number of files carrying them, or None if git could not say."""
    if not (repo / ".git").exists():
        return [_kv("path", str(repo)), _kv("git", "not a git checkout")], None
    branch = _cmd("git", "-C", str(repo), "rev-parse", "--abbrev-ref", "HEAD")
    commit = _cmd("git", "-C", str(repo), "log", "-1", "--format=%H %cI %s")
    status = _run("git", "-C", str(repo), "status", "--porcelain")
    n_dirty = len(status.stdout.splitlines()) if status is not None and status.returncode == 0 else None
    if n_dirty is None:
        tree = f"unknown (git status did not complete within {PROBE_TIMEOUT_S}s)"
    elif n_dirty:
        tree = f"DIRTY ({n_dirty} file{'s' if n_dirty != 1 else ''} modified)"
    else:
        tree = "clean"
    return ([_kv("path", str(repo)), _kv("branch", branch), _kv("commit", commit),
             _kv("tree", tree)], n_dirty)


def _tool_version(name: str, *version_args: str) -> str:
    """`name`'s version and the binary the run would use, one line."""
    path = shutil.which(name)
    if path is None:
        return _kv(name, "not on PATH")
    version = _cmd(name, *version_args)
    first = version.splitlines()[0] if version else UNAVAILABLE
    return _kv(name, f"{first}   ({path})")


def engine_settings_lines() -> list[str]:
    """The configuration each engine actually runs with -- it moves timings
    more than the version does, and doesn't follow from the version string."""
    lines = []
    options = _cmd("sqlite3", ":memory:", "PRAGMA compile_options;")
    if options:
        names = options.split()
        lines.append(_kv("sqlite3", f"{len(names)} compile options:"))
        lines += [" " * KEY_WIDTH + line for line in textwrap.wrap(" ".join(names), width=92)]
    else:
        lines.append(_kv("sqlite3", UNAVAILABLE))
    settings = _cmd("duckdb", "-csv", "-noheader", "-c",
                    "SELECT current_setting('memory_limit'), current_setting('threads'),"
                    " current_setting('temp_directory');")
    fields = next(csv.reader([settings]), []) if settings else []
    if len(fields) == 3:
        lines.append(_kv("duckdb", f"memory_limit={fields[0]}   threads={fields[1]}"
                                    f"   temp_directory={fields[2]}"))
    else:
        lines.append(_kv("duckdb", UNAVAILABLE))
    return lines


def engine_lines(python: Path) -> list[str]:
    lines = [
        _tool_version("sqlite3", "--version"),
        _tool_version("duckdb", "--version"),
        _tool_version("lbug", "--version"),
    ]
    if python.exists():
        lines.append(_kv("python", f"{_py(python, 'import sys; print(sys.version.split()[0])')}"
                                    f"   ({python})"))
        lines.append(_kv("networkdisk", _py(python, "import networkdisk as n;"
                                                     " print(getattr(n, '__version__', '?'))")))
        lines.append(_kv("networkx", _py(python, "import networkx as n;"
                                                  " print(getattr(n, '__version__', '?'))")))
    else:
        lines.append(_kv("python", f"venv interpreter not found: {python}"))
    return lines


def vizitig_lines(python: Path) -> tuple[list[str], int | None]:
    """vizitig ships no __version__, so it is identified by its checkout."""
    if not python.exists():
        return [_kv("vizitig", UNAVAILABLE)], None
    source = _py(python, "import vizitig, pathlib;"
                          " print(pathlib.Path(vizitig.__file__).resolve().parent.parent)")
    if source is None:
        return [_kv("vizitig", "not importable by the venv interpreter")], None
    freeze = _cmd(str(python), "-m", "pip", "freeze") or ""
    pinned = next((l for l in freeze.splitlines() if "vizitig" in l.lower()), None)
    lines, n_dirty = git_lines(Path(source))
    return [_kv("pip", pinned)] + lines, n_dirty


def write_pip_log(python: Path, path: Path) -> int | None:
    """Every package installed in the venv; returns how many, or None."""
    freeze = _cmd(str(python), "-m", "pip", "freeze") if python.exists() else None
    if freeze is None:
        path.write_text(f"{UNAVAILABLE}: could not run pip freeze with {python}\n")
        return None
    path.write_text(freeze + "\n")
    return len(freeze.splitlines())


# --- machine ----------------------------------------------------------------

def _linux_cpu_model() -> str | None:
    try:
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("model name"):
                return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return None


def _linux_mem_bytes() -> int | None:
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemTotal:"):
                return int(line.split()[1]) * 1024
    except (OSError, ValueError):
        pass
    return None


def _os_release() -> str | None:
    if platform.system() == "Darwin":
        vers = _cmd("sw_vers", "-productVersion")
        build = _cmd("sw_vers", "-buildVersion")
        return f"macOS {vers} ({build})" if vers else None
    try:
        for line in Path("/etc/os-release").read_text().splitlines():
            if line.startswith("PRETTY_NAME="):
                return line.split("=", 1)[1].strip().strip('"')
    except OSError:
        pass
    return None


def machine_lines() -> list[str]:
    darwin = platform.system() == "Darwin"
    cpu = _cmd("sysctl", "-n", "machdep.cpu.brand_string") if darwin else _linux_cpu_model()
    mem = _cmd("sysctl", "-n", "hw.memsize") if darwin else None
    ram = _human_bytes(int(mem)) if mem and mem.isdigit() else _human_bytes(_linux_mem_bytes())
    physical = _cmd("sysctl", "-n", "hw.physicalcpu") if darwin else None
    cores = f"{os.cpu_count()} logical" + (f", {physical} physical" if physical else "")
    return [
        _kv("hostname", platform.node()),
        _kv("uname -a", _cmd("uname", "-a")),
        _kv("os", _os_release()),
        _kv("arch", platform.machine()),
        _kv("cpu", cpu),
        _kv("cores", cores),
        _kv("ram", ram),
    ]


def _device_for(path: Path) -> tuple[str | None, str | None]:
    """(device, mount point) backing `path`, from df."""
    out = _cmd("df", "-P", str(path))
    lines = out.splitlines() if out else []
    if len(lines) < 2:
        return None, None
    fields = lines[-1].split()
    return (fields[0], fields[-1]) if len(fields) >= 6 else (None, None)


def _media_kind(device: str | None) -> str:
    """Whether the filesystem is network-mounted, and on a local device
    whether it is solid state."""
    if device is None:
        return UNAVAILABLE
    if device.startswith("//") or ":" in device:
        return "network (remote filesystem)"
    if platform.system() == "Darwin":
        info = _cmd("diskutil", "info", device) or ""
        fields = dict(
            (k.strip(), v.strip())
            for k, _, v in (line.partition(":") for line in info.splitlines()) if v.strip()
        )
        solid, protocol = fields.get("Solid State"), fields.get("Protocol")
        if solid or protocol:
            kind = "SSD" if solid == "Yes" else "rotational" if solid == "No" else "local"
            return f"{kind}, {protocol}" if protocol else kind
        return "local"
    name = Path(device).name
    for candidate in (name, name.rstrip("0123456789")):
        try:
            rotational = Path(f"/sys/block/{candidate}/queue/rotational").read_text().strip()
        except OSError:
            continue
        return "rotational" if rotational == "1" else "SSD"
    return "local"


def storage_lines(labelled_paths: list[tuple[str, Path]]) -> list[str]:
    lines = []
    for label, path in labelled_paths:
        device, mount = _device_for(path)
        try:
            usage = shutil.disk_usage(path)
            space = f"{_human_bytes(usage.free)} free of {_human_bytes(usage.total)}"
        except OSError:
            space = UNAVAILABLE
        lines.append(_kv(label, str(path)))
        lines.append(_kv("  device", f"{device} on {mount}" if device else UNAVAILABLE))
        lines.append(_kv("  media", _media_kind(device)))
        lines.append(_kv("  space", space))
    return lines


def load_lines() -> list[str]:
    """Conditions that silently make timings incomparable: a throttled CPU on
    battery, and competing work."""
    power = None
    if platform.system() == "Darwin":
        batt = _cmd("pmset", "-g", "batt")
        power = " / ".join(" ".join(l.split()) for l in batt.splitlines()) if batt else None
    else:
        try:
            supply = Path("/sys/class/power_supply/AC/online").read_text().strip()
            power = "AC power" if supply == "1" else "battery"
        except OSError:
            power = None
    try:
        one, five, fifteen = os.getloadavg()
        load = f"{one:.2f} {five:.2f} {fifteen:.2f} (1/5/15 min)"
    except (OSError, AttributeError):
        load = None
    return [_kv("power", power), _kv("load avg", load)]


# --- databases --------------------------------------------------------------

def _vizitig_data_dir(python: Path) -> Path | None:
    """~/.vizitig/data, as graph_backend.py resolves it."""
    if not python.exists():
        return None
    out = _py(python, "from vizitig.env_var import VIZITIG_DIR; print(VIZITIG_DIR)")
    return Path(out) / "data" if out else None


def database_lines(db_dir: Path, graphs: list[str], python: Path) -> list[str]:
    """Every file the engines read for each graph, and its k-mer size -- the
    exported .sqlite/.duckdb, plus the vizitig graph and the signed graph the
    networkdisk engines query in place. A timing means little without the
    size of what it ran against."""
    if not graphs:
        return [_kv("(none)", "no graph ran")]
    data_dir = _vizitig_data_dir(python)
    lines = [_kv("db dir", str(db_dir)),
             _kv("vizitig dir", str(data_dir) if data_dir else UNAVAILABLE)]
    for graph in graphs:
        sqlite_file = db_dir / f"{graph}.sqlite"
        info = _cmd("sqlite3", str(sqlite_file), "SELECT k FROM graph_info;") if sqlite_file.exists() else None
        lines.append(f"{graph}" + (f"   k={info}" if info else ""))
        candidates = [(s, db_dir / f"{graph}{s}") for s in (".sqlite", ".duckdb")]
        if data_dir is not None:
            candidates += [(".db", data_dir / f"{graph}.db"),
                           (SIGNED_GRAPH_SUFFIX, data_dir / f"{graph}{SIGNED_GRAPH_SUFFIX}")]
        found = False
        for label, path in candidates:
            if path.exists():
                found = True
                lines.append(_kv(f"  {label}", f"{_human_bytes(path.stat().st_size)}"
                                                f"   built {_mtime(path)}"))
        if not found:
            lines.append(_kv("  files", "none found"))
    return lines


# --- the file ---------------------------------------------------------------

def write_environment_log(path: Path, run_fields: list[tuple[str, str]], *, python: Path,
                           repo: Path, db_dir: Path, graphs: list[str],
                           pip_path: Path) -> list[tuple[str, int | None]]:
    """Writes everything known before the first experiment. `run_fields` is
    the caller's own account of the invocation (flags, what was selected).
    Returns the checkouts not known to be clean, as (name, files modified),
    the count being None where git could not say."""
    n_packages = write_pip_log(python, pip_path)
    repo_lines, repo_dirty = git_lines(repo)
    viz_lines, viz_dirty = vizitig_lines(python)
    blocks = [
        _section("run", [_kv(k, v) for k, v in run_fields]),
        _section("benchmark repo", repo_lines),
        _section("engines", engine_lines(python)),
        _section("engine settings", engine_settings_lines()),
        _section("vizitig", viz_lines),
        _section("machine", machine_lines()),
        _section("storage", storage_lines([("db dir", db_dir), ("run dir", path.parent)])),
        _section("load", load_lines()),
        _section("databases", database_lines(db_dir, graphs, python)),
        _section("packages", [_kv("venv", str(python)),
                              _kv("pip freeze", f"{n_packages} packages, in {pip_path.name}"
                                                 if n_packages is not None else UNAVAILABLE)]),
    ]
    path.write_text("\n".join(blocks))
    return [(name, n) for name, n in (("benchmark repo", repo_dirty), ("vizitig", viz_dirty))
            if n != 0]


def _duration(started: float) -> str:
    hours, rest = divmod(int(time.time() - started), 3600)
    minutes, seconds = divmod(rest, 60)
    return (f"{hours}h {minutes}m {seconds}s" if hours
            else f"{minutes}m {seconds}s" if minutes else f"{seconds}s")


def append_completion(path: Path, started: float, n_experiments: int, n_mismatches: int,
                       no_output: dict[str, int] | None = None) -> None:
    """Closes the file on a run that finished. `no_output` counts the
    experiments that produced none, by status, so an incomplete run is
    recorded as such and not just printed."""
    missing = {v: n for v, n in (no_output or {}).items() if n}
    n_missing = sum(missing.values())
    detail = ", ".join(f"{n} {v}" for v, n in missing.items())
    lines = [
        _kv("finished", time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())),
        _kv("duration", _duration(started)),
        _kv("experiments", f"{n_experiments} ({n_experiments - n_missing} produced output"
                            + (f", {detail}" if detail else "") + ")"),
        _kv("mismatches", str(n_mismatches)),
    ]
    with open(path, "a") as f:
        f.write("\n" + _section("completed", lines))


def append_interrupted(path: Path, started: float, n_experiments: int, reason: str) -> None:
    """Closes the file on a run that died. Neither this section nor
    [completed] means it was killed outright (SIGKILL), leaving nothing able
    to record it."""
    lines = [
        _kv("stopped", time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())),
        _kv("ran for", _duration(started)),
        _kv("reason", reason),
        _kv("experiments", f"{n_experiments} completed, not recorded"),
        _kv("results", "no time.csv / result.csv: both are written after the run"),
    ]
    with open(path, "a") as f:
        f.write("\n" + _section("interrupted", lines))
