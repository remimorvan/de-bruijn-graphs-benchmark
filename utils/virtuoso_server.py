#!/usr/bin/env python3
"""A Virtuoso server on one database directory (a graph's export,
dbs/<graph>.virtuoso/), run from tools/ (install/virtuoso.sh), with its
configuration, log and temporary database in a temporary work directory.

As a module: `with VirtuosoServer(data_dir, memory=...) as server:` starts it,
waits until it answers, and stops it on leaving the block, exception or
Ctrl-C included.

As a script, from the code worktree: starts a server, runs a command with
`{port}` replaced by the server's port, stops the server, and exits with the
command's status:

    venv/bin/python -m utils.virtuoso_server DATA_DIR [options] -- COMMAND...
"""

import argparse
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
from types import TracebackType

from utils.neo4j_server import free_port, processes
from utils.resource_cap import MemoryProbeError, available_memory_mb, usable_cpus

CODE = Path(__file__).resolve().parent.parent
TOOLS = CODE / "tools"
VIRTUOSO = TOOLS / "virtuoso"
VIRTUOSO_T = VIRTUOSO / "bin" / "virtuoso-t"
ISQL = VIRTUOSO / "bin" / "isql"
# the libncurses.so.5 install/virtuoso.sh adds for isql on Linux
NCURSES_LIB = VIRTUOSO / "lib-ncurses5"
# the account of a new database
USER, PASSWORD = "dba", "dba"
# isql prints only the rows, and its errors on stdout
ISQL_OPTIONS = ("BANNER=OFF", "VERBOSE=OFF", "PROMPT=OFF", "ECHO=OFF", "ERRORS=STDOUT")
# the server's errors, and isql's own (a query it cannot parse)
ISQL_ERROR = re.compile(r"^(\*\*\* Error|ERROR: )", re.M)
# shares of the available RAM; buffers by OpenLink's RDF tuning formula, (free memory * 0.66) / 8000
BUFFER_SHARE = 0.66
QUERY_MEMORY_SHARE = 0.16
TRANSITIVE_MEMORY_SHARE = 0.25
# buffers' share while export_virtuoso.py loads a graph
EXPORT_BUFFER_SHARE = 0.4


class VirtuosoError(Exception):
    """The server could not be started, or did not answer."""


@dataclass
class VirtuosoMemory:
    """A server's buffers, query memory, threads and transitive memory, and the available
    RAM they were sized for."""
    buffers: int
    dirty_buffers: int
    query_mem_mb: int
    threads: int
    transitive_mb: int
    available_mb: int | None = None


def memory_for(available_mb: int, buffer_share: float = BUFFER_SHARE) -> VirtuosoMemory:
    """The sizing for `available_mb` of RAM: buffers by the `buffer_share` formula, ¾ of them
    allowed dirty, QUERY_MEMORY_SHARE of it for query memory (at least the default 2 GB)
    and TRANSITIVE_MEMORY_SHARE for transitive memory (at least the default 1 GB)."""
    buffers = int(available_mb * 2**20 * buffer_share / 8000)
    return VirtuosoMemory(buffers, buffers * 3 // 4, max(2048, int(available_mb * QUERY_MEMORY_SHARE)),
                          usable_cpus(), max(1024, int(available_mb * TRANSITIVE_MEMORY_SHARE)), available_mb)


def isql_env() -> dict[str, str]:
    """isql's environment: on Linux, its libncurses.so.5 on LD_LIBRARY_PATH."""
    env = dict(os.environ)
    if NCURSES_LIB.is_dir():
        env["LD_LIBRARY_PATH"] = ":".join(p for p in (str(NCURSES_LIB), env.get("LD_LIBRARY_PATH")) if p)
    return env


def orphaned_servers() -> list[tuple[int, str]]:
    """The servers run from tools/ whose Python parent is gone, as (process
    group, work directory or "")."""
    table = processes()
    orphans = []
    for pid, (ppid, command) in table.items():
        if not command.startswith(str(TOOLS)) or "virtuoso-t" not in command:
            continue
        if "python" in table.get(ppid, (0, ""))[1]:
            continue
        ini = re.search(r"\+configfile (\S+)/virtuoso\.ini", command)
        orphans.append((pid, ini[1] if ini else ""))
    return orphans


