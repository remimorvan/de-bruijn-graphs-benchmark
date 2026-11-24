"""What a benchmark run ran on: engine and library versions, the machine, and
the databases queried. Written by the benchmark (utils/run.py) to
environment.log (and the venv's package list to pip.log) in the run
directory, before any experiment starts, then completed with the run's
duration when it ends.

Every probe here is best-effort: a tool that is missing or answers
unexpectedly yields "unavailable", never an exception -- recording the
environment must not be able to abort a benchmark.
"""

import contextlib
import csv
import fnmatch
import json
import os
import platform
import shutil
import sqlite3
import subprocess
import sys
import textwrap
import time
from pathlib import Path

from utils.neo4j_server import CLIENT_PYTHON, GDS, JAVA_HOME, NEO4J
from utils.virtuoso_server import VIRTUOSO_T
from utils.engines import (DUCKDB_CLI, DUCKPGQ_CLI, DUCKPGQ_ENGINE, SIGNED_SQLITE_SUFFIX, cap_args, cap_prefix,
                           duckpgq_binary, duckpgq_version,
                           SOUFFLE, SOUFFLE_ENGINE, SOUFFLE_INTERPRETED_ENGINE, souffle_compile_config,
                           souffle_threads)
from utils.resource_cap import (LBUG_BUFFER_ENV, LBUG_EXPORT_BUFFER_ENV, LBUG_EXPORT_THREADS_ENV, LBUG_QUERY_THREADS,
                                 usable_cpus)
from utils.run_state import SCIPY_PYTHON

PROBE_TIMEOUT_S = 10
UNAVAILABLE = "unavailable"
KEY_WIDTH = 14

# A checkout's uncommitted changes: (tracked paths, untracked paths), or None
# where git could not say. Empty lists mean clean.
Changes = tuple[list[str], list[str]] | None
CLEAN: Changes = ([], [])
IGNORED_PATHS = ("*.DS_Store",)


def _run(*args: str, timeout: float = PROBE_TIMEOUT_S,
         input: str | None = None) -> subprocess.CompletedProcess[str] | None:
    """`args`' completed process; None if it could not be run or timed out.
    Distinct from a command that ran and printed nothing, which _cmd cannot
    express."""
    try:
        return subprocess.run(args, input=input, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None


def _cmd(*args: str, timeout: float = PROBE_TIMEOUT_S, input: str | None = None) -> str | None:
    """`args`' stdout, stripped; None if it fails, times out or prints
    nothing."""
    proc = _run(*args, timeout=timeout, input=input)
    if proc is None:
        return None
    return proc.stdout.strip() or None if proc.returncode == 0 else None


def _py(python: Path, code: str) -> str | None:
    """`code`'s output, run by the venv interpreter."""
    return _cmd(str(python), "-c", code)


_VENV_PROBE = """
import json, sys
out = {"python": sys.version.split()[0]}
for name in ("networkdisk", "networkx"):
    try:
        out[name] = getattr(__import__(name), "__version__", "?")
    except Exception:
        out[name] = None
try:
    import pathlib, vizitig
    out["vizitig_source"] = str(pathlib.Path(vizitig.__file__).resolve().parent.parent)
except Exception:
    out["vizitig_source"] = None
try:
    from vizitig.env_var import VIZITIG_DIR
    out["vizitig_dir"] = str(VIZITIG_DIR)
except Exception:
    out["vizitig_dir"] = None
print(json.dumps(out))
"""


def probe_venv(python: Path) -> dict[str, str | None]:
    """Everything the log asks the venv interpreter, in one start-up: its own
    version, networkdisk's and networkx's, vizitig's source directory and
    VIZITIG_DIR. Empty if the interpreter is missing or answered
    unexpectedly; the last line is read, so an import banner can't corrupt it."""
    if not python.exists():
        return {}
    out = _py(python, _VENV_PROBE)
    if not out:
        return {}
    try:
        return json.loads(out.splitlines()[-1])
    except (ValueError, IndexError):
        return {}


def _human_bytes(n: float | None) -> str:
    if n is None:
        return UNAVAILABLE
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return UNAVAILABLE


def file_size(path: Path) -> int:
    """Bytes of the file `path`, or of every file under the directory `path`."""
    if not path.is_dir():
        return path.stat().st_size
    try:
        return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())
    except OSError:
        return path.stat().st_size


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

