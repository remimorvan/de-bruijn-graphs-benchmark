#!/usr/bin/env python3
"""A Neo4j server on one data directory (a graph's export, dbs/<graph>.neo4j/),
run from tools/ (install/neo4j.sh) with the GDS plugin (install/gds.sh), with
its configuration, logs and run files in a temporary work directory.

As a module: `with Neo4jServer(data_dir, memory=...) as server:` starts it, waits until it
answers, and stops it on leaving the block, exception or Ctrl-C included.

As a script: starts a server, runs a command with `{uri}` replaced by the
server's Bolt URI, stops the server, and exits with the command's status:

    tools/neo4j-venv/bin/python utils/neo4j_server.py DATA_DIR [options] -- COMMAND...
"""

import argparse
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from types import TracebackType

# so that the script, run by tools/neo4j-venv's Python, finds utils/
if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from utils.resource_cap import MemoryProbeError, available_memory_mb, oom_kills

CODE = Path(__file__).resolve().parent.parent
TOOLS = CODE / "tools"
NEO4J = TOOLS / "neo4j" / "bin" / "neo4j"
NEO4J_ADMIN = TOOLS / "neo4j" / "bin" / "neo4j-admin"
JAVA_HOME = TOOLS / "java"
GDS = TOOLS / "gds"
CLIENT_PYTHON = TOOLS / "neo4j-venv" / "bin" / "python"
CLIENT = CODE / "utils" / "neo4j_query.py"

# user transactions, as opposed to the SHOW TRANSACTIONS listing them
USER_TRANSACTIONS = ("SHOW TRANSACTIONS YIELD transactionId AS id, currentQuery "
                     "WHERE NOT currentQuery STARTS WITH 'SHOW TRANSACTIONS'")
# drops every GDS projection, and with them the virtual nodes the queries add to theirs
GDS_DROP_ALL = ("CALL gds.graph.list() YIELD graphName "
                "CALL gds.graph.drop(graphName, false) YIELD graphName AS dropped RETURN count(dropped)")


class Neo4jError(Exception):
    """The server could not be started, or did not answer."""


def size_mb(size: str) -> int:
    """`size` in Neo4j's notation (`31g`, `28200m`, `512k`, bytes) in MB."""
    match = re.fullmatch(r"(\d+)([kmg]?)", size.strip().lower())
    if match is None:
        raise ValueError(f"not a memory size: {size!r}")
    return int(match[1]) * {"": 1, "k": 1 << 10, "m": 1 << 20, "g": 1 << 30}[match[2]] // (1 << 20)


GDS_QUERY_SUFFIX = "_gds"
GDS_HEAP_MAX_MB = 31 << 10
GDS_HEAP_SHARE = 0.9
GDS_TRANSACTION_SHARE = 0.9


def is_gds_query(queryname: str) -> bool:
    """Whether the Neo4j query `queryname` (a file name without its suffixes) runs on GDS."""
    return queryname.endswith(GDS_QUERY_SUFFIX)


@dataclass
class Neo4jMemory:
    """A server's heap and page cache, the available RAM they were sized for, and the
    memory all its transactions may use (`dbms.memory.transaction.total.max`; None: Neo4j's
    default, 70% of the heap)."""
    heap: str
    pagecache: str
    available_mb: int | None = None
    transaction_max: str | None = None


def gds_memory(memory: Neo4jMemory) -> Neo4jMemory:
    """`memory`'s total split for a GDS query: a heap of min(31g, 90%) of it, the rest as page
    cache, and 90% of the heap for its transactions."""
    total_mb = size_mb(memory.heap) + size_mb(memory.pagecache)
    heap_mb = min(GDS_HEAP_MAX_MB, int(total_mb * GDS_HEAP_SHARE))
    return Neo4jMemory(f"{heap_mb}m", f"{total_mb - heap_mb}m", memory.available_mb,
                       f"{int(heap_mb * GDS_TRANSACTION_SHARE)}m")


