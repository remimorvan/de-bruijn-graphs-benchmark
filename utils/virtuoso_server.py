#!/usr/bin/env python3
"""A Virtuoso server running in a Docker container for one dataset (graph),
with its database directory, configuration, and logs managed externally.

As a module: `with VirtuosoContainer(data_dir) as container:` starts it,
waits until it answers, and stops it on leaving the block, exception or
Ctrl-C included.

As a script: starts a container, runs a command with the container name
replaced by the actual container, stops the container, and exits with
the command's status:

    python utils/virtuoso_server.py DATA_DIR [options] -- COMMAND...
"""

import argparse
import signal
import subprocess
import sys
import time
import uuid
from pathlib import Path
from types import TracebackType

from utils.run_state import CODE_DIR

# Default password for Virtuoso containers (matches create_virtuoso_containers.sh)
DBA_PASSWORD = "passwd"
# Default wait time for Virtuoso to initialize (seconds)
START_WAIT_TIME = 7
# Default wait time for container stop (seconds)
STOP_WAIT_TIME = 10
# Docker image to use
DOCKER_IMAGE = "openlink/virtuoso-opensource-7:latest"

# Paths relative to the code directory
VIRTUOSO_DATABASES_DIR = CODE_DIR / "dbs" / "virtuoso_dbs"
VIRTUOSO_RESULTS_DIR = CODE_DIR / "virtuoso_results"
VIRTUOSO_QUERIES_DIR = CODE_DIR / "virtuoso_queries"

# Base URI for RDF graphs
BASE_URI = "http://bioseqdbbench/"


class VirtuosoError(Exception):
    """The container could not be started, or did not answer."""


# Note: Container creation is handled by create_virtuoso_containers.py
# Import it with: from create_virtuoso_containers import create_and_load_container


