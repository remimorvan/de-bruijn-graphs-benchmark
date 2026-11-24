#!/usr/bin/env python3
"""A QLever server on one index (a graph's export, dbs/<graph>.qlever/), run
from tools/ (install/qlever.sh), with its log in a temporary work directory;
it writes nothing into the export.

As a module: `with QLeverServer(data_dir, memory=memory_for(available_mb)) as server:`
starts it, waits until it answers, and stops it on leaving the block, exception or
Ctrl-C included.

As a script, from the code worktree: starts a server, runs a command with
`{port}` and `{token}` replaced by the server's port and access token, stops
the server, and exits with the command's status:

    venv/bin/python -m utils.qlever_server DATA_DIR [options] -- COMMAND...
"""

import argparse
import os
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from types import TracebackType

from utils.neo4j_server import free_port, processes
from utils.resource_cap import MemoryProbeError, available_memory_mb

CODE = Path(__file__).resolve().parent.parent
QLEVER_SERVER = CODE / "tools" / "bin" / "qlever-server"
# qlever-control's defaults, as `qlever start` passed them, but -m (QLeverMemory)
SERVER_OPTIONS = ("-j", "8", "-c", "2G", "-e", "1G", "-k", "200", "-s", "3600s")


@dataclass
class QLeverMemory:
    """A server's memory limit (query processing and cache), and the available RAM it was sized for."""
    memory_mb: int
    available_mb: int | None = None

    def options(self) -> tuple[str, ...]:
        return ("-m", f"{self.memory_mb}MB", *SERVER_OPTIONS)


