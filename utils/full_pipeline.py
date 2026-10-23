"""What a full run (benchmark_full.py) does around the queries: the checks
that it has a whole node and a local disk, the warm-up of the engines, and,
for each graph, getting its vizitig graph (copied or built), exporting what
the selected engines read, and deleting it all afterwards, each step timed
in build.csv."""

import csv
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from utils.config import FullConfig, Build
from utils.console import dim, format_bytes, format_ms, green, red, yellow
from utils.engines import NEO4J_ENGINE, PY_ENGINES, SIGNED_SQLITE_SUFFIX, TIGERGRAPH_ENGINES
from utils.environment import append_section, duckdb_settings_lines, file_size, graph_database_lines
from utils.execution import ENGINE_FAILURES
from utils.neo4j_server import CLIENT_PYTHON, JAVA_HOME
from utils.run import GraphHooks
from utils.run_state import CODE_DIR, PYTHON, STATE

BUILD_DIR = CODE_DIR / "build_graphs"
EXPORT_DIR = CODE_DIR / "export_dbs"
# disk filesystems whose files posix_fadvise(DONTNEED) drops from the page cache
LOCAL_FILESYSTEMS = ("ext2", "ext3", "ext4", "xfs", "btrfs", "f2fs")
# seconds a stopped step gets to clean up after SIGTERM, before SIGKILL
STOP_GRACE_S = 150
LOG_TAIL_LINES = 30
# build.csv status of a step killed by SIGKILL with no message, likely by the OOM killer
KILLED = "KILLED"


# --- checks before the run -----------------------------------------------------

def whole_node_problem() -> str | None:
    """Why this process does not have a whole node to itself, if it does not."""
    if "OAR_JOB_ID" not in os.environ:
        return "not inside an OAR job (OAR_JOB_ID is unset)"
    nodefile = os.environ.get("OAR_NODEFILE")
    if not nodefile:
        return "OAR_NODEFILE is unset"
    try:
        hosts = {line.strip() for line in Path(nodefile).read_text().splitlines() if line.strip()}
    except OSError as exc:
        return f"cannot read OAR_NODEFILE: {exc}"
    if len(hosts) != 1:
        return f"the job holds {len(hosts)} hosts ({', '.join(sorted(hosts))}); a full run uses one"
    cpus = os.cpu_count() or 0
    usable = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else cpus
    if usable != cpus:
        return f"the job may use {usable} of the node's {cpus} CPUs"
    return None


def filesystem_type(path: Path) -> str | None:
    """The type of the filesystem holding `path`, from /proc/mounts (Linux); None elsewhere."""
    try:
        mounts = Path("/proc/mounts").read_text().splitlines()
    except OSError:
        return None
    best, kind = "", None
    resolved = str(path.resolve())
    for line in mounts:
        fields = line.split()
        if len(fields) < 3:
            continue
        mount = fields[1].replace("\\040", " ")
        if (resolved == mount or resolved.startswith(mount.rstrip("/") + "/")) and len(mount) >= len(best):
            best, kind = mount, fields[2]
    return kind


def vizitig_sources(vizitig_dir: Path, graph: str) -> list[Path]:
    """The files of `graph` that full mode may copy from `vizitig_dir`: its .db.gz, then its .db, if present."""
    data = vizitig_dir / "data"
    return [p for p in (data / f"{graph}.db.gz", data / f"{graph}.db") if p.is_file()]


def local_root_path(template: str) -> Path:
    """The local root a config names, "{job}" being $OAR_JOB_ID (or local-<pid> outside OAR)."""
    job = os.environ.get("OAR_JOB_ID") or f"local-{os.getpid()}"
    return Path(template.replace("{job}", job)).expanduser().resolve()


