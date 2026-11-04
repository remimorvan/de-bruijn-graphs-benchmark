"""What a full run (benchmark_full.py) does around the queries: the checks
that it has a whole node and a local disk, and, for each graph, getting its
vizitig graph (copied or built), making each export just before the first
engine block that reads it and deleting it after the last, each step timed
in export.csv."""

import csv
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import traceback
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from utils.config import FullConfig, Build
from utils.console import dim, format_bytes, format_ms, green, red, yellow
from utils.engines import DUCKDB_CLI, DUCKPGQ_ENGINE, NEO4J_ENGINE, PY_ENGINES, SIGNED_SQLITE_SUFFIX
from utils.duckpgq_runtime import PYTHON as PGQ_PYTHON, EXPORTER as PGQ_EXPORTER
from utils.environment import (append_database_line, append_section, duckdb_settings_lines, duckpgq_settings_lines, file_size,
                               graph_database_lines)
from utils.execution import ENGINE_FAILURES, SIGKILLED, stop_group
from utils.run import GraphHooks
from utils.run_state import CODE_DIR, PYTHON, STATE

BUILD_DIR = CODE_DIR / "build_graphs"
PEAK_RSS = CODE_DIR / "utils" / "peak_rss.py"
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
    (re.compile(r"barley_chr([1-7]H)_k31_f1"), "build_barley_chr.sh", lambda m: [m[1]]),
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


# --- the steps of each graph ------------------------------------------------------

def _size(path: Path) -> int:
    return file_size(path) if path.exists() else 0


def export_paths(root: LocalRoot, graph: str, suffixes: tuple[str, ...]) -> list[Path]:
    """Where the exports of `graph` with `suffixes` may be: dbs/, and the vizitig data directory they are written into."""
    return [d / f"{graph}{s}" for s in suffixes for d in (root.dbs, root.vizitig_data)]


@dataclass
class Stage:
    """One export of a graph: the stages it reads, the engines that need it
    (None: always, made before the first engine block), its command, the
    suffixes of what it leaves in dbs/, and whether it writes them into the
    vizitig data directory first (moved into dbs/ once it succeeds)."""
    name: str
    needs: tuple[str, ...]
    engines: tuple[str, ...] | None
    command: Callable[[str], list[str]]
    suffixes: tuple[str, ...]
    in_data: bool
    # outputs no engine reads, deleted as soon as the stage succeeds
    unread: tuple[str, ...] = ()
    # its label in environment.log's [databases: <graph>] section, None if not listed there
    listed: str | None = None

    def locations(self, root: LocalRoot, graph: str) -> list[Path]:
        return export_paths(root, graph, self.suffixes)

    def written(self, root: LocalRoot, graph: str) -> list[Path]:
        where = root.vizitig_data if self.in_data else root.dbs
        return [where / f"{graph}{s}" for s in self.suffixes]


# the export stage that makes each engine's database
ENGINE_STAGE = {DUCKPGQ_ENGINE: "duckpgq", "sqlite3": "sqlite", "lbug": "lbug", NEO4J_ENGINE: "neo4j", "virtuoso": "virtuoso",
                **{engine: "duckdb" for engine in DUCKDB_CLI},
                **{engine: "signed graph" for engine in PY_ENGINES}}

# in the order export_all.sh runs them
STAGES = (
    Stage("sqlite", (), None, lambda g: [str(PYTHON), str(EXPORT_DIR / "export_sqlite.py"), g], (".sqlite",), True),
    # NetworkDisk, disabled
    # Stage("signed graph", (), tuple(PY_ENGINES),
    #       lambda g: [str(PYTHON), str(EXPORT_DIR / "export_signed_data_graph.py"), g],
    #       (SIGNED_DATA_GRAPH_SUFFIX,), True),
    Stage("signed graph", ("sqlite",), tuple(PY_ENGINES),
          lambda g: [str(PYTHON), str(EXPORT_DIR / "export_signed_sqlite.py"), g],
          (SIGNED_SQLITE_SUFFIX,), True, listed=SIGNED_SQLITE_SUFFIX),
    Stage("csv", ("sqlite",), None, lambda g: [str(EXPORT_DIR / "export_csv.sh"), g], ("_csv",), True),
    Stage("duckdb", ("sqlite",), tuple(DUCKDB_CLI), lambda g: [str(EXPORT_DIR / "export_parquet.sh"), g],
          (".duckdb", "_parquet"), True, unread=("_parquet",), listed=".duckdb"),
    Stage("duckpgq", ("duckdb",), (DUCKPGQ_ENGINE,),
          lambda g: [str(PGQ_PYTHON), str(PGQ_EXPORTER), g],
          (".duckpgq",), False, listed=".duckpgq"),
    # Kùzu, disabled
    # Stage("kuzu", ("csv",), ("kuzu",), lambda g: [str(EXPORT_DIR / "export_pg.sh"), g, "kuzu"],
    #       (".kuzu", ".kuzu.wal"), False, listed=".kuzu"),
    Stage("lbug", ("csv",), ("lbug",), lambda g: [str(EXPORT_DIR / "export_pg.sh"), g, "lbug"],
          (".lbug", ".lbug.wal"), False, listed=".lbug"),
    Stage("neo4j", ("csv",), (NEO4J_ENGINE,), lambda g: [str(EXPORT_DIR / "export_neo4j.sh"), g],
          (".neo4j",), False, listed=".neo4j"),
    Stage("virtuoso", ("sqlite",), ("virtuoso",),
          lambda g: [str(PYTHON), str(EXPORT_DIR / "export_virtuoso.py"), g], (".virtuoso",), False,
          listed=".virtuoso"),
)
STAGE_BY_NAME = {s.name: s for s in STAGES}


