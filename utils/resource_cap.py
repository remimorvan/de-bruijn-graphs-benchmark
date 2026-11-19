"""A full run's resource cap: the OAR job's v1 memory and cpuset cgroups narrowed
(with sudo-g5k) for benchmark_full.py and all it starts, the engine settings
matching it, and what our memory cgroup leaves us, capped or not."""

import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

CGROUP_ROOT = Path("/sys/fs/cgroup")
CONTROLLERS = ("memory", "cpuset")
SUDO = "sudo-g5k"
SUDO_TIMEOUT_S = 60
# DuckDB's memory_limit: below its default 80%, as its process may exceed it
ENGINE_MEMORY_SHARE = 0.7
# LadybugDB's buffer pool: below its default 80%, as it allocates outside the pool too
LBUG_MEMORY_SHARE = 2 / 3
# and during its export, which allocates more outside the pool
LBUG_EXPORT_MEMORY_SHARE = 1 / 2
# LadybugDB's threads for queries, at most: faster than 32 on grvingt's long queries
LBUG_QUERY_THREADS = 8
# read by utils/engines.py and the export scripts; unset without a cap
DUCKDB_SETTINGS_ENV = "DBG_DUCKDB_SETTINGS"
LBUG_BUFFER_ENV = "DBG_LBUG_BUFFER_MB"
LBUG_EXPORT_BUFFER_ENV = "DBG_LBUG_EXPORT_BUFFER_MB"
LBUG_THREADS_ENV = "DBG_LBUG_THREADS"
LBUG_EXPORT_THREADS_ENV = "DBG_LBUG_EXPORT_THREADS"
# v1's memory.limit_in_bytes when there is no limit is about 2^63
NO_LIMIT_BYTES = 1 << 60


class CapError(Exception):
    pass


class MemoryProbeError(Exception):
    """The available RAM could not be read."""


@dataclass
class Cap:
    memory_gib: int
    cpus: list[int]
    mems: list[int]
    cgroups: dict[str, Path]  # controller -> the job's cgroup, narrowed

    def describe(self) -> str:
        return (f"{self.memory_gib} GiB, {len(self.cpus)} CPUs ({cpu_list(self.cpus)}), "
                f"NUMA nodes {cpu_list(self.mems)}, cgroups {', '.join(map(str, self.cgroups.values()))}")


def parse_cpu_list(text: str) -> list[int]:
    """The CPUs of a kernel list such as `0-15,64-79`."""
    cpus: list[int] = []
    for part in text.strip().split(","):
        if part:
            first, _, last = part.partition("-")
            cpus += range(int(first), int(last or first) + 1)
    return cpus


def cpu_list(cpus: list[int]) -> str:
    """The kernel list of `cpus`, e.g. `0-15,64-79`."""
    ranges: list[str] = []
    for cpu in sorted(cpus):
        if ranges and int(ranges[-1].split("-")[-1]) == cpu - 1:
            ranges[-1] = f"{ranges[-1].split('-')[0]}-{cpu}"
        else:
            ranges.append(str(cpu))
    return ",".join(ranges)


def usable_cpus() -> int:
    """The CPUs this process may run on."""
    if hasattr(os, "sched_getaffinity"):
        return len(os.sched_getaffinity(0))
    return os.cpu_count() or 1


def choose_cpus(threads: int) -> tuple[list[int], list[int]]:
    """`threads` CPUs made of whole physical cores (each with all its SMT
    siblings), NUMA node by node from node 0, and the nodes they are on."""
    if sys.platform != "linux":
        raise CapError("cgroups are Linux only")
    nodes = sorted(int(p.name[4:]) for p in Path("/sys/devices/system/node").glob("node[0-9]*"))
    allowed = os.sched_getaffinity(0)
    chosen: list[int] = []
    mems: list[int] = []
    for node in nodes:
        for cpu in parse_cpu_list((Path(f"/sys/devices/system/node/node{node}") / "cpulist").read_text()):
            siblings = parse_cpu_list(
                Path(f"/sys/devices/system/cpu/cpu{cpu}/topology/thread_siblings_list").read_text())
            if (cpu in chosen or not set(siblings) <= allowed
                    or len(chosen) + len(siblings) > threads):
                continue
            chosen += siblings
            if node not in mems:
                mems.append(node)
            if len(chosen) == threads:
                return sorted(chosen), mems
    raise CapError(f"cannot make {threads} CPUs of whole cores out of the {len(allowed)} allowed")


def job_cgroup(controller: str) -> Path:
    """Our cgroup of v1 `controller`."""
    for line in Path("/proc/self/cgroup").read_text().splitlines():
        _, controllers, path = line.split(":", 2)
        if controller in controllers.split(","):
            return CGROUP_ROOT / controller / path.lstrip("/")
    raise CapError(f"no cgroup v1 '{controller}' controller in /proc/self/cgroup (cgroup v2 is not supported)")


def _write(path: Path, value: str) -> None:
    """Writes `value` into the cgroup file `path`, as root through sudo-g5k."""
    cmd = [SUDO, "tee", str(path)]
    try:
        done = subprocess.run(cmd, input=value, capture_output=True, text=True, timeout=SUDO_TIMEOUT_S)
    except (OSError, subprocess.SubprocessError) as exc:
        raise CapError(f"{' '.join(cmd)}: {exc}") from exc
    if done.returncode != 0:
        raise CapError(f"{' '.join(cmd)} < {value!r}: {done.stderr.strip() or f'exit code {done.returncode}'}")