def local_root_problem(root: Path) -> str | None:
    """Why `root` cannot be a full run's local root, if it cannot."""
    if root.exists() and (not root.is_dir() or any(root.iterdir())):
        return f"{root} exists and is not an empty directory"
    anchor = root
    while not anchor.exists():
        anchor = anchor.parent
    kind = filesystem_type(anchor)
    if kind is not None and kind not in LOCAL_FILESYSTEMS:
        return (f"{root} is on a {kind} filesystem, not on a local disk "
                f"({', '.join(LOCAL_FILESYSTEMS)}); set local_root in the config")
    return None


# graph name -> build script and its argument
BUILD_SCRIPTS: list[tuple[re.Pattern[str], str, Callable[[re.Match[str]], list[str]]]] = [
    (re.compile(r"cic_k31_f1"), "build_cic.sh", lambda m: []),
    (re.compile(r"human_chr(0[1-9]|1\d|2[0-2]|X|Y)_k31_f1"), "build_human_chr.sh",
     lambda m: [m[1].lstrip("0")]),
    (re.compile(r"covid_(?!000000)(\d{6})g_k31_f1"), "build_covid_pangenome.sh", lambda m: [str(int(m[1]))]),
    (re.compile(r"wheat_chr([1-7][ABD])_k31_f1"), "build_wheat_chr.sh", lambda m: [m[1]]),
]


def build_command(graph: str) -> list[str] | None:
    """The build_graphs/ command that builds `graph`, None if no script does."""
    for pattern, script, args in BUILD_SCRIPTS:
        match = pattern.fullmatch(graph)
        if match:
            return [str(BUILD_DIR / script), *args(match)]
    return None


# --- the local root --------------------------------------------------------------

@dataclass
class LocalRoot:
    """The node-local directory a full run keeps every graph and export in."""
    root: Path

    @property
    def vizitig_dir(self) -> Path:
        return self.root / "vizitig"

    @property
    def vizitig_data(self) -> Path:
        return self.vizitig_dir / "data"

    @property
    def dbs(self) -> Path:
        return self.root / "dbs"

    @property
    def tmp(self) -> Path:
        return self.root / "tmp"

    @property
    def scratch(self) -> Path:
        return self.root / "scratch"

    def create(self) -> None:
        """Creates the directories and points every child process, and this one, at them."""
        for d in (self.vizitig_data, self.dbs, self.tmp, self.scratch):
            d.mkdir(parents=True, exist_ok=True)
        os.environ["VIZITIG_DIR"] = str(self.vizitig_dir)
        os.environ["DBG_DBS_DIR"] = str(self.dbs)
        os.environ["TMPDIR"] = str(self.tmp)
        os.environ["VIZITIG_TMP_DIR"] = str(self.tmp) + os.sep
        tempfile.tempdir = str(self.tmp)

    def remove(self, path: Path) -> None:
        """Removes `path` (a symlink itself, not its target), which must lie inside the local root."""
        resolved = path.parent.resolve() / path.name
        if not resolved.is_relative_to(self.root) or resolved == self.root:
            raise RuntimeError(f"refusing to remove {path}: not inside the local root {self.root}")
        if resolved.is_symlink() or resolved.is_file():
            resolved.unlink()
        elif resolved.is_dir():
            shutil.rmtree(resolved)

    def empty(self) -> None:
        """Removes everything a graph left, keeping the directories."""
        for d in (self.vizitig_dir, self.dbs, self.tmp):
            for child in d.iterdir():
                if child != self.vizitig_data:
                    self.remove(child)
        for child in self.vizitig_data.iterdir():
            self.remove(child)

    def destroy(self) -> None:
        shutil.rmtree(self.root, ignore_errors=True)


# --- warm-up -------------------------------------------------------------------