def stage_closure(name: str) -> set[str]:
    """The stage `name` and every stage it reads, directly or not."""
    seen: set[str] = set()
    todo = [name]
    while todo:
        current = todo.pop()
        if current not in seen:
            seen.add(current)
            todo.extend(STAGE_BY_NAME[current].needs)
    return seen


@dataclass
class BuildRow:
    graph: str
    step: str
    ms: float | None
    status: str
    size: int | None
    # the step's largest process, from utils/peak_rss.py; None for a step done in Python
    peak_rss: int | None = None
    # processes of the job the kernel's OOM killer killed during the step; None if not readable
    oom_kills: int | None = None


def oom_kills() -> int | None:
    """How many processes of our memory cgroup (cgroup v1 or v2) the kernel's OOM
    killer has killed so far; None without a readable memory cgroup."""
    try:
        lines = Path("/proc/self/cgroup").read_text().splitlines()
    except OSError:
        return None
    for line in lines:
        _, controllers, path = line.split(":", 2)
        if "memory" in controllers.split(","):
            counters = Path("/sys/fs/cgroup/memory" + path) / "memory.oom_control"
        elif controllers == "":
            counters = Path("/sys/fs/cgroup" + path) / "memory.events"
        else:
            continue
        try:
            for counter in counters.read_text().splitlines():
                name, _, value = counter.partition(" ")
                if name == "oom_kill":
                    return int(value)
        except (OSError, ValueError):
            continue
    return None


def failure_status(returncode: int, log: str, oom_killed: int | None = None) -> str:
    """export.csv status of a step that exited with `returncode`, its output being `log`,
    during which the OOM killer killed `oom_killed` processes of the job (None: unknown)."""
    for failure, pattern in ENGINE_FAILURES:
        if failure in ("oom", "diskfull") and pattern.search(log):
            return failure.upper()
    if oom_killed is not None:
        return "OOM" if oom_killed > 0 else "ERROR"
    # on a whole node held by the run, a SIGKILL with no message comes from the OOM killer
    if returncode in SIGKILLED:
        return "OOM"
    return "ERROR"