def memory_for(available_mb: int) -> QLeverMemory:
    """The sizing for `available_mb` of RAM: ⅔ of it (at least 2 GB), the rest left to the
    index's pages and the other processes."""
    return QLeverMemory(max(2048, available_mb * 2 // 3), available_mb)


class QLeverError(Exception):
    """The server could not be started, or did not answer."""


def orphaned_servers() -> list[tuple[int, str]]:
    """The servers a QLeverServer started whose Python parent is gone, as (process group, index)."""
    table = processes()
    orphans = []
    for pid, (ppid, command) in table.items():
        args = command.split()
        # on Linux, install/qlever.sh's wrapper keeps argv[0] as `qlever-server`
        if not args or Path(args[0]).name != "qlever-server" or "--no-resource-usage-log" not in args:
            continue
        if "python" in table.get(ppid, (0, ""))[1]:
            continue
        index = args[args.index("-i") + 1] if "-i" in args[:-1] else ""
        orphans.append((pid, index))
    return orphans


class QLeverServer:
    """A server on the index in `data_dir`, answering on a free port, its
    restricted commands behind a fresh access token."""

    def __init__(self, data_dir: Path, *, memory: QLeverMemory, start_timeout_s: float = 600,
                 stop_timeout_s: float = 120, work_parent: Path | None = None) -> None:
        self.data_dir = data_dir.resolve()
        self.memory = memory
        self.index = self.data_dir / data_dir.name.removesuffix(".qlever")
        self.start_timeout_s = start_timeout_s
        self.stop_timeout_s = stop_timeout_s
        self.work_parent = work_parent
        self.work: Path | None = None
        self.process: subprocess.Popen[bytes] | None = None
        self.port = 0
        self.token = ""

    def url(self, query: str = "") -> str:
        return f"http://127.0.0.1:{self.port}/" + (f"?{query}" if query else "")

    def curl_cmd(self, timeout_s: float) -> list[str]:
        """The client's command line, the query on its stdin, its CSV result on
        stdout; QLever stops the query after `timeout_s`."""
        return ["curl", "-sS", "--fail-with-body", "-H", "Accept: text/csv",
                "-H", f"Authorization: Bearer {self.token}",
                "--data-urlencode", "query@-", "--data-urlencode", f"timeout={timeout_s:.0f}s", self.url()]

    def view_write_cmd(self, view_name: str, timeout_s: float) -> list[str]:
        """The client's command line writing the materialized view `view_name`,
        its defining SELECT on stdin; QLever stops it after `timeout_s`."""
        return ["curl", "-sS", "--fail-with-body", "-H", "Accept: application/json",
                "-H", f"Authorization: Bearer {self.token}",
                "-H", "Content-type: application/sparql-query",
                "--data-binary", "@-",
                self.url(f"cmd=write-materialized-view&view-name={view_name}&timeout={timeout_s:.0f}s")]

    def view_delete_cmd(self, view_name: str) -> list[str]:
        """The client's command line deleting the materialized view `view_name`."""
        return ["curl", "-sS", "--fail-with-body", "-H", "Accept: application/json",
                "-H", f"Authorization: Bearer {self.token}",
                self.url(f"cmd=delete-materialized-view&view-name={view_name}")]

    def answers(self) -> bool:
        try:
            with urllib.request.urlopen(self.url("cmd=stats"), timeout=10) as response:
                return bool(response.status == 200)
        except (OSError, urllib.error.URLError):
            return False

    def start(self) -> None:
        """Starts the server and waits until it answers; raises QLeverError
        (with the end of its log) if it does not."""
        if not QLEVER_SERVER.exists():
            raise QLeverError(f"{QLEVER_SERVER} is missing; run install/qlever.sh")
        if not self.data_dir.is_dir():
            raise QLeverError(f"{self.data_dir} is missing; run export_dbs/export_qlever.sh")
        port, self.token = free_port(), secrets.token_hex(16)
        if self.work is None:
            self.work = Path(tempfile.mkdtemp(prefix=f"qlever.{self.data_dir.stem}.", dir=self.work_parent))
        try:
            with open(self.work / "server.log", "ab") as log:
                self.process = subprocess.Popen(
                    [str(QLEVER_SERVER), "-i", str(self.index), "-p", str(port), "-a", self.token,
                     *self.memory.options(), "--no-metrics-log", "--no-resource-usage-log"],
                    cwd=self.work, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                    start_new_session=True)
        except OSError as exc:
            raise QLeverError(f"could not run {QLEVER_SERVER}: {exc}") from exc
        self.port = port
        deadline = time.monotonic() + self.start_timeout_s
        # alive too: another process may have taken the port
        while not (self.answers() and self.alive()):
            if not self.alive() or time.monotonic() > deadline:
                tail = self.log_tail()
                self.stop()
                raise QLeverError(f"the QLever server on {self.data_dir} did not start:\n{tail}")
            time.sleep(0.5)

    def alive(self) -> bool:
        return self.process is not None and self.process.poll() is None

    def clear_cache(self) -> bool:
        """Empties the query cache, pinned results included; whether it did."""
        try:
            with urllib.request.urlopen(self.url(f"cmd=clear-cache-complete&access-token={self.token}"),
                                        timeout=60) as response:
                return bool(response.status == 200)
        except (OSError, urllib.error.URLError):
            return False

    def log_tail(self, lines: int = 20) -> str:
        log = self.work / "server.log" if self.work is not None else None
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
        """Stops the server, waiting for it up to `stop_timeout_s`, then kills
        it; keeps the work directory."""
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

    def __enter__(self) -> "QLeverServer":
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
    parser = argparse.ArgumentParser(description="Runs COMMAND, `{port}` and `{token}` replaced by the server's "
                                                 "port and access token, while a QLever server runs on DATA_DIR; "
                                                 "exits with COMMAND's status.")
    parser.add_argument("data_dir", type=Path, metavar="DATA_DIR")
    parser.add_argument("--work-parent", type=Path, help="where the work directory goes (default: the temp dir)")
    parser.add_argument("command", nargs="+", metavar="COMMAND")
    args = parser.parse_args()
    for signum in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(signum, lambda signum, frame: sys.exit(128 + signum))
    try:
        server = QLeverServer(args.data_dir, memory=memory_for(available_memory_mb()), work_parent=args.work_parent)
        print(f"Starting a server on {server.data_dir} (-m {server.memory.memory_mb} MB)...", file=sys.stderr)
        with server:
            print(f"Ready: {server.url()} (access token {server.token})", file=sys.stderr)
            child = subprocess.Popen([part.replace("{port}", str(server.port)).replace("{token}", server.token)
                                      for part in args.command])
            # Ctrl-C belongs to the command
            previous = signal.signal(signal.SIGINT, signal.SIG_IGN)
            try:
                status = child.wait()
            finally:
                signal.signal(signal.SIGINT, previous)
            print("Stopping the server...", file=sys.stderr)
    except (QLeverError, MemoryProbeError) as exc:
        sys.exit(f"{Path(sys.argv[0]).name}: {exc}")
    sys.exit(status)


if __name__ == "__main__":
    main()
