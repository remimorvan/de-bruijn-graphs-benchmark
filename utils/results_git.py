"""Where a finished or stopped run goes: the results worktree, the commit and
push of its directory, and the suffix and question of a run that ended early."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

from utils.console import bold, dim, green, yellow
from utils.recording import print_run_dir


# Results live on their own orphan branch: run directories at its root, no
# shared history with the code branches, so publishing results never
# publishes code (and the reverse).
RESULTS_BRANCH = "results"
# A push that outlives this is treated as failed rather than left to hang a
# finished run.
PUSH_TIMEOUT_S = 120


def _git_failure(proc: subprocess.CompletedProcess[str]) -> str:
    """The line of git's output that says what went wrong."""
    lines = [line.strip() for line in (proc.stderr + proc.stdout).splitlines() if line.strip()]
    for line in lines:
        if line.startswith(("error:", "fatal:")) or "rejected" in line:
            return line
    return lines[0] if lines else "git failed"


def _git(*args: str, timeout: int | None = None) -> subprocess.CompletedProcess[str] | None:
    """Runs git, never interactively. None if git could not be run at all."""
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    env.setdefault("GIT_SSH_COMMAND", "ssh -oBatchMode=yes")
    try:
        return subprocess.run(["git", *args], capture_output=True, text=True, env=env,
                              timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None


def _checked_out_branch(path: Path) -> str | None:
    """The branch the worktree containing `path` has checked out -- named
    even when the branch has no commits yet -- or None if `path` isn't in a
    worktree."""
    probe = _git("-C", str(path), "symbolic-ref", "--short", "HEAD")
    if probe is None or probe.returncode != 0:
        return None
    return probe.stdout.strip()


def _is_results_worktree(path: Path) -> bool:
    """Whether `path` is itself a worktree with RESULTS_BRANCH checked out. A
    plain directory inside the repository is not, even though git answers for
    it from the enclosing checkout."""
    return (path / ".git").exists() and _checked_out_branch(path) == RESULTS_BRANCH


def ensure_results_worktree(results_dir: Path) -> None:
    """Checks RESULTS_BRANCH out as a worktree at results_dir, creating the
    orphan branch on first use, so that a run writes its results straight
    into the branch that keeps them. Only done for a directory that is
    absent or empty: git will not adopt one that already holds files."""
    # Absolute: git resolves a relative path against -C's directory, not ours.
    results_dir = results_dir.resolve()
    if _is_results_worktree(results_dir):
        return
    anchor = results_dir.parent
    if not anchor.exists():
        return
    in_repo = _git("-C", str(anchor), "rev-parse", "--absolute-git-dir")
    if in_repo is None or in_repo.returncode != 0:
        return
    known = _git("-C", str(anchor), "rev-parse", "--verify", "--quiet",
                 f"refs/heads/{RESULTS_BRANCH}")
    branch_exists = known is not None and known.returncode == 0
    add_args = ([str(results_dir), RESULTS_BRANCH] if branch_exists
                else ["--orphan", "-b", RESULTS_BRANCH, str(results_dir)])
    if results_dir.exists() and any(results_dir.iterdir()):
        name = results_dir.name
        add = (f"git worktree add {name} {RESULTS_BRANCH}" if branch_exists
               else f"git worktree add --orphan -b {RESULTS_BRANCH} {name}")
        print(yellow(f"! {name}{os.sep} holds files but is not a {RESULTS_BRANCH} "
                      "worktree, so runs written there cannot be committed."))
        print(yellow("  To adopt it, keeping the runs already in it:"))
        print(dim(f"      cd {anchor}"))
        print(dim(f"      mv {name} {name}.bak"))
        print(dim(f"      {add}"))
        print(dim(f"      mv {name}.bak/* {name}/ && rmdir {name}.bak"))
        print()
        return
    added = _git("-C", str(anchor), "worktree", "add", *add_args)
    if added is None or added.returncode != 0:
        detail = _git_failure(added) if added is not None else "git could not be run"
        print(yellow(f"! results worktree not created: {detail}"))
        return
    print(green(f"✓ {RESULTS_BRANCH} checked out as a worktree at {results_dir}{os.sep}"))


def commit_run_dir(run_dir: Path, interrupted: bool = False) -> bool:
    """Commits the run directory in the results worktree, naming it as the
    commit's only pathspec so that nothing else there is swept in. Results
    already on disk are never lost to a git failure, only reported."""
    worktree = run_dir.parent
    if not _is_results_worktree(worktree):
        print(yellow(f"! results not committed: {worktree}{os.sep} is not a "
                      f"{RESULTS_BRANCH} worktree"))
        return False
    added = _git("-C", str(worktree), "add", "-f", "--", run_dir.name)
    if added is None or added.returncode != 0:
        detail = _git_failure(added) if added is not None else "git could not be run"
        print(yellow(f"! results not committed: {detail}"))
        return False
    message = (f"benchmark results {run_dir.name} (autocommit"
               + (", interrupted)" if interrupted else ")"))
    committed = _git("-C", str(worktree), "commit", "-m", message, "--", run_dir.name)
    if committed is None or committed.returncode != 0:
        detail = _git_failure(committed) if committed is not None else "git could not be run"
        print(yellow(f"! results not committed: {detail}"))
        return False
    revision = _git("-C", str(worktree), "rev-parse", "--short", "HEAD")
    commit = revision.stdout.strip() if revision is not None else ""
    print(green(bold(f"✓ Results committed as {commit or '(unknown)'} on {RESULTS_BRANCH}")))
    return True


def push_run_dir(run_dir: Path) -> None:
    """Publishes RESULTS_BRANCH. Being an orphan branch, it carries only
    results commits -- no code commit is published with them. Never forced,
    and never interactive: a credential git would have to ask for fails here
    instead of hanging a finished run."""
    worktree = run_dir.parent
    origin = _git("-C", str(worktree), "remote", "get-url", "origin")
    if origin is None or origin.returncode != 0:
        print(dim("! results not pushed: no 'origin' remote"))
        return
    pushed = _git("-C", str(worktree), "push", "-u", "origin", RESULTS_BRANCH,
                  timeout=PUSH_TIMEOUT_S)
    if pushed is None:
        print(yellow(f"! results not pushed: git push failed or exceeded {PUSH_TIMEOUT_S}s"))
        return
    if pushed.returncode != 0:
        print(yellow(f"! results not pushed: {_git_failure(pushed)}"))
        return
    created = " (branch created)" if "new branch" in pushed.stderr else ""
    print(green(bold(f"✓ Results pushed to origin/{RESULTS_BRANCH}{created}")))


INTERRUPTED_SUFFIX = "_interrupted"
CRASHED_SUFFIX = "_crash"


def mark_run_dir(run_dir: Path, suffix: str) -> Path:
    """Renames a run directory to record that it ended early, so a partial
    run is recognisable in the results branch without opening its
    environment.log. Returns where it now is."""
    marked = run_dir.with_name(run_dir.name + suffix)
    try:
        run_dir.rename(marked)
    except OSError as exc:
        print(yellow(f"! could not rename {run_dir.name}: {exc}"))
        return run_dir
    return marked


def ask_interrupted(can_commit: bool) -> str:
    """What to do with a run that was stopped: "commit", "keep" or "delete".
    Keeping, and committing where the run could have committed at all, is the
    default: the experiments that did finish are already in the CSVs. Never
    blocks -- with no terminal to answer (a batch job, nohup, a scheduler
    killing the run at its walltime) it takes the default rather than waiting
    for input that cannot come."""
    default = "commit" if can_commit else "keep"
    choices = ([("1", "commit", "keep and commit"), ("2", "keep", "keep, don't commit"),
                ("3", "delete", "delete")] if can_commit
               else [("1", "keep", "keep"), ("2", "delete", "delete")])
    if not sys.stdin.isatty():
        print(dim(f"  no terminal to ask on, so: {dict((v, l) for _, v, l in choices)[default]}"))
        return default
    print()
    for token, value, label in choices:
        print(f"  {token}) {label}" + (dim("   [default]") if value == default else ""))
    for _ in range(3):
        try:
            answer = input(bold("What should happen to this run? [1] ")).strip()
        except (KeyboardInterrupt, EOFError):
            print()
            return default
        if not answer:
            return default
        for token, value, _label in choices:
            if answer == token:
                return value
        print(yellow(f"! not one of {', '.join(t for t, _, _ in choices)}"))
    return default


def finish_interrupted(run_dir: Path, can_commit: bool) -> None:
    """Marks a stopped run's directory with INTERRUPTED_SUFFIX, then keeps,
    commits or deletes it as chosen. The suffix is on the directory name so
    that a partial run is recognisable in the results branch without opening
    its environment.log."""
    marked = mark_run_dir(run_dir, INTERRUPTED_SUFFIX)
    choice = ask_interrupted(can_commit)
    if choice == "delete":
        shutil.rmtree(marked, ignore_errors=True)
        print(dim(f"  deleted {marked.name}{os.sep}"))
        return
    print_run_dir(marked)
    if choice == "commit" and commit_run_dir(marked, interrupted=True):
        push_run_dir(marked)