def is_ignored_path(path: str) -> bool:
    """Whether a path is one of the few that provably can't have taken part
    in a run, tracked or not. Everything else counts: an unrecognised file
    is assumed to matter, so a new query language or engine needs no change
    here."""
    return any(fnmatch.fnmatch(path, pattern) for pattern in IGNORED_PATHS)


def git_status(repo: Path) -> Changes:
    """The paths a checkout has uncommitted, split into tracked changes and
    untracked files, the two being counted apart because a commit identifies
    only the first. Untracked files are listed in full (-uall) so one inside
    an untracked directory is still seen. Both kinds drop the IGNORED_PATHS
    excuses."""
    status = _run("git", "-C", str(repo), "status", "--porcelain", "-uall")
    if status is None or status.returncode != 0:
        return None
    tracked: list[str] = []
    untracked: list[str] = []
    for line in status.stdout.splitlines():
        path = line[3:]
        if is_ignored_path(path):
            continue
        (untracked if line.startswith("??") else tracked).append(path)
    return tracked, untracked


def describe_changes(changes: Changes) -> str:
    """A checkout's tree state as one phrase: clean, why it is unknown, or
    how many files are tracked-but-modified and how many are untracked."""
    if changes is None:
        return f"unknown (git status did not complete within {PROBE_TIMEOUT_S}s)"
    tracked, untracked = changes
    if not tracked and not untracked:
        return "clean"
    counts = ([f"{len(tracked)} tracked modified"] if tracked else []) + \
             ([f"{len(untracked)} untracked"] if untracked else [])
    return "DIRTY (" + ", ".join(counts) + ")"


def changed_file_lines(changes: Changes) -> list[str]:
    """Every uncommitted path, labelled by kind -- a count alone doesn't say
    whether what changed could have affected the run."""
    if changes is None:
        return []
    tracked, untracked = changes
    return ([_kv("  modified", f) for f in tracked]
            + [_kv("  untracked", f) for f in untracked])


def git_lines(repo: Path) -> tuple[list[str], Changes]:
    """A checkout's branch, commit and whether it has uncommitted changes --
    a commit alone doesn't identify what ran if the tree is dirty -- with the
    paths carrying them, or None if git could not say."""
    if not (repo / ".git").exists():
        return [_kv("path", str(repo)), _kv("git", "not a git checkout")], None
    branch = _cmd("git", "-C", str(repo), "rev-parse", "--abbrev-ref", "HEAD")
    commit = _cmd("git", "-C", str(repo), "log", "-1", "--format=%H %cI %s")
    changes = git_status(repo)
    return ([_kv("path", str(repo)), _kv("branch", branch), _kv("commit", commit),
             _kv("tree", describe_changes(changes))] + changed_file_lines(changes), changes)


def _tool_version(name: str, *version_args: str, key: str | None = None) -> str:
    """`name`'s version and the binary the run would use, one line, under `key` (default `name`)."""
    path = shutil.which(name)
    if path is None:
        return _kv(key or name, "not on PATH")
    version = _cmd(name, *version_args)
    first = version.splitlines()[0] if version else UNAVAILABLE
    return _kv(key or name, f"{first}   ({path})")


def engine_settings_lines(duckdb_file: Path | None, duckpgq_file: Path | None, neo4j_settings: str,
                          virtuoso_settings: str, qlever_settings: str) -> list[str]:
    """The configuration each engine actually runs with -- it moves timings
    more than the version does, and doesn't follow from the version string.
    duckdb is probed through `duckdb_file`, opened as the queries open it:
    temp_directory is derived from the database, so an in-memory probe would
    report a spill directory no query ever uses."""
    lines = []
    options = _cmd("sqlite3", ":memory:", "PRAGMA compile_options;")
    if options:
        names = options.split()
        lines.append(_kv("sqlite3", f"{len(names)} compile options:"))
        lines += [" " * KEY_WIDTH + line for line in textwrap.wrap(" ".join(names), width=92)]
    else:
        lines.append(_kv("sqlite3", UNAVAILABLE))
    lines += duckdb_settings_lines(duckdb_file)
    lines += duckpgq_settings_lines(duckpgq_file)
    # for engine in ("kuzu", "lbug"):  # Kùzu, disabled
    for engine in ("lbug",):
        lines.append(_kv(engine, _cypher_settings(engine)))
        buffer_pool = os.environ.get(LBUG_BUFFER_ENV)
        export_pool = os.environ.get(LBUG_EXPORT_BUFFER_ENV)
        export_threads = os.environ.get(LBUG_EXPORT_THREADS_ENV)
        lines.append(" " * KEY_WIDTH + "(in-memory; buffer pool "
                     + (f"{buffer_pool} MiB (-d);" if buffer_pool else "size not queryable;")
                     + (f" {export_pool} MiB for its export;" if export_pool else "")
                     + (f" {export_threads} threads for its export;" if export_threads else "")
                     + f" queries on at most {LBUG_QUERY_THREADS} threads;"
                     + " a class with :MAXDEPTH sets var_length_extend_max_depth to it first)")
    lines.append(_kv("neo4j", neo4j_settings))
    lines.append(_kv("virtuoso", virtuoso_settings))
    lines.append(_kv("qlever", qlever_settings))
    lines += souffle_settings_lines()
    return lines