class VirtuosoContainer:
    """A Virtuoso Docker container on `data_dir`, serving SPARQL queries.
    
    The container is expected to be pre-created with the data loaded.
    This class manages its lifecycle during benchmark execution.
    """

    def __init__(self, data_dir: Path, *, container_name: str | None = None,
                 start_timeout_s: float = 30, stop_timeout_s: float = 30,
                 docker_wait_time: int = START_WAIT_TIME,
                 docker_image: str = DOCKER_IMAGE) -> None:
        self.data_dir = data_dir.resolve()
        self.container_name = container_name or self._default_container_name()
        self.start_timeout_s = start_timeout_s
        self.stop_timeout_s = stop_timeout_s
        self.docker_wait_time = docker_wait_time
        self.docker_image = docker_image
        self.process: subprocess.Popen[bytes] | None = None
        self.isql_path = "isql"

    def _default_container_name(self) -> str:
        """Generate container name from data directory."""
        return f"virtuoso_{self.data_dir.name}"

    def _container_exists(self) -> bool:
        """Check if the Docker container exists."""
        try:
            result = subprocess.run(
                ["docker", "inspect", self.container_name],
                capture_output=True,
                timeout=5
            )
            return result.returncode == 0
        except (subprocess.SubprocessError, OSError):
            return False

    def _container_running(self) -> bool:
        """Check if the Docker container is running."""
        try:
            result = subprocess.run(
                ["docker", "inspect", "--format", "{{.State.Running}}", self.container_name],
                capture_output=True,
                text=True,
                timeout=5
            )
            return result.returncode == 0 and result.stdout.strip() == "true"
        except (subprocess.SubprocessError, OSError):
            return False

    def _ensure_container_created(self) -> None:
        """Ensure the Docker container exists and has the data loaded.
        
        This is a pre-requisite. The container should be created using
        create_virtuoso_containers.sh before running benchmarks.
        """
        if not self._container_exists():
            raise VirtuosoError(
                f"Container {self.container_name} does not exist. "
                f"Please create it first using create_virtuoso_containers.sh"
            )

    def start(self) -> None:
        """Starts the container and waits until Virtuoso is ready; raises
        VirtuosoError if it does not start or answer."""
        self._ensure_container_created()

        # TODO this should not happen, see in which situation it happens
        # Check if already running - docker start fails if already up
        if self._container_running():
            return


            # Start the container
        try:
            subprocess.run(
                ["docker", "start", self.container_name],
                capture_output=True,
                timeout=10,
                check=True
            )
        except subprocess.SubprocessError as exc:
            raise VirtuosoError(f"Could not start container {self.container_name}: {exc}")
        
        # Wait for Virtuoso to initialize
        deadline = time.monotonic() + self.start_timeout_s
        while time.monotonic() < deadline:
            if self._container_running():
                # Test with a simple query
                test_result = self.query("SELECT 1;", timeout_s=5)
                if test_result.returncode == 0:
                    return  # Ready
            time.sleep(1)
        
        # If we get here, startup failed
        logs = self._get_container_logs()
        self.stop()
        raise VirtuosoError(
            f"Virtuoso in container {self.container_name} did not start within "
            f"{self.start_timeout_s}s.\nLogs:\n{logs}"
        )

    def alive(self) -> bool:
        """Whether the container is currently running."""
        return self._container_running()

    def _get_container_logs(self, tail_lines: int = 50) -> str:
        """Get the last lines of the container's logs."""
        try:
            result = subprocess.run(
                ["docker", "logs", "--tail", str(tail_lines), self.container_name],
                capture_output=True,
                text=True,
                timeout=5
            )
            return result.stdout + result.stderr
        except (subprocess.SubprocessError, OSError):
            return "(could not retrieve logs)"

    def query(self, sparql: str,  query_name : str = "", timeout_s: float = 60) -> subprocess.CompletedProcess[str]:
        """Runs `sparql` by writing it to a temp file in the virtuoso_queries directory,
        then executing isql in the container reading from that file.
        
        This avoids shell escaping issues with complex SPARQL queries.
        Returns a CompletedProcess with returncode, stdout, stderr.
        """
        # Ensure virtuoso_queries directory exists and is mounted in container
        queries_dir = VIRTUOSO_QUERIES_DIR
        queries_dir.mkdir(parents=True, exist_ok=True)
        
        # Write query to a unique temp file in the virtuoso_queries directory
        # The container has /queries mounted from the host, so this file
        # will be available inside the container at /queries/<filename>
        query_filename = queries_dir / f"temp_{uuid.uuid4().hex}.sparql"

        if query_name:
            timestamp = time.strftime("%Y-%m-%d-%H-%M-%S-UTC", time.gmtime())
            result_filename = f"/results/{timestamp}-{self.container_name}-{query_name}"
        else:
            result_filename = "/dev/null"

        try:
            query_filename.write_text(sparql)

            # Build docker exec command: isql reads query from the file via stdin redirect
            # Inside container: /queries maps to host's VIRTUOSO_QUERIES_DIR
            container_query_path = f"/queries/{query_filename.name}"

            # isql_cmd = (f"docker exec {self.container_name} sh -c "
            #            f"\"isql -U dba -P {DBA_PASSWORD} < {container_query_path} > {result_filename}\"")

            isql_cmd = (f'docker exec {self.container_name} '
                        f'isql -U dba -P {DBA_PASSWORD} '
                        f'exec="{sparql}"')

            # TODO debug
            # print("QUERY\n", isql_cmd)
            try:
                return subprocess.run(
                    isql_cmd,
                    shell=True,
                    capture_output=True,
                    text=True,
                    timeout=timeout_s
                )
            except subprocess.TimeoutExpired:
                return subprocess.CompletedProcess(
                    isql_cmd, 1, "",
                    f"Error: no answer within {timeout_s} s"
                )
            except OSError as exc:
                return subprocess.CompletedProcess(
                    isql_cmd, 1, "",
                    f"Error: could not run docker exec: {exc}"
                )
        finally:
            # Clean up temp file from host filesystem
            query_filename.unlink(missing_ok=True)

    def log_tail(self, lines: int = 20) -> str:
        """Returns the last `lines` of the container's logs."""
        return self._get_container_logs(tail_lines=lines)

    def stop(self) -> None:
        """Stops the container, waiting for its clean shutdown up to
        `stop_timeout_s`, then kills it."""
        if not self.alive():
            return
        
        try:
            # Stop with timeout
            subprocess.run(
                ["docker", "stop", "-t", str(int(self.stop_timeout_s)), self.container_name],
                capture_output=True,
                timeout=self.stop_timeout_s + 5
            )
        except (subprocess.SubprocessError, OSError):
            # Force stop if graceful stop failed
            try:
                subprocess.run(
                    ["docker", "kill", self.container_name],
                    capture_output=True,
                    timeout=5
                )
            except (subprocess.SubprocessError, OSError):
                pass

    def restart(self) -> None:
        """Restarts the container (stop then start)."""
        self.stop()
        self.start()

    def close(self) -> None:
        """Stops the container. Alias for stop()."""
        self.stop()

    def __enter__(self) -> "VirtuosoContainer":
        try:
            self.start()
        except BaseException:
            self.close()
            raise
        return self

    def __exit__(self, kind: type[BaseException] | None, value: BaseException | None,
                 traceback: TracebackType | None) -> None:
        self.close()