def memory_recommendation(available_mb: int) -> Neo4jMemory:
    """Neo4j's recommended heap and page cache for `available_mb` of RAM
    (`neo4j-admin server memory-recommendation`)."""
    try:
        out = subprocess.run([str(NEO4J_ADMIN), "server", "memory-recommendation", f"--memory={available_mb}m"],
                             capture_output=True, text=True, timeout=120,
                             env={**os.environ, "JAVA_HOME": str(JAVA_HOME)})
    except (OSError, subprocess.SubprocessError) as exc:
        raise Neo4jError(f"could not run {NEO4J_ADMIN} (install/neo4j.sh?): {exc}") from exc
    found = dict(re.findall(r"^server\.memory\.(heap\.max_size|pagecache\.size)=(\S+)$", out.stdout, re.M))
    if out.returncode != 0 or len(found) != 2:
        raise Neo4jError(f"no memory recommendation from {NEO4J_ADMIN}:\n{(out.stdout + out.stderr).strip()}")
    return Neo4jMemory(found["heap.max_size"], found["pagecache.size"], available_mb)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port: int = s.getsockname()[1]
        return port


def port_in_use(port: int) -> bool:
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) == 0


def processes() -> dict[int, tuple[int, str]]:
    """The running processes, as pid -> (parent's pid, command line); empty if `ps` fails."""
    try:
        listing = subprocess.run(["ps", "-Ao", "pid=,ppid=,command="], capture_output=True, text=True,
                                 timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return {}
    table = {}
    for line in listing.splitlines():
        fields = line.split(None, 2)
        if len(fields) == 3 and fields[0].isdigit() and fields[1].isdigit():
            table[int(fields[0])] = (int(fields[1]), fields[2])
    return table


def orphaned_servers() -> list[tuple[int, str]]:
    """The servers run from tools/ whose launcher outlived the Python process
    that started it, as (launcher's process group, work directory or "")."""
    table = processes()
    orphans = []
    for pid, (ppid, command) in table.items():
        if not re.search(r"-Dapp\.name=neo4j(\s|$)", command) or str(TOOLS / "neo4j") not in command:
            continue
        if "python" in table.get(ppid, (0, ""))[1]:
            continue
        server = next((c for p, c in table.values() if p == pid), "")
        work = re.search(r"([^:\s]+)/conf/\*", server)
        orphans.append((pid, work[1] if work else ""))
    return orphans


class Neo4jServer:
    """A server on `data_dir`, read-only unless `writable`, on `bolt_port`
    (a free one if None), with Neo4j Browser on `http_port` (none if None)."""

    def __init__(self, data_dir: Path, *, memory: Neo4jMemory, writable: bool = False,
                 bolt_port: int | None = None, http_port: int | None = None,
                 transaction_timeout_s: float | None = None,
                 start_timeout_s: float = 300, stop_timeout_s: float = 120,
                 work_parent: Path | None = None) -> None:
        self.data_dir = data_dir.resolve()
        self.memory = memory
        self.writable = writable
        self.bolt_port = bolt_port
        self.http_port = http_port
        self.transaction_timeout_s = transaction_timeout_s
        self.start_timeout_s = start_timeout_s
        self.stop_timeout_s = stop_timeout_s
        self.work_parent = work_parent
        self.work: Path | None = None
        self.process: subprocess.Popen[bytes] | None = None
        # console.log's size when the running process started
        self.log_start = 0
        # our memory cgroup's OOM kills when the running process started
        self.oom_kills_start: int | None = None
        self.uri = ""

    def settings(self, bolt_port: int) -> dict[str, str]:
        assert self.work is not None
        settings = {
            "server.directories.data": str(self.data_dir),
            "server.directories.logs": str(self.work / "logs"),
            "server.directories.run": str(self.work / "run"),
            "server.default_listen_address": "127.0.0.1",
            "server.bolt.listen_address": f":{bolt_port}",
            "server.http.enabled": "false" if self.http_port is None else "true",
            "server.https.enabled": "false",
            "server.databases.default_to_read_only": "false" if self.writable else "true",
            "dbms.security.auth_enabled": "false",
            "server.memory.heap.initial_size": self.memory.heap,
            "server.memory.heap.max_size": self.memory.heap,
            "server.memory.pagecache.size": self.memory.pagecache,
            "server.jvm.additional": "-XX:+ExitOnOutOfMemoryError",
            "server.directories.plugins": str(GDS),
            "dbms.security.procedures.unrestricted": "gds.*",
        }
        if self.http_port is not None:
            settings["server.http.listen_address"] = f":{self.http_port}"
        if self.memory.transaction_max is not None:
            settings["dbms.memory.transaction.total.max"] = self.memory.transaction_max
        if self.transaction_timeout_s is not None:
            settings["db.transaction.timeout"] = f"{max(1, round(self.transaction_timeout_s * 1000))}ms"
        return settings

    def start(self) -> None:
        """Starts the server and waits until it answers; raises Neo4jError
        (with the end of its log) if it does not."""
        for path in (NEO4J, JAVA_HOME / "bin" / "java", CLIENT_PYTHON):
            if not path.exists():
                raise Neo4jError(f"{path} is missing; run install/neo4j.sh")
        if not self.data_dir.is_dir():
            raise Neo4jError(f"{self.data_dir} is missing; run export_dbs/export_neo4j.sh")
        for port in (self.bolt_port, self.http_port):
            if port is not None and port_in_use(port):
                raise Neo4jError(f"port {port} is in use, maybe by another Neo4j server")
        bolt_port = self.bolt_port if self.bolt_port is not None else free_port()
        if self.work is None:
            self.work = Path(tempfile.mkdtemp(prefix=f"neo4j.{self.data_dir.stem}.", dir=self.work_parent))
        (self.work / "conf").mkdir(exist_ok=True)
        (self.work / "conf" / "neo4j.conf").write_text(
            "".join(f"{k}={v}\n" for k, v in self.settings(bolt_port).items()))
        env = {**os.environ, "JAVA_HOME": str(JAVA_HOME), "NEO4J_CONF": str(self.work / "conf")}
        try:
            with open(self.work / "console.log", "ab") as log:
                self.log_start = log.tell()
                self.oom_kills_start = oom_kills()
                self.process = subprocess.Popen([str(NEO4J), "console"], stdin=subprocess.DEVNULL, stdout=log,
                                                stderr=subprocess.STDOUT, env=env, start_new_session=True)
        except OSError as exc:
            raise Neo4jError(f"could not run {NEO4J}: {exc}") from exc
        self.uri = f"bolt://127.0.0.1:{bolt_port}"
        deadline = time.monotonic() + self.start_timeout_s
        while self.query("RETURN 1").returncode != 0:
            if not self.alive() or time.monotonic() > deadline:
                tail = self.log_tail()
                self.stop()
                raise Neo4jError(f"the Neo4j server on {self.data_dir} did not start:\n{tail}")
            time.sleep(0.5)

    def alive(self) -> bool:
        return self.process is not None and self.process.poll() is None

    def query(self, cypher: str, timeout_s: float = 60) -> subprocess.CompletedProcess[str]:
        """Runs `cypher` with the benchmark's client, untimed."""
        try:
            return subprocess.run([str(CLIENT_PYTHON), str(CLIENT), self.uri], input=cypher,
                                  capture_output=True, text=True, timeout=timeout_s)
        except subprocess.TimeoutExpired:
            return subprocess.CompletedProcess([], 1, "", f"Error: no answer within {timeout_s} s")
        except OSError as exc:
            return subprocess.CompletedProcess([], 1, "", f"Error: could not run {CLIENT_PYTHON}: {exc}")

    def end_transactions(self, timeout_s: float = 60) -> bool:
        """Terminates the user transactions still running, and waits until
        none is left; False if some remain after `timeout_s`."""
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            listed = self.query(USER_TRANSACTIONS + " RETURN id")
            if listed.returncode == 0 and len(listed.stdout.splitlines()) <= 1:
                return True
            self.query(USER_TRANSACTIONS + " TERMINATE TRANSACTIONS id YIELD message RETURN message")
            time.sleep(0.5)
        return False

    def log_tail(self, lines: int = 20) -> str:
        log = self.work / "console.log" if self.work is not None else None
        if log is None or not log.exists():
            return ""
        return "\n".join(log.read_text(errors="replace").splitlines()[-lines:])

    def died_of_oom(self, wait_s: float = 0) -> str | None:
        """Why the running process stopped within `wait_s`, if for lack of memory: "oom" after the
        kernel's OOM killer killed one of our cgroup's processes, "memlimit" on a Java
        OutOfMemoryError; None otherwise."""
        if self.process is None or self.work is None:
            return None
        try:
            self.process.wait(timeout=wait_s)
        except subprocess.TimeoutExpired:
            return None
        kills = oom_kills()
        if kills is not None and self.oom_kills_start is not None and kills > self.oom_kills_start:
            return "oom"
        with open(self.work / "console.log", "rb") as log:
            log.seek(self.log_start)
            return "memlimit" if b"OutOfMemoryError" in log.read() else None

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

    def __enter__(self) -> "Neo4jServer":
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
    parser = argparse.ArgumentParser(description="Runs COMMAND, `{uri}` replaced by the Bolt URI, while a Neo4j "
                                                 "server runs on DATA_DIR; exits with COMMAND's status.")
    parser.add_argument("data_dir", type=Path, metavar="DATA_DIR")
    parser.add_argument("--writable", action="store_true", help="open the databases for writing")
    parser.add_argument("--bolt-port", type=int, help="default: a free port")
    parser.add_argument("--http-port", type=int, help="serve Neo4j Browser on this port (default: no Browser)")
    parser.add_argument("--heap", help="with --pagecache (default: both from neo4j-admin's recommendation "
                                       "for the available RAM)")
    parser.add_argument("--pagecache")
    parser.add_argument("--work-parent", type=Path, help="where the work directory goes (default: the temp dir)")
    parser.add_argument("command", nargs="+", metavar="COMMAND")
    args = parser.parse_args()
    if (args.heap is None) != (args.pagecache is None):
        parser.error("--heap and --pagecache go together")
    try:
        for size in (args.heap, args.pagecache):
            if size is not None:
                size_mb(size)
    except ValueError as exc:
        parser.error(str(exc))
    for signum in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(signum, lambda signum, frame: sys.exit(128 + signum))
    try:
        if args.heap is not None:
            memory = Neo4jMemory(args.heap, args.pagecache)
        else:
            memory = memory_recommendation(available_memory_mb())
        server = Neo4jServer(args.data_dir, memory=memory, writable=args.writable, bolt_port=args.bolt_port,
                             http_port=args.http_port, work_parent=args.work_parent)
        print(f"Starting a server on {server.data_dir} (heap {memory.heap}, page cache {memory.pagecache})...",
              file=sys.stderr)
        with server:
            browser = (f" Neo4j Browser: http://localhost:{args.http_port} (no authentication)"
                       if args.http_port else "")
            print(f"Ready.{browser}", file=sys.stderr)
            child = subprocess.Popen([part.replace("{uri}", server.uri) for part in args.command])
            # Ctrl-C belongs to the command (cypher-shell cancels the query on it)
            previous = signal.signal(signal.SIGINT, signal.SIG_IGN)
            try:
                status = child.wait()
            finally:
                signal.signal(signal.SIGINT, previous)
            print("Stopping the server...", file=sys.stderr)
    except (Neo4jError, MemoryProbeError) as exc:
        sys.exit(f"{Path(sys.argv[0]).name}: {exc}")
    sys.exit(status)


if __name__ == "__main__":
    main()
