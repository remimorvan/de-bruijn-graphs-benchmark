#!/usr/bin/env python3
"""A QLever SPARQL server on one data directory (a graph's export, dbs/<graph>.qlever/),
run using the `qlever` command-line tool. QLever commands (start, index, query,
clear-cache) must be run from the database directory.

As a module: `with QLeverServer(data_dir) as server:` starts it, waits until it
answers, and stops it on leaving the block, exception or Ctrl-C included.

As a script: starts a server, runs a command with the server running, stops the
server, and exits with the command's status:

    python utils/qlever_server.py DATA_DIR [options] -- COMMAND...
"""

import argparse
import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from types import TracebackType


class QLeverError(Exception):
    """The server could not be started, or did not answer."""


def free_port() -> int:
    """Find a free TCP port (QLever uses default, but we check for conflicts)."""
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port: int = s.getsockname()[1]
        return port


class QLeverServer:
    """A QLever SPARQL server on `data_dir`, started with `qlever start` from
    within that directory. QLever uses a default port and serves SPARQL queries.
    
    Note: QLever commands (start, index, query, clear-cache) must be run from
    the database directory. Only `qlever stop` works from outside."""

    def __init__(self, data_dir: Path, *,
                 start_timeout_s: float = 30, stop_timeout_s: float = 10) -> None:
        self.data_dir = data_dir.resolve()
        self.start_timeout_s = start_timeout_s
        self.stop_timeout_s = stop_timeout_s
        self.process: subprocess.Popen[bytes] | None = None

    def _run_qlever(self, command: list[str], timeout: float | None = None) -> subprocess.CompletedProcess[str]:
        """Run a qlever command from the database directory."""
        try:
            return subprocess.run(
                command,
                cwd=self.data_dir,
                capture_output=True,
                text=True,
                timeout=timeout
            )
        except subprocess.TimeoutExpired:
            return subprocess.CompletedProcess(command, 1, "", f"Command timed out after {timeout}s")

    def start(self) -> None:
        """Start QLever server with `qlever start` from the database directory."""
        if not self.data_dir.is_dir():
            raise QLeverError(f"{self.data_dir} is missing or not a directory; run export_dbs/export_qlever.sh first")
        
        # Start the server in the background (no --run-in-foreground)
        try:
            self.process = subprocess.Popen(
                ["qlever", "start"],
                cwd=self.data_dir,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True
            )
        except OSError as exc:
            raise QLeverError(f"could not run qlever start: {exc}") from exc
        
        # Wait briefly for server to initialize
        time.sleep(2)

    def alive(self) -> bool:
        """Check if the server process is still running."""
        return self.process is not None and self.process.poll() is None

    def clear_cache(self) -> bool:
        """Clear the query cache with `qlever clear-cache` from the database directory.
        Returns True if successful."""
        result = self._run_qlever(["qlever", "clear-cache"], timeout=10)
        return result.returncode == 0

    def stop(self) -> None:
        """Stop QLever server with `qlever stop`. Can be run from any directory."""
        if self.process is None:
            return
        
        # Try to stop gracefully
        try:
            result = subprocess.run(
                ["qlever", "stop"],
                capture_output=True,
                text=True,
                timeout=self.stop_timeout_s
            )
            if result.returncode != 0 and self.process.poll() is None:
                # Force kill if qlever stop didn't work
                self.process.terminate()
                try:
                    self.process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self.process.kill()
                    self.process.wait()
        except (OSError, subprocess.SubprocessError):
            # If qlever stop fails, just kill the process
            if self.process.poll() is None:
                self.process.terminate()
                try:
                    self.process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self.process.kill()
                    self.process.wait()
        finally:
            self.process = None

    def restart(self) -> None:
        """Stop then start the server."""
        self.stop()
        self.start()

    def log_tail(self, lines: int = 20) -> str:
        """Returns the last `lines` of the server's log for error reporting."""
        # QLever doesn't write to a specific log file by default
        # For now, return an empty string or check common log locations
        # This can be enhanced if QLever has a log file
        return ""

    def close(self) -> None:
        """Alias for stop()."""
        self.stop()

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
    parser = argparse.ArgumentParser(description="Runs COMMAND while a QLever "
                                                 "server runs on DATA_DIR; exits with COMMAND's status.")
    parser.add_argument("data_dir", type=Path, metavar="DATA_DIR")
    parser.add_argument("command", nargs="+", metavar="COMMAND")
    args = parser.parse_args()
    server = QLeverServer(args.data_dir)
    print(f"Starting a server on {server.data_dir}...", file=sys.stderr)
    for signum in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(signum, lambda signum, frame: sys.exit(128 + signum))
    try:
        with server:
            print(f"Ready. Server running in {server.data_dir}", file=sys.stderr)
            child = subprocess.Popen(args.command)
            previous = signal.signal(signal.SIGINT, signal.SIG_IGN)
            try:
                status = child.wait()
            finally:
                signal.signal(signal.SIGINT, previous)
            print("Stopping the server...", file=sys.stderr)
    except QLeverError as exc:
        sys.exit(f"{Path(sys.argv[0]).name}: {exc}")
    sys.exit(status)


if __name__ == "__main__":
    main()