def warm_up(engines: list[str]) -> None:
    """Runs each selected engine's binaries once, untimed, so that none pays
    for reading them from NFS in its first timed run."""
    commands: dict[str, list[tuple[list[str], str | None]]] = {
        **{engine: [([sys.executable, "-c", "import csv, json, urllib.request"], None)]
           for engine in TIGERGRAPH_ENGINES},
        "sqlite3": [(["sqlite3", ":memory:", "SELECT 1;"], None)],
        "duckdb": [(["duckdb", ":memory:", "-c", "SELECT 1"], None)],
        # "kuzu": [(["kuzu", "-m", "csv", "-s", "-b"], "RETURN 1;")],  # Kùzu, disabled
        "lbug": [(["lbug", "-m", "csv", "-s", "-b"], "RETURN 1;")],
        NEO4J_ENGINE: [([str(CLIENT_PYTHON), "-c", "import neo4j"], None),
                       ([str(JAVA_HOME / "bin" / "java"), "-version"], None)],
    }
    py = [([str(PYTHON), "-c", "import networkx, networkdisk, vizitig"], None)]
    for engine in engines:
        for cmd, stdin in commands.get(engine, py if engine in PY_ENGINES else []):
            try:
                done = subprocess.run(cmd, input=stdin, capture_output=True, text=True, timeout=300)
                failed = done.returncode != 0
            except (OSError, subprocess.SubprocessError):
                failed = True
            if failed:
                print(yellow(f"! warm-up of {engine} failed: {' '.join(cmd)}"))


# --- the steps of each graph ------------------------------------------------------

def _size(path: Path) -> int:
    return file_size(path) if path.exists() else 0


@dataclass
class Stage:
    """One export of a graph: the stages it reads, the engines that need it
    (None: always), its command, and what it leaves, relative to the local root."""
    name: str
    needs: tuple[str, ...]
    engines: tuple[str, ...] | None
    command: Callable[[str], list[str]] | None  # None: done in Python (the move into dbs/)
    outputs: Callable[[LocalRoot, str], list[Path]]


def _data(*suffixes: str) -> Callable[[LocalRoot, str], list[Path]]:
    return lambda root, g: [root.vizitig_data / f"{g}{s}" for s in suffixes]


def _dbs(*suffixes: str) -> Callable[[LocalRoot, str], list[Path]]:
    return lambda root, g: [root.dbs / f"{g}{s}" for s in suffixes]


# the exports export_all.sh moves from the vizitig data directory into dbs/
MOVED_SUFFIXES = (".sqlite", SIGNED_SQLITE_SUFFIX, ".duckdb", "_csv", "_parquet")

# TODO @Rémi (begin) functions to create the virtuoso databases
# RDF export for Virtuoso
def _export_rdf_simple(g: str) -> list[str]:
    """Export SQLite database to simple format .nt file for Virtuoso."""
    return [str(PYTHON), str(EXPORT_DIR / "export_rdf.py"),
            "--vizitig-db-name", g,
            "--nt-output-dir", str(STATE.db_dir),
            "--export-simple"]


def _create_virtuoso_container(g: str) -> list[str]:
    """Create Docker container and load RDF data for Virtuoso."""
    return [str(PYTHON), str(CODE_DIR / "create_virtuoso_containers.py"), g,
            "--rdf-dir", str(STATE.db_dir)]


# Virtuoso database directory is separate from other dbs
VIRTUOSO_DBS_DIR = CODE_DIR / "dbs" / "virtuoso_dbs"

def _virtuoso_db(g: str) -> list[Path]:
    """Virtuoso database directory for a graph."""
    return [VIRTUOSO_DBS_DIR / g]
# TODO @Rémi (end) functions to create the virtuoso databases

# the export stage that makes each engine's database
ENGINE_STAGE = {"sqlite3": "sqlite", "duckdb": "duckdb", "lbug": "lbug", NEO4J_ENGINE: "neo4j",
                **{engine: "tigergraph" for engine in TIGERGRAPH_ENGINES},
                "virtuoso": "vrituoso.sqlite",
                **{engine: "signed graph" for engine in PY_ENGINES}}