def souffle_settings_lines() -> list[str]:
    """Soufflé's threads, and the C++ compiler, flags and preprocessor it builds each program with;
    then the interpreter's threads."""
    return souffle_compiled_lines() + [_kv(SOUFFLE_INTERPRETED_ENGINE,
                                           f"-j {souffle_threads()}" if SOUFFLE.exists() else UNAVAILABLE)]


def souffle_compiled_lines() -> list[str]:
    """Compiled Soufflé's threads, and the C++ compiler, flags and preprocessor it builds each program with."""
    config = souffle_compile_config()
    if config is None:
        return [_kv(SOUFFLE_ENGINE, UNAVAILABLE)]
    flags = " ".join(" ".join(config.get(key, "").split())
                     for key in ("std_flag", "cxx_flags", "release_cxx_flags", "definitions"))
    preprocessor = "mcpp" if shutil.which("mcpp") else "gcc -E" if shutil.which("gcc") else UNAVAILABLE
    return [_kv(SOUFFLE_ENGINE, f"-j {souffle_threads()}   compiler {config.get('compiler_id', '')} "
                                f"{config.get('compiler_version', '')} ({config.get('compiler', '')})"),
            " " * KEY_WIDTH + f"flags {flags}   link {' '.join(config.get('link_options', '').split())}",
            " " * KEY_WIDTH + f"preprocessor {preprocessor}"]


def souffle_line() -> str:
    """Soufflé's version and word size, as install/souffle.sh puts it in tools/."""
    out = _cmd(str(SOUFFLE), "--version")
    fields = {line.split(":", 1)[0]: line.split(":", 1)[1].strip() for line in (out or "").splitlines()
              if ":" in line}
    if "Version" not in fields:
        return _kv(SOUFFLE_ENGINE, f"{UNAVAILABLE}   ({SOUFFLE})")
    return _kv(SOUFFLE_ENGINE, f"{fields['Version']}, word size {fields.get('Word size', '?')}   ({SOUFFLE.resolve()})")


def duckpgq_settings_lines(duckpgq_file: Path | None) -> list[str]:
    """DuckPGQ's settings, read through `duckpgq_file` as for DuckDB (see engine_settings_lines)."""
    opened = ["-readonly", str(duckpgq_file)] if duckpgq_file is not None else []
    settings = _cmd(*DUCKPGQ_CLI, *cap_args(DUCKPGQ_ENGINE), "-csv", "-noheader", *opened, "-c",
                    "SELECT current_setting('memory_limit'), current_setting('threads'),"
                    " current_setting('temp_directory');")
    fields = next(csv.reader([settings]), []) if settings else []
    if len(fields) != 3:
        return [_kv(DUCKPGQ_ENGINE, UNAVAILABLE)]
    return [_kv(DUCKPGQ_ENGINE, f"memory_limit={fields[0]}   threads={fields[1]}   temp_directory={fields[2]}"),
            " " * KEY_WIDTH + (f"(as read from {duckpgq_file.name})" if duckpgq_file
                               else "(in-memory: no .duckpgq among the graphs)")]


def duckpgq_line() -> str:
    """DuckPGQ's version, as DuckDB 2.0 loads it, and its binary's SHA-256."""
    version = duckpgq_version()
    binary = duckpgq_binary()
    if version is None or binary is None:
        return _kv(DUCKPGQ_ENGINE, UNAVAILABLE)
    return _kv(DUCKPGQ_ENGINE, f"{version} on duckdb-2.0   sha256 {binary[1]}   ({binary[0]})")