class FullHooks(GraphHooks):
    """Copies or builds each graph, makes each export just before the first
    engine block that reads it, and deletes it after the last one."""

    def __init__(self, full: FullConfig, root: LocalRoot, builds: dict[str, Build]) -> None:
        self.full, self.root, self.builds = full, root, builds
        self.rows: list[BuildRow] = []
        self.run_dir = Path()
        self.duckdb_settings_logged = False
        # the current graph's stages: succeeded, failed (-> the failed stage behind it, its status), still on disk
        self.done: set[str] = set()
        self.failed: dict[str, tuple[str, str]] = {}
        self.live: list[str] = []

    def start(self, run_dir: Path) -> None:
        self.run_dir = run_dir
        (run_dir / "export_logs").mkdir(exist_ok=True)

    def _record(self, graph: str, step: str, ms: float | None, status: str, size: int | None,
                log: Path | None = None, peak_rss: int | None = None, oom_killed: int | None = None) -> None:
        self.rows.append(BuildRow(graph, step, ms, status, size, peak_rss, oom_killed))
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
            oom_line = ("" if oom_killed is None
                        else f"the kernel's OOM killer killed {oom_killed} process(es) of the job during this step\n"
                        if oom_killed else "no OOM kill counted during this step\n")
            STATE.errlog.write(f"===== BUILD {status} | {graph} | {step} =====\n"
                               + (f"(last lines of {log})\n{tail}\n" if log is not None else "") + oom_line + "\n")
            STATE.errlog.flush()
        sys.stdout.flush()

    def _run_step(self, graph: str, step: str, cmd: list[str], outputs: list[Path],
                  timeout_s: float | None = None) -> bool:
        """Runs one step's command, its output logged in export_logs/<graph>/, stopped
        (TIMEOUT) after `timeout_s` if given; records it, with its peak RSS and the
        OOM kills counted while it ran."""
        log = self.run_dir / "export_logs" / graph / (re.sub(r"\W+", "_", step) + ".log")
        log.parent.mkdir(parents=True, exist_ok=True)
        fd, peak_path = tempfile.mkstemp(prefix="peak_rss.")
        os.close(fd)
        kills_before = oom_kills()

        def killed() -> int | None:
            kills_after = oom_kills()
            return None if kills_before is None or kills_after is None else kills_after - kills_before

        def record(ms: float | None, status: str, size: int | None, log: Path | None = None) -> None:
            try:
                peak = int(Path(peak_path).read_text())
            except (OSError, ValueError):
                peak = None
            Path(peak_path).unlink(missing_ok=True)
            self._record(graph, step, ms, status, size, log, peak, killed())

        start = time.perf_counter()
        with open(log, "wb") as out:
            try:
                proc = subprocess.Popen([str(PYTHON), "-I", str(PEAK_RSS), peak_path, *cmd],
                                        stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
                                        start_new_session=True)
            except OSError as exc:
                out.write(f"{exc}\n".encode())
                record(None, "ERROR", None, log)
                return False
            try:
                proc.wait(timeout=timeout_s)
            except subprocess.TimeoutExpired:
                ms = (time.perf_counter() - start) * 1000
                try:
                    interrupted = stop_group(proc, STOP_GRACE_S)
                finally:
                    record(ms, "TIMEOUT", None, log)
                if interrupted:
                    raise KeyboardInterrupt
                return False
            except BaseException:
                try:
                    stop_group(proc, STOP_GRACE_S)
                finally:
                    record((time.perf_counter() - start) * 1000, "INTERRUPTED", None, log)
                raise
        ms = (time.perf_counter() - start) * 1000
        if proc.returncode != 0:
            record(ms, failure_status(proc.returncode, log.read_text(errors="replace"), killed()), None, log)
            return False
        record(ms, "ok", sum(_size(p) for p in outputs))
        return True

    def _timed(self, graph: str, step: str, action: Callable[[], object], outputs: list[Path]) -> bool:
        """Runs one step done in Python; records it."""
        start = time.perf_counter()
        try:
            action()
        except Exception:
            self._record(graph, step, (time.perf_counter() - start) * 1000, "ERROR", None)
            STATE.errlog.write(traceback.format_exc() + "\n")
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

    def _move_into_dbs(self, stage: Stage, graph: str) -> None:
        for path in stage.written(self.root, graph):
            if not path.exists():
                continue
            target = self.root.dbs / path.name
            if path.name == f"{graph}.sqlite":
                # also left in the data directory, where the exports made from it read it
                target.unlink(missing_ok=True)
                os.link(path, target)
            else:
                path.rename(target)

    def _delete(self, graph: str, step: str, suffixes: tuple[str, ...], extra: tuple[Path, ...] = ()) -> None:
        paths = export_paths(self.root, graph, suffixes) + list(extra)

        def remove_all() -> None:
            for path in paths:
                self.root.remove(path)

        self._timed(graph, step, remove_all, [])

    def _run_stages(self, graph: str, names: set[str]) -> None:
        """Runs, in STAGES order, those of the stages `names` not attempted yet on the graph."""
        for stage in STAGES:
            if stage.name not in names or stage.name in self.done or stage.name in self.failed:
                continue
            missing = [need for need in stage.needs if need not in self.done]
            if missing:
                self._record(graph, stage.name, None, "SKIPPED", None)
                self.failed[stage.name] = self.failed.get(missing[0], (missing[0], "ERROR"))
                continue
            ok = self._run_step(graph, stage.name, stage.command(graph), stage.written(self.root, graph),
                                self.full.export_timeout_s)
            if ok:
                main_output = stage.written(self.root, graph)[0]
                problem = None
                if not main_output.exists():
                    problem = f"it exited 0 without writing {main_output}"
                else:
                    try:
                        self._move_into_dbs(stage, graph)
                    except Exception as exc:
                        problem = f"moving its outputs into {self.root.dbs}: {type(exc).__name__}: {exc}"
                if problem is not None:
                    # the stage's row, recorded ok, becomes its failure
                    self.rows[-1].status, self.rows[-1].size = "ERROR", None
                    print(red(f"  ✗ {stage.name}: ERROR ({problem})"))
                    STATE.errlog.write(f"===== BUILD ERROR | {graph} | {stage.name} =====\n{problem}\n\n")
                    STATE.errlog.flush()
                    ok = False
            if not ok:
                self.failed[stage.name] = (stage.name, self.rows[-1].status)
                work_dirs = [p for s in stage.suffixes for p in self.root.dbs.glob(f".{graph}{s}.*")]
                for path in [*stage.locations(self.root, graph), *work_dirs]:
                    self.root.remove(path)
                continue
            self.done.add(stage.name)
            self.live.append(stage.name)
            for suffix in stage.unread:
                self._delete(graph, f"delete {suffix.strip('_.')}", (suffix,))
            if stage.listed is not None:
                append_database_line(STATE.env_log, graph, stage.listed, self.root.dbs / f"{graph}{stage.listed}")
            if stage.name == "duckdb" and not self.duckdb_settings_logged:
                append_section(STATE.env_log, "duckdb settings",
                               duckdb_settings_lines(self.root.dbs / f"{graph}.duckdb"))
                self.duckdb_settings_logged = True
            if stage.name == "duckpgq":
                append_section(STATE.env_log, "duckpgq settings",
                               duckpgq_settings_lines(self.root.dbs / f"{graph}.duckpgq"))

    def _needed(self, name: str, later: list[str]) -> bool:
        """Whether one of the engines `later` reads the stage `name`'s export, directly or through a stage still to make."""
        for engine in later:
            target = ENGINE_STAGE.get(engine)
            if target == name or (target is not None and target not in self.done and target not in self.failed
                                  and name in stage_closure(target)):
                return True
        return False

    def before_graph(self, dbname: str) -> bool:
        print(f"Preparing {dbname} ({'copied' if self.full.source == 'export' else 'built'}, "
              "then exported engine by engine)")
        self.done, self.failed, self.live = set(), {}, []
        if not self._get_graph(dbname):
            print(yellow(f"! {dbname} skipped: no vizitig graph (see errors.log)"))
            return False
        for key in [k for k in STATE.lost_exports if k[0] == dbname]:
            del STATE.lost_exports[key]
        self._run_stages(dbname, {"sqlite"})
        append_section(STATE.env_log, f"databases: {dbname}",
                       graph_database_lines(self.root.dbs, dbname, self.root.vizitig_dir))
        if "sqlite" in self.done:
            # only the sqlite export reads the vizitig graph; a build also leaves its k-mer index
            self._delete(dbname, "delete vizitig graph", (".db",), (self.root.vizitig_dir / "index" / dbname,))
        self._run_stages(dbname, {s.name for s in STAGES if s.engines is None})
        print()
        return True

    def before_engine(self, dbname: str, engine: str) -> None:
        target = ENGINE_STAGE.get(engine)
        if target is not None:
            self._run_stages(dbname, stage_closure(target))
            if target in self.failed:
                STATE.lost_exports[(dbname, engine)] = self.failed[target]
        self._run_step(dbname, "sync", ["sync"], [])

    def after_engine(self, dbname: str, engine: str, later: list[str]) -> None:
        for name in [n for n in self.live if not self._needed(n, later)]:
            self.live.remove(name)
            self._delete(dbname, f"delete {name}", STAGE_BY_NAME[name].suffixes)

    def after_graph(self, dbname: str) -> None:
        self._timed(dbname, "delete", self.root.empty, [])

    def write(self, run_dir: Path) -> None:
        with open(run_dir / "export.csv", "w", newline="") as f:
            writer = csv.writer(f, lineterminator="\n")
            writer.writerow(["database", "step", "time (in ms)", "status", "size (bytes)", "peak rss (MB)",
                             "oom kills"])
            for r in self.rows:
                writer.writerow([r.graph, r.step, "" if r.ms is None else f"{r.ms:.0f}", r.status,
                                 "" if r.size is None else r.size,
                                 "" if r.peak_rss is None else f"{r.peak_rss / 2**20:.0f}",
                                 "" if r.oom_kills is None else r.oom_kills])


def selected_stages(engines: list[str]) -> list[str]:
    """The export stages a run with `engines` goes through."""
    needed = set().union(*(stage_closure(ENGINE_STAGE[e]) for e in engines))
    return [s.name for s in STAGES if s.engines is None or s.name in needed]
