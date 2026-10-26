"""Runs a command and writes its peak RSS, in bytes, to a file.

Usage: python utils/peak_rss.py <outfile> <command> [<arg> ...]
The peak is the largest resident set of the command and of the descendants
it waited for (not their sum). Exits as the command did: with its exit code,
or killed by the same signal.
"""

import os
import resource
import signal
import subprocess
import sys


def main() -> None:
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    outfile, cmd = sys.argv[1], sys.argv[2:]
    # so that a stopped command is still waited for, its peak written
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(sig, signal.SIG_IGN)
    try:
        proc = subprocess.Popen(cmd, preexec_fn=lambda: [signal.signal(s, signal.SIG_DFL)
                                                         for s in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP)])
    except OSError as exc:
        sys.exit(f"{sys.argv[0]}: {exc}")
    _, status, usage = os.wait4(proc.pid, 0)
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(sig, signal.SIG_DFL)
    proc.returncode = os.waitstatus_to_exitcode(status)
    # ru_maxrss is in KiB on Linux, in bytes on macOS
    peak = usage.ru_maxrss * (1 if sys.platform == "darwin" else 1024)
    with open(outfile, "w") as f:
        f.write(f"{peak}\n")
    if os.WIFSIGNALED(status):
        signum = os.WTERMSIG(status)
        if signum not in (signal.SIGKILL, signal.SIGSTOP):
            signal.signal(signum, signal.SIG_DFL)
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        os.kill(os.getpid(), signum)
    sys.exit(proc.returncode)


if __name__ == "__main__":
    main()