def duckdb_settings_lines(duckdb_file: Path | None) -> list[str]:
    """Each DuckDB engine's settings, read through `duckdb_file` (see engine_settings_lines)."""
    lines = []
    opened = ["-readonly", str(duckdb_file)] if duckdb_file is not None else []
    for engine, cli in DUCKDB_CLI.items():
        settings = _cmd(*cli, *cap_args(engine), "-csv", "-noheader", *opened, "-c",
                        "SELECT current_setting('memory_limit'), current_setting('threads'),"
                        " current_setting('temp_directory');")
        fields = next(csv.reader([settings]), []) if settings else []
        lines.append(_kv(engine, f"memory_limit={fields[0]}   threads={fields[1]}   temp_directory={fields[2]}"
                                 if len(fields) == 3 else UNAVAILABLE))
    if any(not line.endswith(UNAVAILABLE) for line in lines):
        lines.append(" " * KEY_WIDTH + (f"(as read from {duckdb_file.name})" if duckdb_file
                                        else "(in-memory: no .duckdb among the graphs)"))
    return lines


CYPHER_SETTINGS = ("threads", "timeout", "var_length_extend_max_depth")


def _cypher_settings(engine: str) -> str:
    """`engine`'s `CYPHER_SETTINGS`, read in-memory, as `name=value` pairs."""
    script = cap_prefix(engine) + "".join(f"CALL current_setting('{name}') RETURN *;\n"
                                          for name in CYPHER_SETTINGS)
    out = _cmd(engine, *cap_args(engine), "-m", "csv", "-s", "-b", input=script)
    lines = [line for line in out.splitlines() if line] if out else []
    if lines[0::2] != list(CYPHER_SETTINGS) or len(lines) != 2 * len(CYPHER_SETTINGS):
        return UNAVAILABLE
    return "   ".join(f"{name}={value}" for name, value in zip(lines[0::2], lines[1::2]))


def engine_lines(python: Path, probe: dict[str, str | None]) -> list[str]:
    lines = [
        _tool_version("sqlite3", "--version"),
        *(_tool_version(cli[0], *cli[1:], "--version", key=e) for e, cli in DUCKDB_CLI.items()),
        duckpgq_line(),
        # _tool_version("kuzu", "--version"),  # Kùzu, disabled
        _tool_version("lbug", "--version"),
        *neo4j_lines(),
        virtuoso_line(),
        souffle_line(),
        scipy_line(),
    ]
    if not python.exists():
        lines.append(_kv("python", f"venv interpreter not found: {python}"))
    elif not probe:
        lines.append(_kv("python", f"{UNAVAILABLE}   ({python})"))
    else:
        lines.append(_kv("python", f"{probe.get('python')}   ({python})"))
        lines.append(_kv("networkdisk", probe.get("networkdisk")))
        lines.append(_kv("networkx", probe.get("networkx")))
    return lines


def virtuoso_line() -> str:
    """Virtuoso's server, as install/virtuoso.sh puts it in tools/."""
    done = _run(str(VIRTUOSO_T), "+help")
    version = done.stderr.splitlines()[1] if done is not None and len(done.stderr.splitlines()) > 1 else None
    return _kv("virtuoso", f"{version or UNAVAILABLE}   ({VIRTUOSO_T.resolve()})")


def scipy_line() -> str:
    """The scipy of utils/diameter.py, as install/scipy.sh puts it in tools/."""
    version = _cmd(str(SCIPY_PYTHON), "-c", "import scipy; print(scipy.__version__)")
    return _kv("scipy", f"{version or UNAVAILABLE}   ({SCIPY_PYTHON})")


def neo4j_lines() -> list[str]:
    """Neo4j's server, the Java runtime it runs on, its client's driver and
    its GDS plugin, as install/neo4j.sh and install/gds.sh put them in tools/."""
    server = _cmd("env", f"JAVA_HOME={JAVA_HOME}", str(NEO4J), "version")
    java = _run(str(JAVA_HOME / "bin" / "java"), "-version")
    java_version = (java.stderr.splitlines()[0] if java is not None and java.returncode == 0
                    and java.stderr else None)
    driver = _cmd(str(CLIENT_PYTHON), "-c", "import neo4j; print(neo4j.__version__)")
    gds = ", ".join(sorted(p.name for p in GDS.glob("*.jar")))
    return [_kv("neo4j", f"{server or UNAVAILABLE}   ({NEO4J.resolve()})"),
            _kv("java", f"{java_version or UNAVAILABLE}   ({JAVA_HOME.resolve()})"),
            _kv("neo4j driver", f"{driver or UNAVAILABLE}   ({CLIENT_PYTHON})"),
            _kv("neo4j gds", f"{gds or UNAVAILABLE}   ({GDS.resolve()})")]