def apply_cap(memory_gib: int, threads: int) -> Cap:
    """Narrows the OAR job's cgroups, which hold this process and all the job
    starts (OAR still kills them all at its end), and sets the engine settings'
    environment variables. A failure may leave them partly narrowed."""
    if sys.platform != "linux":
        raise CapError("cgroups are Linux only")
    cpus, mems = choose_cpus(threads)
    cap = Cap(memory_gib, cpus, mems, {c: job_cgroup(c) for c in CONTROLLERS})
    memory, cpuset = cap.cgroups["memory"], cap.cgroups["cpuset"]
    limit = str(memory_gib << 30)
    try:
        job_limit = int((memory / "memory.limit_in_bytes").read_text())
    except (OSError, ValueError) as exc:
        raise CapError(f"cannot read the job's memory limit: {exc}") from exc
    if job_limit < int(limit):
        raise CapError(f"the job's memory cgroup allows only {job_limit >> 30} GiB")
    # memory.memsw.limit_in_bytes (memory + swap) may not go below memory.limit_in_bytes
    _write(memory / "memory.limit_in_bytes", limit)
    if (memory / "memory.memsw.limit_in_bytes").exists():
        _write(memory / "memory.memsw.limit_in_bytes", limit)
    _write(cpuset / "cpuset.cpus", cpu_list(cpus))
    _write(cpuset / "cpuset.mems", cpu_list(mems))
    if os.sched_getaffinity(0) != set(cpus):
        raise CapError(f"the CPUs allowed after narrowing {cpuset} are not {cpu_list(cpus)}")
    engine_mib = int((memory_gib << 10) * ENGINE_MEMORY_SHARE)
    os.environ[DUCKDB_SETTINGS_ENV] = f"SET memory_limit='{engine_mib}MiB'; SET threads={threads};"
    os.environ[LBUG_BUFFER_ENV] = str(int((memory_gib << 10) * LBUG_MEMORY_SHARE))
    os.environ[LBUG_EXPORT_BUFFER_ENV] = str(int((memory_gib << 10) * LBUG_EXPORT_MEMORY_SHARE))
    os.environ[LBUG_THREADS_ENV] = str(min(threads, LBUG_QUERY_THREADS))
    os.environ[LBUG_EXPORT_THREADS_ENV] = str(threads)
    return cap


def memory_cgroup() -> tuple[Path, int] | None:
    """Our memory cgroup's directory and cgroup version (1 or 2); None without one."""
    try:
        return job_cgroup("memory"), 1
    except (OSError, CapError):
        pass
    try:
        lines = Path("/proc/self/cgroup").read_text().splitlines()
    except OSError:
        return None
    for line in lines:
        hierarchy, controllers, path = line.split(":", 2)
        if hierarchy == "0" and controllers == "":
            return CGROUP_ROOT / path.lstrip("/"), 2
    return None


def oom_kills() -> int | None:
    """How many processes of our memory cgroup (cgroup v1 or v2) the kernel's OOM
    killer has killed so far; None without a readable memory cgroup."""
    found = memory_cgroup()
    if found is None:
        return None
    path, version = found
    try:
        for counter in (path / ("memory.oom_control" if version == 1 else "memory.events")).read_text().splitlines():
            name, _, value = counter.partition(" ")
            if name == "oom_kill":
                return int(value)
    except (OSError, ValueError):
        pass
    return None


def cgroup_available_mb() -> int | None:
    """What our memory cgroup's limit leaves us, page cache counted as free (as
    in MemAvailable); None without a readable limit."""
    found = memory_cgroup()
    if found is None:
        return None
    path, version = found
    try:
        limit_file, usage_file, file_keys = (
            ("memory.limit_in_bytes", "memory.usage_in_bytes", ("total_active_file", "total_inactive_file"))
            if version == 1 else ("memory.max", "memory.current", ("file",)))
        limit_text = (path / limit_file).read_text().strip()
        if limit_text == "max" or int(limit_text) >= NO_LIMIT_BYTES:
            return None
        stat = dict(line.split() for line in (path / "memory.stat").read_text().splitlines())
        used = int((path / usage_file).read_text()) - sum(int(stat.get(key, 0)) for key in file_keys)
        return (int(limit_text) - max(0, used)) >> 20
    except (OSError, ValueError):
        return None


def available_memory_mb() -> int:
    """RAM available now: MemAvailable on Linux, or less if our memory cgroup
    leaves less; free, inactive and speculative pages on macOS."""
    try:
        if sys.platform == "linux":
            match = re.search(r"^MemAvailable:\s+(\d+) kB", Path("/proc/meminfo").read_text(), re.M)
            if match:
                cgroup_mb = cgroup_available_mb()
                return int(match[1]) // 1024 if cgroup_mb is None else min(int(match[1]) // 1024, cgroup_mb)
        elif sys.platform == "darwin":
            vm_stat = subprocess.run(["vm_stat"], capture_output=True, text=True, timeout=10).stdout
            page = re.search(r"page size of (\d+) bytes", vm_stat)
            pages = re.findall(r"^Pages (?:free|inactive|speculative):\s+(\d+)\.", vm_stat, re.M)
            if page and len(pages) == 3:
                return int(page[1]) * sum(map(int, pages)) // (1 << 20)
    except (OSError, subprocess.SubprocessError):
        pass
    raise MemoryProbeError(f"cannot tell the available RAM on {sys.platform}")