# TODO @Rémi : need to add the virtuoso engine here
#   engine name "virtuoso", extension of query files "virtuoso.sparql"
# in the order export_all.sh runs them
STAGES = (
    Stage("sqlite", (), None, lambda g: [str(PYTHON), str(EXPORT_DIR / "export_sqlite.py"), g], _data(".sqlite")),
    # NetworkDisk, disabled
    # Stage("signed graph", (), tuple(PY_ENGINES),
    #       lambda g: [str(PYTHON), str(EXPORT_DIR / "export_signed_data_graph.py"), g],
    #       _data(SIGNED_DATA_GRAPH_SUFFIX)),
    Stage("signed graph", ("sqlite",), tuple(PY_ENGINES),
          lambda g: [str(PYTHON), str(EXPORT_DIR / "export_signed_sqlite.py"), g],
          _data(SIGNED_SQLITE_SUFFIX)),
    Stage("csv", ("sqlite",), None, lambda g: [str(EXPORT_DIR / "export_csv.sh"), g], _data("_csv")),
    Stage("duckdb", ("sqlite",), ("duckdb",), lambda g: [str(EXPORT_DIR / "export_parquet.sh"), g],
          _data(".duckdb", "_parquet")),
    Stage("move into dbs", (), None, None, _dbs(*MOVED_SUFFIXES)),
    # Kùzu, disabled
    # Stage("kuzu", ("csv", "move into dbs"), ("kuzu",), lambda g: [str(EXPORT_DIR / "export_pg.sh"), g, "kuzu"],
    #       _dbs(".kuzu", ".kuzu.wal")),
    Stage("lbug", ("csv", "move into dbs"), ("lbug",), lambda g: [str(EXPORT_DIR / "export_pg.sh"), g, "lbug"],
          _dbs(".lbug", ".lbug.wal")),
    Stage("neo4j", ("csv", "move into dbs"), (NEO4J_ENGINE,), lambda g: [str(EXPORT_DIR / "export_neo4j.sh"), g],
          _dbs(".neo4j")),
    #TODO @Rémi type error below wrt previous version. See why
    # Virtuoso: export RDF then create container
    Stage("rdf", ("sqlite",), ("virtuoso",), _export_rdf_simple, _dbs(".nt")),
    Stage("virtuoso", ("rdf",), ("virtuoso",), _create_virtuoso_container, _virtuoso_db),
    Stage("tigergraph", ("csv", "move into dbs"), TIGERGRAPH_ENGINES,
          lambda g: [sys.executable, str(EXPORT_DIR / "export_tigergraph.py"), g], _dbs(".tigergraph")),
)


@dataclass
class BuildRow:
    graph: str
    step: str
    ms: float | None
    status: str
    size: int | None


def _group_alive(proc: subprocess.Popen) -> bool:
    proc.poll()
    try:
        os.killpg(proc.pid, 0)
    except (ProcessLookupError, PermissionError):
        return False
    return True


def stop_group(proc: subprocess.Popen) -> None:
    """Stops a step's whole process group, leader and children alike: SIGTERM,
    then SIGKILL if any is left after STOP_GRACE_S (or on a second Ctrl-C)."""
    try:
        os.killpg(proc.pid, signal.SIGTERM)
        deadline = time.monotonic() + STOP_GRACE_S
        while _group_alive(proc) and time.monotonic() < deadline:
            time.sleep(0.2)
    except (ProcessLookupError, PermissionError, KeyboardInterrupt):
        pass
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass
    proc.wait()


def failure_status(returncode: int, log: str) -> str:
    """export.csv status of a step that exited with `returncode`, its output being `log`."""
    for failure, pattern in ENGINE_FAILURES:
        if failure in ("oom", "diskfull") and pattern.search(log):
            return failure.upper()
    # on a whole node held by the run, a SIGKILL with no message comes from the OOM killer
    if returncode in (-signal.SIGKILL, 128 + signal.SIGKILL):
        return "OOM"
    return "ERROR"