def vizitig_lines(python: Path, probe: dict[str, str | None],
                  freeze: str | None) -> tuple[list[str], Changes]:
    """vizitig ships no __version__, so a checkout is identified by its git
    state and a wheel by the version pip pinned. A wheel is immutable, hence
    CLEAN: there is no working tree that could make the run irreproducible."""
    if not python.exists():
        return [_kv("vizitig", UNAVAILABLE)], None
    source = probe.get("vizitig_source")
    if source is None:
        return [_kv("vizitig", "not importable by the venv interpreter")], None
    pinned = next((l for l in (freeze or "").splitlines() if "vizitig" in l.lower()), None)
    repo = Path(source)
    if not (repo / ".git").exists():
        version = pinned.split("==", 1)[1] if pinned and "==" in pinned else None
        return ([_kv("pip", pinned), _kv("path", str(repo)),
                 _kv("install", f"pip-installed, version {version}" if version
                                 else "pip-installed, version unavailable")], CLEAN)
    lines, changes = git_lines(repo)
    return [_kv("pip", pinned)] + lines, changes


def read_freeze(python: Path) -> str | None:
    """The venv's package list, resolved once for every consumer."""
    return _cmd(str(python), "-m", "pip", "freeze") if python.exists() else None


def write_pip_log(freeze: str | None, python: Path, path: Path) -> int | None:
    """Every package installed in the venv; returns how many, or None."""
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
    if usable_cpus() != os.cpu_count():
        cores += f", {usable_cpus()} usable"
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

def _vizitig_data_dir(probe: dict[str, str | None]) -> Path | None:
    """~/.vizitig/data, where the vizitig graphs are."""
    out = probe.get("vizitig_dir")
    return Path(out) / "data" if out else None


def _sqlite_layout(path: Path) -> str:
    """The page size and free pages of a SQLite file (compacted or not); empty for other files."""
    if path.is_dir() or path.suffix in (".duckdb", ".duckpgq", ".kuzu", ".lbug", ".neo4j"):
        return ""
    try:
        with contextlib.closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as conn:
            page_size = conn.execute("PRAGMA page_size").fetchone()[0]
            free = conn.execute("PRAGMA freelist_count").fetchone()[0]
    except sqlite3.Error:
        return ""
    return f"   pages {page_size // 1024} KiB, {free} free"


def database_file_line(label: str, path: Path) -> str:
    """The databases line of one file an engine reads: its size, build time and SQLite layout."""
    return _kv(f"  {label}", f"{_human_bytes(file_size(path))}   built {_mtime(path)}{_sqlite_layout(path)}")


def database_lines(db_dir: Path, graphs: list[str], probe: dict[str, str | None]) -> list[str]:
    """Every file the engines read for each graph, and its k-mer size -- the
    exported .sqlite/.duckdb/.duckpgq/.lbug/.neo4j/.virtuoso/.souffle and signed data graph, plus the
    vizitig graph they are exported from. A timing means little without the
    size of what it ran against."""
    if not graphs:
        return [_kv("(none)", "no graph ran")]
    data_dir = _vizitig_data_dir(probe)
    lines = [_kv("db dir", str(db_dir)),
             _kv("vizitig dir", str(data_dir) if data_dir else UNAVAILABLE)]
    for graph in graphs:
        sqlite_file = db_dir / f"{graph}.sqlite"
        info = (_cmd("sqlite3", "-readonly", "-separator", "   2×nodes=", str(sqlite_file),
                     "SELECT k, 2 * (SELECT COUNT(*) FROM nodes) FROM graph_info;")
                if sqlite_file.exists() else None)
        lines.append(f"{graph}" + (f"   k={info}" if info else ""))
        candidates = [(s, db_dir / f"{graph}{s}")
                      for s in (".sqlite", ".duckdb", ".duckpgq", ".lbug", ".neo4j", ".virtuoso", ".souffle",
                                SIGNED_SQLITE_SUFFIX)]
        if data_dir is not None:
            candidates += [(".db", data_dir / f"{graph}.db")]
        found = False
        for label, path in candidates:
            if path.exists():
                found = True
                lines.append(database_file_line(label, path))
        if not found:
            lines.append(_kv("  files", "none found"))
    return lines