def discover_containers() -> list[str]:
    """Returns list of existing Virtuoso container names."""
    try:
        result = subprocess.run(
            ["docker", "ps", "-a", "--format", "{{.Names}}", "--filter", "ancestor=" + DOCKER_IMAGE],
            capture_output=True,
            text=True,
            timeout=10
        )
        if result.returncode == 0:
            return [name for name in result.stdout.strip().split('\n') if name]
    except (subprocess.SubprocessError, OSError):
        pass
    return []


def orphaned_containers() -> list[tuple[str, str]]:
    """Returns containers that appear to be running but not managed by a benchmark.
    
    Returns list of (container_name, data_dir) tuples.
    """
    orphaned = []
    try:
        result = subprocess.run(
            ["docker", "ps", "--format", "{{.Names}}", "--filter", "ancestor=" + DOCKER_IMAGE],
            capture_output=True,
            text=True,
            timeout=10
        )
        if result.returncode == 0:
            running_containers = result.stdout.strip().split('\n')
            for container in running_containers:
                if not container:
                    continue
                # Try to determine if it's managed by checking if parent process exists
                try:
                    inspect_result = subprocess.run(
                        ["docker", "inspect", "--format", "{{.Config.Labels}}", container],
                        capture_output=True,
                        text=True,
                        timeout=5
                    )
                    # If it doesn't have our benchmark label, it's orphaned
                    # For now, we'll just report all running Virtuoso containers
                    # as potentially orphaned
                    orphaned.append((container, ""))
                except (subprocess.SubprocessError, OSError):
                    orphaned.append((container, ""))
    except (subprocess.SubprocessError, OSError):
        pass
    return orphaned


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Runs COMMAND in a Virtuoso container, with container name "
                    "available as {container}; exits with COMMAND's status."
    )
    parser.add_argument("data_dir", type=Path, metavar="DATA_DIR")
    parser.add_argument("--container-name", help="override container name (default: virtuoso_<data_dir.name>)")
    parser.add_argument("--start-timeout", type=float, default=30, help="startup timeout in seconds")
    parser.add_argument("--stop-timeout", type=float, default=30, help="stop timeout in seconds")
    parser.add_argument("command", nargs="+", metavar="COMMAND")
    args = parser.parse_args()
    
    container = VirtuosoContainer(
        args.data_dir,
        container_name=args.container_name,
        start_timeout_s=args.start_timeout,
        stop_timeout_s=args.stop_timeout
    )
    
    print(f"Starting container for {args.data_dir}...", file=sys.stderr)
    for signum in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(signum, lambda signum, frame: sys.exit(128 + signum))
    
    try:
        with container:
            # Replace {container} in command with actual container name
            expanded_cmd = [c.replace("{container}", container.container_name) for c in args.command]
            print(f"Ready. Container: {container.container_name}", file=sys.stderr)
            child = subprocess.Popen(expanded_cmd)
            # Ctrl-C belongs to the command
            previous = signal.signal(signal.SIGINT, signal.SIG_IGN)
            try:
                status = child.wait()
            finally:
                signal.signal(signal.SIGINT, previous)
            print("Stopping the container...", file=sys.stderr)
    except VirtuosoError as exc:
        sys.exit(f"{Path(sys.argv[0]).name}: {exc}")
    
    sys.exit(status)


if __name__ == "__main__":
    main()