class FullHooks(GraphHooks):
    """Copies or builds each graph, exports it, and deletes it after its engine blocks."""

    def __init__(self, full: FullConfig, root: LocalRoot, engines: list[str], builds: dict[str, Build]) -> None:
        self.full, self.root, self.engines, self.builds = full, root, engines, builds
        self.rows: list[BuildRow] = []
        self.run_dir = Path()
        self.duckdb_settings_logged = False

    def start(self, run_dir: Path) -> None:
        self.run_dir = run_dir
        (run_dir / "export_logs").mkdir(exist_ok=True)

    def _record(self, graph: str, step: str, ms: float | None, status: str, size: int | None,
                log: Path | None = None) -> None:
        self.rows.append(BuildRow(graph, step, ms, status, size))
        timing = format_ms(ms) if ms is not None else ""
        detail = f"  {dim(format_bytes(size))}" if size else ""
        if status == "ok":
            print(f"  {green('✓')} {step} {dim(timing)}{detail}")
        elif status == "SKIPPED":
            print(dim(f"  - {step}: SKIPPED"))
        else:
            print(red(f"  ✗ {step}: {status}") + (f" {dim(timing)}" if timing else ""))
            tail = ""
            if log is not None and log.exists():
                tail = "\n".join(log.read_text(errors="replace").splitlines()[-LOG_TAIL_LINES:])
            STATE.errlog.write(f"===== BUILD {status} | {graph} | {step} =====\n"
                               + (f"(last lines of {log})\n{tail}\n" if log is not None else "") + "\n")
            STATE.errlog.flush()
        sys.stdout.flush()

    def _run_step(self, graph: str, step: str, cmd: list[str], outputs: list[Path]) -> bool:
        """Runs one step's command, its output logged in export_logs/<graph>/; records it."""
        log = self.run_dir / "export_logs" / graph / (re.sub(r"\W+", "_", step) + ".log")
        log.parent.mkdir(parents=True, exist_ok=True)
        start = time.perf_counter()
        with open(log, "wb") as out:
            try:
                proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
                                        start_new_session=True)
            except OSError as exc:
                out.write(f"{exc}\n".encode())
                self._record(graph, step, None, "ERROR", None, log)
                return False
            try:
                proc.wait()
            except BaseException:
                stop_group(proc)
                self._record(graph, step, (time.perf_counter() - start) * 1000, "INTERRUPTED", None, log)
                raise
        ms = (time.perf_counter() - start) * 1000
        if proc.returncode != 0:
            self._record(graph, step, ms, failure_status(proc.returncode, log.read_text(errors="replace")),
                         None, log)
            return False
        self._record(graph, step, ms, "ok", sum(_size(p) for p in outputs))
        return True

    def _timed(self, graph: str, step: str, action: Callable[[], object], outputs: list[Path]) -> bool:
        """Runs one step done in Python; records it."""
        start = time.perf_counter()
        try:
            action()
        except (OSError, RuntimeError) as exc:
            self._record(graph, step, (time.perf_counter() - start) * 1000, "ERROR", None)
            STATE.errlog.write(f"{exc}\n\n")
            STATE.errlog.flush()
            return False
        except BaseException:
            self._record(graph, step, (time.perf_counter() - start) * 1000, "INTERRUPTED", None)
            raise
        self._record(graph, step, (time.perf_counter() - start) * 1000, "ok",
                     sum(_size(p) for p in outputs) if outputs else None)
        return True

    def _copy_build_log(self, graph: str, source: Path) -> None:
        log = source / "data" / f".{graph}.log"
        if log.exists():
            dest = self.run_dir / "export_logs" / graph / "vizitig_build.log"
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(log, dest)

    def _get_graph(self, graph: str) -> bool:
        db = self.root.vizitig_data / f"{graph}.db"
        if self.full.source == "export":
            sources = vizitig_sources(self.full.vizitig_dir, graph)
            source = sources[0] if sources else self.full.vizitig_dir / "data" / f"{graph}.db"
            if source.name.endswith(".gz"):
                # decompressed straight from vizitig_dir onto the local disk
                done = self._run_step(graph, "copy and decompress vizitig graph",
                                      ["sh", "-c", 'pigz -dc "$1" > "$2"', "sh", str(source), str(db)], [db])
                if not done:
                    self.root.remove(db)
            else:
                done = self._timed(graph, "copy vizitig graph", lambda: shutil.copyfile(source, db), [db])
            self._copy_build_log(graph, self.full.vizitig_dir)
            return done
        try:
            return self._run_step(graph, "build vizitig graph", self.builds[graph].command(), [db])
        finally:
            self._copy_build_log(graph, self.root.vizitig_dir)

    def _move_into_dbs(self, graph: str) -> None:
        for path in _data(*MOVED_SUFFIXES)(self.root, graph):
            if path.exists():
                path.rename(self.root.dbs / path.name)

    def before_graph(self, dbname: str) -> bool:
        print(f"Preparing {dbname} ({'copied' if self.full.source == 'export' else 'built'}, then exported)")
        if not self._get_graph(dbname):
            print(yellow(f"! {dbname} skipped: no vizitig graph (see errors.log)"))
            return False
        for key in [k for k in STATE.lost_exports if k[0] == dbname]:
            del STATE.lost_exports[key]
        done: set[str] = set()
        # stage that did not succeed -> (the failed stage behind it, that stage's status)
        failed: dict[str, tuple[str, str]] = {}
        for stage in STAGES:
            if stage.engines is not None and not any(e in self.engines for e in stage.engines):
                continue
            missing = [need for need in stage.needs if need not in done]
            if missing:
                self._record(dbname, stage.name, None, "SKIPPED", None)
                failed[stage.name] = failed.get(missing[0], (missing[0], "ERROR"))
                continue
            outputs = stage.outputs(self.root, dbname)
            if stage.command is None:
                ok = self._timed(dbname, stage.name, lambda: self._move_into_dbs(dbname), outputs)
            else:
                ok = self._run_step(dbname, stage.name, stage.command(dbname), outputs)
            if ok:
                done.add(stage.name)
            else:
                failed[stage.name] = (stage.name, self.rows[-1].status)
                for path in outputs:
                    self.root.remove(path)
        for engine in self.engines:
            cause = failed.get(ENGINE_STAGE.get(engine, "")) or failed.get("move into dbs")
            if cause is not None:
                STATE.lost_exports[(dbname, engine)] = cause
        self._run_step(dbname, "sync", ["sync"], [])
        append_section(STATE.env_log, f"databases: {dbname}",
                       graph_database_lines(self.root.dbs, dbname, self.root.vizitig_dir))
        duckdb_file = self.root.dbs / f"{dbname}.duckdb"
        if not self.duckdb_settings_logged and duckdb_file.exists():
            append_section(STATE.env_log, "duckdb settings", duckdb_settings_lines(duckdb_file))
            self.duckdb_settings_logged = True
        print()
        return True

    def after_graph(self, dbname: str) -> None:
        self._timed(dbname, "delete", self.root.empty, [])

    def write(self, run_dir: Path) -> None:
        with open(run_dir / "export.csv", "w", newline="") as f:
            writer = csv.writer(f, lineterminator="\n")
            writer.writerow(["database", "step", "time (in ms)", "status", "size (bytes)"])
            for r in self.rows:
                writer.writerow([r.graph, r.step, "" if r.ms is None else f"{r.ms:.0f}", r.status,
                                 "" if r.size is None else r.size])


def selected_stages(engines: list[str]) -> list[str]:
    """The export stages a run with `engines` goes through."""
    return [s.name for s in STAGES if s.engines is None or any(e in engines for e in s.engines)]