# --- the file ---------------------------------------------------------------

def write_environment_log(path: Path, run_fields: list[tuple[str, str]], *, python: Path,
                           repo: Path, db_dir: Path, graphs: list[str],
                           pip_path: Path, neo4j_settings: str, virtuoso_settings: str, qlever_settings: str,
                           storage: list[tuple[str, Path]] | None = None,
                           databases: bool = True) -> list[tuple[str, Changes]]:
    """Writes everything known before the first experiment. `run_fields` is
    the caller's own account of the invocation (flags, what was selected).
    Returns the checkouts not known to be clean, as (name, changes) -- a
    checkout git could not read at all being (name, None)."""
    probe = probe_venv(python)
    freeze = read_freeze(python)
    n_packages = write_pip_log(freeze, python, pip_path)
    repo_lines, repo_changes = git_lines(repo)
    viz_lines, viz_changes = vizitig_lines(python, probe, freeze)
    duckdb_file = next((db_dir / f"{g}.duckdb" for g in graphs
                        if (db_dir / f"{g}.duckdb").exists()), None)
    duckpgq_file = next((db_dir / f"{g}.duckpgq" for g in graphs
                         if (db_dir / f"{g}.duckpgq").exists()), None)
    blocks = [
        _section("run", [_kv(k, v) for k, v in run_fields]),
        _section("benchmark repo", repo_lines),
        _section("engines", engine_lines(python, probe)),
        _section("engine settings", engine_settings_lines(duckdb_file, duckpgq_file, neo4j_settings, virtuoso_settings,
                                                            qlever_settings)),
        _section("vizitig", viz_lines),
        _section("machine", machine_lines()),
        _section("storage", storage_lines([("db dir", db_dir), ("run dir", path.parent), *(storage or [])])),
        _section("load", load_lines()),
        _section("databases", database_lines(db_dir, graphs, probe) if databases
                 else [_kv("(per graph)", "in the [databases: <graph>] sections below, once exported")]),
        _section("packages", [_kv("venv", str(python)),
                              _kv("pip freeze", f"{n_packages} packages, in {pip_path.name}"
                                                 if n_packages is not None else UNAVAILABLE)]),
    ]
    path.write_text("\n".join(blocks))
    return [(name, c) for name, c in (("benchmark repo", repo_changes), ("vizitig", viz_changes))
            if c is None or any(c)]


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


def _append_to_section(path: Path, title: str, line: str) -> None:
    """Appends `line` to the [title] section, opened unless it is the file's last."""
    headers = [h for h in path.read_text().splitlines() if h.startswith("[")]
    with open(path, "a") as f:
        f.write(("" if headers and headers[-1] == f"[{title}]" else f"\n[{title}]\n") + line + "\n")


def append_eviction_failure(path: Path, graph: str, engine: str, reason: str) -> None:
    """Records an engine block that may have started warm, under a
    [cache eviction failed] section, opened unless it is the file's last."""
    _append_to_section(path, "cache eviction failed", _kv(f"{graph} {engine}", reason))


def append_section(path: Path, title: str, lines: list[str]) -> None:
    """Appends a [title] section, e.g. one per graph of a full run."""
    with open(path, "a") as f:
        f.write("\n" + _section(title, lines))


def append_database_line(path: Path, graph: str, label: str, file: Path) -> None:
    """Records a file exported for `graph` under its [databases: <graph>]
    section, reopened unless it is the file's last."""
    _append_to_section(path, f"databases: {graph}", database_file_line(label, file))


def graph_database_lines(db_dir: Path, graph: str, vizitig_dir: Path) -> list[str]:
    """database_lines() of one graph, the vizitig graph read from `vizitig_dir`."""
    return database_lines(db_dir, [graph], {"vizitig_dir": str(vizitig_dir)})


def append_interrupted(path: Path, started: float, n_experiments: int, reason: str) -> None:
    """Closes the file on a run that died. Neither this section nor
    [completed] means it was killed outright (SIGKILL), leaving nothing able
    to record it."""
    lines = [
        _kv("stopped", time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())),
        _kv("ran for", _duration(started)),
        _kv("reason", reason),
        _kv("experiments", f"{n_experiments} completed before it stopped"),
        _kv("results", "time.csv / result.csv hold those experiments;"
                       " mismatches.log is written after the run, so there is none"),
    ]
    with open(path, "a") as f:
        f.write("\n" + _section("interrupted", lines))