class VirtuosoServer:
    """A server on the database in `data_dir` (created there if empty), which
    may read the files of `dirs_allowed`. There is no read-only mode."""

    def __init__(self, data_dir: Path, *, memory: VirtuosoMemory, dirs_allowed: tuple[Path, ...] = (),
                 checkpoint: bool = True, start_timeout_s: float = 600, stop_timeout_s: float = 120,
                 work_parent: Path | None = None) -> None:
        self.data_dir = data_dir.resolve()
        self.memory = memory
        self.dirs_allowed = dirs_allowed
        # whether the server checkpoints on startup; without, it writes nothing to an unchanged database
        self.checkpoint = checkpoint
        self.start_timeout_s = start_timeout_s
        self.stop_timeout_s = stop_timeout_s
        self.work_parent = work_parent
        self.work: Path | None = None
        self.process: subprocess.Popen[bytes] | None = None
        self.port = 0

    def settings(self, port: int) -> dict[str, dict[str, str]]:
        assert self.work is not None
        return {
            "Database": {
                "DatabaseFile": str(self.data_dir / "virtuoso.db"),
                "TransactionFile": str(self.data_dir / "virtuoso.trx"),
                "LockFile": str(self.data_dir / "virtuoso.lck"),
                "ErrorLogFile": str(self.work / "virtuoso.log"),
                "xa_persistent_file": str(self.work / "virtuoso.pxa"),
                "TempStorage": "TempDatabase",
            },
            "TempDatabase": {
                "DatabaseFile": str(self.work / "virtuoso-temp.db"),
                "TransactionFile": str(self.work / "virtuoso-temp.trx"),
            },
            "Parameters": {
                "ServerPort": f"127.0.0.1:{port}",
                "DisableUnixSocket": "1",
                "CheckpointInterval": "0",
                "CaseMode": "2",
                "NumberOfBuffers": str(self.memory.buffers),
                "MaxDirtyBuffers": str(self.memory.dirty_buffers),
                "MaxQueryMem": f"{self.memory.query_mem_mb}M",
                "ThreadsPerQuery": str(self.memory.threads),
                "DirsAllowed": ", ".join(str(d.resolve()) for d in self.dirs_allowed) or ".",
            },
        }

    def isql_cmd(self) -> list[str]:
        """The client's command line, the SQL to run on its stdin."""
        return [str(ISQL), f"127.0.0.1:{self.port}", USER, PASSWORD, *ISQL_OPTIONS]

    def start(self) -> None:
        """Starts the server and waits until it answers; raises VirtuosoError
        (with the end of its log) if it does not."""
        for path in (VIRTUOSO_T, ISQL):
            if not path.exists():
                raise VirtuosoError(f"{path} is missing; run install/virtuoso.sh")
        if not self.data_dir.is_dir():
            raise VirtuosoError(f"{self.data_dir} is missing; run export_dbs/export_virtuoso.py")
        port = free_port()
        if self.work is None:
            self.work = Path(tempfile.mkdtemp(prefix=f"virtuoso.{self.data_dir.stem}.", dir=self.work_parent))
        (self.work / "virtuoso.ini").write_text("".join(
            f"[{section}]\n" + "".join(f"{k} = {v}\n" for k, v in values.items()) + "\n"
            for section, values in self.settings(port).items()))
        try:
            with open(self.work / "console.log", "ab") as log:
                self.process = subprocess.Popen(
                    [str(VIRTUOSO_T), "+foreground", "+configfile", str(self.work / "virtuoso.ini"),
                     *([] if self.checkpoint else ["+no-checkpoint"])],
                    cwd=self.work, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                    start_new_session=True)
        except OSError as exc:
            raise VirtuosoError(f"could not run {VIRTUOSO_T}: {exc}") from exc
        self.port = port
        deadline = time.monotonic() + self.start_timeout_s
        while self.query("select 1;", timeout_s=10).returncode != 0:
            if not self.alive() or time.monotonic() > deadline:
                tail = self.log_tail()
                self.stop()
                raise VirtuosoError(f"the Virtuoso server on {self.data_dir} did not start:\n{tail}")
            time.sleep(0.5)
        self.set_transitive_memory(self.memory.transitive_mb << 20)

    def set_transitive_memory(self, limit: int) -> None:
        """Sets the server's transitive temp memory to `limit` bytes (no ini key sets it);
        stops the server and raises VirtuosoError if it does not read back."""
        done = self.query(f"select __dbf_set('tn_max_memory', {limit});")
        if done.returncode == 0:
            done = self.query("select sys_stat('tn_max_memory');")
        if done.returncode != 0 or done.stdout.strip() != str(limit):
            self.stop()
            raise VirtuosoError(f"could not set tn_max_memory to {limit} on the Virtuoso server on "
                                f"{self.data_dir}: {done.stdout.strip() or done.stderr.strip()}")

    def alive(self) -> bool:
        return self.process is not None and self.process.poll() is None

    def query(self, sql: str, timeout_s: float | None = 60) -> subprocess.CompletedProcess[str]:
        """Runs `sql` with isql, untimed; its returncode is 1 on an error isql reports."""
        try:
            done = subprocess.run(self.isql_cmd(), input=sql, capture_output=True, text=True,
                                  timeout=timeout_s, env=isql_env())
        except subprocess.TimeoutExpired:
            return subprocess.CompletedProcess([], 1, "", f"Error: no answer within {timeout_s} s")
        except OSError as exc:
            return subprocess.CompletedProcess([], 1, "", f"Error: could not run {ISQL}: {exc}")
        if ISQL_ERROR.search(done.stdout):
            done.returncode = done.returncode or 1
        return done

    def log_tail(self, lines: int = 20) -> str:
        log = self.work / "console.log" if self.work is not None else None
        if log is None or not log.exists():
            return ""
        return "\n".join(log.read_text(errors="replace").splitlines()[-lines:])

    def killed(self, wait_s: float = 0) -> bool:
        """Whether the running process ended, within `wait_s`, on SIGKILL (the OOM killer's)."""
        if self.process is None:
            return False
        try:
            self.process.wait(timeout=wait_s)
        except subprocess.TimeoutExpired:
            return False
        return self.process.returncode == -signal.SIGKILL

    def stop(self) -> None:
        """Stops the server, waiting for its clean shutdown up to
        `stop_timeout_s`, then kills it; keeps the work directory."""
        if self.process is None:
            return
        process, self.process = self.process, None
        try:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=self.stop_timeout_s)
                except subprocess.TimeoutExpired:
                    pass
        finally:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
            process.wait()

    def restart(self) -> None:
        self.stop()
        self.start()

    def close(self) -> None:
        """Stops the server and removes its work directory."""
        try:
            self.stop()
        finally:
            if self.work is not None:
                shutil.rmtree(self.work, ignore_errors=True)
                self.work = None

    def __enter__(self) -> "VirtuosoServer":
        try:
            self.start()
        except BaseException:
            self.close()
            raise
        return self

    def __exit__(self, kind: type[BaseException] | None, value: BaseException | None,
                 traceback: TracebackType | None) -> None:
        self.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Runs COMMAND, `{port}` replaced by the server's port, while a "
                                                 "Virtuoso server runs on DATA_DIR; exits with COMMAND's status.")
    parser.add_argument("data_dir", type=Path, metavar="DATA_DIR")
    parser.add_argument("--dirs-allowed", type=Path, nargs="*", default=[],
                        help="directories the server may read files from (ld_dir)")
    parser.add_argument("--work-parent", type=Path, help="where the work directory goes (default: the temp dir)")
    parser.add_argument("command", nargs="+", metavar="COMMAND")
    args = parser.parse_args()
    for signum in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(signum, lambda signum, frame: sys.exit(128 + signum))
    try:
        memory = memory_for(available_memory_mb())
        server = VirtuosoServer(args.data_dir, memory=memory, dirs_allowed=tuple(args.dirs_allowed),
                                work_parent=args.work_parent)
        print(f"Starting a server on {server.data_dir} ({memory.buffers} buffers)...", file=sys.stderr)
        with server:
            print(f"Ready: {TOOLS / 'bin' / 'isql-vt'} 127.0.0.1:{server.port} {USER} {PASSWORD}", file=sys.stderr)
            child = subprocess.Popen([part.replace("{port}", str(server.port)) for part in args.command],
                                     env=isql_env())
            # Ctrl-C belongs to the command
            previous = signal.signal(signal.SIGINT, signal.SIG_IGN)
            try:
                status = child.wait()
            finally:
                signal.signal(signal.SIGINT, previous)
            print("Stopping the server...", file=sys.stderr)
    except (VirtuosoError, MemoryProbeError) as exc:
        sys.exit(f"{Path(sys.argv[0]).name}: {exc}")
    sys.exit(status)


if __name__ == "__main__":
    main()
