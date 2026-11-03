import argparse
import fcntl
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
PIN = json.loads((ROOT / "install/tigergraph.json").read_text())
IMAGE = PIN["image"]
GRAPH = "DBG"
GADMIN = "/home/tigergraph/tigergraph/app/cmd/gadmin"
GSQL = "/home/tigergraph/tigergraph/app/cmd/gsql"
DATA = "/home/tigergraph/tigergraph/data"
LABEL = "org.dbgbench.tigergraph"
# the cgroup the containers are created under (`docker --cgroup-parent`), set by
# benchmark_full.py to the OAR job's when it caps the run; unset: Docker's default
CGROUP_PARENT_ENV = "DBG_DOCKER_CGROUP_PARENT"
FORMAT_VERSION = 1
# gsql's messages for a failed statement
GSQL_ERROR = re.compile(r"(?im)\b(?:syntax error\b|semantic error\b|semantic check fails\b|error:|DRAFT\b|failed!"
                        r"|LOAD FAILURE\b|aborted\b)"
                        r"|failed:\s*[1-9]")


class TigerGraphError(RuntimeError):
    pass


def docker(*args: str, timeout: float = 60, input: str | None = None) -> str:
    try:
        result = subprocess.run(["docker", *args], input=input, text=True,
                                capture_output=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as exc:
        raise TigerGraphError(f"docker {' '.join(args[:2])}: {exc}") from exc
    if result.returncode:
        raise TigerGraphError((result.stdout + "\n" + result.stderr).strip())
    return result.stdout.strip()


def check_host() -> bool:
    if platform.system() != "Linux" or platform.machine() not in ("x86_64", "AMD64"):
        raise TigerGraphError("TigerGraph measurements require native Linux x86-64")
    host = os.environ.get("DOCKER_HOST")
    endpoint = (host if host and not os.environ.get("DOCKER_CONTEXT") else
                docker("context", "inspect", "--format", "{{.Endpoints.docker.Host}}"))
    if not endpoint.startswith("unix://"):
        raise TigerGraphError("TigerGraph requires a local Docker daemon")
    info = json.loads(docker("info", "--format", "{{json .}}"))
    if info.get("OSType") != "linux" or "docker desktop" in info.get("OperatingSystem", "").lower():
        raise TigerGraphError("Docker Desktop is unsuitable for local disk/cache measurements")
    return any("rootless" in option for option in info.get("SecurityOptions", []))


def gsql_files() -> list[Path]:
    """The .gsql queries the benchmark runs (queries/<class>/<query>.gsql, _archive/ left out)."""
    return sorted(p for p in (ROOT / "queries").glob("*/*.gsql") if not p.parent.name.startswith("_"))


def query_sources() -> dict[str, str]:
    """Each query's SHA-256, by its name (the file's, and the one its CREATE QUERY gives)."""
    return {p.stem: hashlib.sha256(p.read_bytes()).hexdigest() for p in gsql_files()}


def check_installation() -> None:
    check_host()
    try:
        docker("image", "inspect", IMAGE, timeout=10)
    except TigerGraphError as exc:
        raise TigerGraphError("pinned TigerGraph image unavailable; run bash install/tigergraph.sh") from exc


def running_servers() -> list[str]:
    try:
        return docker("ps", "--filter", f"label={LABEL}=true", "--format", "{{.Names}}", timeout=5).splitlines()
    except TigerGraphError:
        return []


def get_json(url: str, timeout: float = 5) -> dict[str, Any]:
    with urllib.request.urlopen(url, timeout=timeout) as response:
        return json.load(response)


def services_online(status: str, *, graph_loaded: bool = True) -> bool:
    rows = re.findall(r"\|\s*(GPE|GSE|GSQL|RESTPP)\s*\|\s*(\w+)\s*\|\s*(\w+)\s*\|", status)
    required = {"GPE", "GSE", "GSQL", "RESTPP"} if graph_loaded else {"GSQL", "RESTPP"}
    return required <= {name for name, service, process in rows
                        if service == "Online" and process == "Running"}


# the exports whose CSVs, when present, this process found to be those they were built from
CSVS_CHECKED: set[Path] = set()


def storage_id(path: Path) -> str:
    """The label value naming the export directory `path` on its containers."""
    return hashlib.sha256(str(path.resolve()).encode()).hexdigest()


def remove_export(path: Path) -> None:
    """Removes the containers working on the export directory `path`, then
    `path`, through a root container of the pinned image for the files owned
    by the container's user that a plain removal cannot delete."""
    names = docker("ps", "--all", "--filter", f"label={LABEL}.storage={storage_id(path)}",
                   "--format", "{{.Names}}").split()
    if names:
        docker("rm", "--force", *names)
    if path.is_symlink():
        path.unlink()
        return
    if not path.exists():
        return
    try:
        shutil.rmtree(path)
    except OSError:
        parent = path.resolve().parent
        docker("run", "--rm", "--pull=never", "--user", "0", "--entrypoint", "rm",
               "--mount", f"type=bind,src={parent},dst=/parent", IMAGE, "-rf", f"/parent/{path.name}",
               timeout=600)


def cgroup_oom_kills(pid: int) -> int | None:
    """How many processes of the memory cgroup of process `pid` (v1 or v2) the
    kernel's OOM killer has killed; None if not readable."""
    try:
        lines = Path(f"/proc/{pid}/cgroup").read_text().splitlines()
    except OSError:
        return None
    files: list[Path] = []
    for line in lines:
        _, controllers, cgroup = line.split(":", 2)
        if "memory" in controllers.split(","):
            files.insert(0, Path("/sys/fs/cgroup/memory") / cgroup.lstrip("/") / "memory.oom_control")
        elif controllers == "":
            files.append(Path("/sys/fs/cgroup") / cgroup.lstrip("/") / "memory.events")
    for path in files:
        try:
            for row in path.read_text().splitlines():
                name, _, value = row.partition(" ")
                if name == "oom_kill":
                    return int(value)
        except (OSError, ValueError):
            continue
    return None


class TigerGraphServer:
    def __init__(self, path: Path, *, initialise: bool = False,
                 csv_dir: Path | None = None, startup_timeout: float = 240):
        self.path = path.resolve()
        self.initialise = initialise
        self.csv_dir = csv_dir.resolve() if csv_dir else None
        self.startup_timeout = startup_timeout
        self.name = "dbgbench-tg-" + uuid.uuid4().hex
        self.uri = ""
        self.gsql_uri = ""
        self.created = False
        self.lock_file: Any = None
        self.manifest: dict[str, Any] = {}
        self.uid, self.gid = os.getuid(), os.getgid()
        # whether the running container's settings are in environment.log
        self.described = False
        # the container's OOM kills when it started; None if not readable
        self.oom_base: int | None = None

    def exec(self, *args: str, timeout: float = 60, user: str = "tigergraph") -> str:
        return docker("exec", "--user", user, self.name, *args, timeout=timeout)

    def _create(self) -> None:
        if check_host():
            self.uid, self.gid = 0, 0
        if self.created:
            raise TigerGraphError("container already started")
        if not self.initialise:
            try:
                manifest = json.loads((self.path / "manifest.json").read_text())
            except (OSError, ValueError) as exc:
                raise TigerGraphError(f"incomplete TigerGraph export: {self.path}") from exc
            if not isinstance(manifest, dict):
                raise TigerGraphError(f"invalid TigerGraph export manifest: {self.path}")
            if (manifest.get("image") != IMAGE or manifest.get("queries") != query_sources()
                    or manifest.get("format") != FORMAT_VERSION):
                raise TigerGraphError("TigerGraph export image or installed queries changed; re-export the graph")
            self.manifest = manifest
            if self.path not in CSVS_CHECKED:
                self.check_csvs()
                CSVS_CHECKED.add(self.path)
        self.path.mkdir(parents=True, exist_ok=True)
        self.lock_file = (self.path / ".server.lock").open("a")
        try:
            fcntl.flock(self.lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise TigerGraphError(f"TigerGraph export is already in use: {self.path}") from exc
        storage = storage_id(self.path)
        existing = docker("ps", "--all", "--filter", f"label={LABEL}.storage={storage}",
                          "--format", "{{.Names}}")
        if existing:
            raise TigerGraphError(f"a container still owns this TigerGraph export: {existing}")
        cgroup = []
        if os.environ.get(CGROUP_PARENT_ENV):
            driver = docker("info", "--format", "{{.CgroupDriver}}", timeout=10)
            if driver != "cgroupfs":
                raise TigerGraphError(f"the run's cgroup needs Docker's cgroupfs cgroup driver, not {driver}")
            cgroup = ["--cgroup-parent", os.environ[CGROUP_PARENT_ENV]]
        mounts = ["--mount", f"type=bind,src={self.path},dst=/persist"]
        if self.csv_dir:
            mounts += ["--mount", f"type=bind,src={self.csv_dir},dst=/input,readonly"]
        docker("create", "--pull=never", "--name", self.name, "--hostname", "dbgbench-tigergraph",
               "--label", f"{LABEL}=true", "--label", f"{LABEL}.storage={storage}", *cgroup,
               "--ulimit", "nofile=1000000:1000000",
               "--publish", "127.0.0.1::9000", "--publish", "127.0.0.1::14240",
               "--stop-timeout", "30",
               *mounts, "--entrypoint", "/bin/bash", IMAGE, "-c", "sleep infinity")
        self.created = True
        docker("start", self.name)
        if self.initialise:
            self.exec("/bin/bash", "-c",
                      f"mkdir -p /persist/data /persist/log /persist/tmp; cp -a {DATA}/. /persist/data/",
                      user="0", timeout=120)
        self.exec("chmod", "755", "/persist", user="0")
        self.exec("chown", "-R", f"1001:{self.gid}", "/persist/data", "/persist/log", "/persist/tmp",
                  user="0", timeout=120)
        self.exec("/bin/bash", "-c",
                  "chmod -R g+rwX /persist/data /persist/log /persist/tmp; "
                  "find /persist/data /persist/log /persist/tmp -type d -exec chmod g+s {} +",
                  user="0", timeout=120)
        self.exec("/bin/bash", "-c",
                  f"rm -rf {DATA}; ln -s /persist/data {DATA}; "
                  "rm -rf /home/tigergraph/tigergraph/log /home/tigergraph/tigergraph/tmp; "
                  "ln -s /persist/log /home/tigergraph/tigergraph/log; "
                  "ln -s /persist/tmp /home/tigergraph/tigergraph/tmp",
                  user="0")
        docker("exec", "--detach", self.name, "/bin/bash", "/home/tigergraph/entrypoint.sh")

    def start(self) -> None:
        """Creates the container, starts its services and waits until they serve the graph."""
        self.described = False
        try:
            self._create()
        except OSError as exc:
            raise TigerGraphError(f"could not open {self.path}: {exc}") from exc
        self.oom_base = self.oom_kills()
        ports = json.loads(docker("inspect", "--format", "{{json .NetworkSettings.Ports}}", self.name))
        self.uri = "http://127.0.0.1:" + ports["9000/tcp"][0]["HostPort"]
        self.gsql_uri = "http://127.0.0.1:" + ports["14240/tcp"][0]["HostPort"]
        deadline = time.monotonic() + self.startup_timeout
        while time.monotonic() < deadline:
            try:
                reply = get_json(self.uri + "/echo")
                status = self.exec(GADMIN, "status", "GPE", "GSE", "GSQL", "RESTPP", timeout=10)
                if reply.get("error") is False and services_online(status, graph_loaded=not self.initialise):
                    self.exec("chgrp", "-R", str(self.gid), "/persist/data", "/persist/log", "/persist/tmp",
                              user="0", timeout=120)
                    self.exec("chmod", "-R", "g+rX", "/persist/data", "/persist/log", "/persist/tmp",
                              user="0", timeout=120)
                    return
            except (OSError, ValueError, urllib.error.URLError, TigerGraphError):
                pass
            time.sleep(1)
        raise TigerGraphError("TigerGraph did not become ready: " + self.logs())

    def gsql(self, text: str, timeout: float = 600) -> str:
        docker("exec", "-i", self.name, "tee", "/tmp/dbgbench.gsql", input=text)
        output = self.exec(GSQL, "-u", "tigergraph", "-p", "tigergraph",
                           "/tmp/dbgbench.gsql", timeout=timeout)
        if GSQL_ERROR.search(output):
            raise TigerGraphError(output)
        return output

    def check_csvs(self) -> None:
        """Raises TigerGraphError if the graph's CSVs, when in the export's directory, are not those it was built from."""
        csv_dir = self.path.parent / (self.path.name.removesuffix(".tigergraph") + "_csv")
        if not csv_dir.is_dir():
            return
        for name, digest in self.manifest.get("csv_sha256", {}).items():
            try:
                with (csv_dir / f"{name}.csv").open("rb") as stream:
                    current = hashlib.file_digest(stream, "sha256").hexdigest()
            except OSError:
                current = None
            if current != digest:
                raise TigerGraphError(f"{self.path} was built from other CSVs than {csv_dir} ({name}.csv); "
                                      "re-export the graph")

    def oom_kills(self) -> int | None:
        """The container's OOM kills so far; None if not readable."""
        try:
            pid = int(docker("inspect", "--format", "{{.State.Pid}}", self.name, timeout=10))
        except (TigerGraphError, ValueError):
            return None
        return cgroup_oom_kills(pid) if pid > 0 else None

    def oom_killed(self) -> bool:
        """Whether the OOM killer killed a process of the container since it started."""
        now = self.oom_kills()
        if self.oom_base is not None and now is not None and now > self.oom_base:
            return True
        try:
            return docker("inspect", "--format", "{{.State.OOMKilled}}", self.name, timeout=10) == "true"
        except TigerGraphError:
            return False

    def alive(self) -> bool:
        try:
            return self.created and docker("inspect", "--format", "{{.State.Running}}", self.name, timeout=10) == "true"
        except TigerGraphError:
            return False

    def restart(self) -> None:
        self.close()
        self.start()

    def log_tail(self) -> str:
        return self.logs()

    def logs(self) -> str:
        try:
            return self.exec("/bin/bash", "-c",
                             "tail -n 20 /persist/log/restpp/restpp.INFO /persist/log/gpe/gpe_1.INFO 2>/dev/null")
        except TigerGraphError as exc:
            return str(exc)

    def close(self, *, force: bool = False) -> None:
        try:
            if not self.created:
                return
            if not force:
                try:
                    self.exec(GADMIN, "stop", "all", "-y", timeout=60)
                except TigerGraphError:
                    pass
        finally:
            try:
                if self.created:
                    try:
                        docker("stop", "--time", "0", self.name)
                        docker("start", self.name)
                        self.exec("chown", "-R", f"{self.uid}:{self.gid}", "/persist", user="0", timeout=120)
                        self.exec("chmod", "-R", "u+rwX", "/persist", user="0", timeout=120)
                    finally:
                        docker("rm", "--force", self.name)
                        self.created = False
            finally:
                if self.lock_file is not None:
                    self.lock_file.close()
                    self.lock_file = None

    def __enter__(self) -> "TigerGraphServer":
        try:
            self.start()
        except BaseException:
            self.close(force=True)
            raise
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close(force=exc[0] is not None)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["install"])
    parser.parse_args()
    check_host()
    try:
        identity = json.loads(docker("image", "inspect", IMAGE))[0]
    except TigerGraphError:
        docker("pull", "--platform", PIN["platform"], IMAGE, timeout=1800)
        identity = json.loads(docker("image", "inspect", IMAGE))[0]
    out = ROOT / "tools" / "tigergraph-image.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({**PIN, "id": identity["Id"]}, indent=2) + "\n")
    print(f"TigerGraph Community {PIN['version']}: {identity['Id']}")


if __name__ == "__main__":
    main()
