"""What a benchmark run prints: colours, durations and sizes, each engine
block's progress line, and the interactive checkbox menus."""

import shutil
import sys
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING

from utils.environment import Changes
from utils.run_state import STATE

if TYPE_CHECKING:
    import curses


# --- reporting ---------------------------------------------------------------

# ANSI colors, disabled automatically when stdout isn't a terminal (e.g. piped
# to a file or `less`) so no stray escape codes leak into saved output.
USE_COLOR = sys.stdout.isatty()


def _c(sgr: str, s: str) -> str:
    return f"\033[{sgr}m{s}\033[0m" if USE_COLOR else s


def bold(s: str) -> str:      return _c("1", s)
def dim(s: str) -> str:       return _c("2", s)
def green(s: str) -> str:     return _c("32", s)
def red(s: str) -> str:       return _c("31", s)
def yellow(s: str) -> str:    return _c("33", s)
def magenta(s: str) -> str:   return _c("35", s)
def cyan_bold(s: str) -> str: return _c("1;36", s)


def format_ms(ms: float) -> str:
    """Human-friendly duration for the console; time.csv keeps raw milliseconds."""
    if ms < 1000:
        return f"{ms:.0f}ms"
    seconds = ms / 1000
    if seconds < 60:
        return f"{seconds:.1f}s"
    minutes, seconds = divmod(seconds, 60)
    return f"{int(minutes)}m {seconds:.0f}s"


def format_bytes(n: int) -> str:
    """Human-friendly byte count for the console; time.csv keeps raw MB."""
    if n >= 1024 ** 3:
        return f"{n / 1024 ** 3:.1f}GB"
    if n >= 1024 ** 2:
        return f"{n / 1024 ** 2:.0f}MB"
    if n >= 1024:
        return f"{n / 1024:.0f}KB"
    return f"{n}B"


def format_dirty(dirty: list[tuple[str, Changes]]) -> str:
    """The checkouts not known to be clean, as one phrase -- what each one
    carries where git could say, and why not where it couldn't. Tracked and
    untracked are counted apart: a commit identifies only the first."""
    parts = []
    for name, changes in dirty:
        if changes is None:
            parts.append(f"{name} (could not be checked)")
            continue
        tracked, untracked = changes
        counts = ([f"{len(tracked)} tracked modified"] if tracked else []
                  ) + ([f"{len(untracked)} untracked"] if untracked else [])
        parts.append(f"{name} ({', '.join(counts)})")
    return ", ".join(parts)


DIRTY_FILES_SHOWN = 20


def dirty_file_lines(dirty: list[tuple[str, Changes]]) -> list[str]:
    """The uncommitted paths behind the warning, grouped by checkout and
    capped -- printed once, where the run starts and they can still be acted
    on; environment.log carries the full list."""
    lines = []
    for name, changes in dirty:
        if changes is None:
            continue
        tracked, untracked = changes
        files = [("modified", f) for f in tracked] + [("untracked", f) for f in untracked]
        if not files:
            continue
        lines.append(f"    {name}")
        lines += [f"      {kind:<10} {f}" for kind, f in files[:DIRTY_FILES_SHOWN]]
        if len(files) > DIRTY_FILES_SHOWN:
            lines.append(f"      ... and {len(files) - DIRTY_FILES_SHOWN} more"
                          " (full list in environment.log)")
    return lines


PROGRESS_BAR_WIDTH = 30
PROGRESS_BAR_MIN_WIDTH = 5


@dataclass
class Progress:
    """One line per engine block: redrawn in place as a progress bar,
    right-aligned, on a terminal (on a second line when the first is too
    narrow); printed once otherwise."""
    engine: str
    dbname: str
    total: int
    started: float
    done: int = 0
    two_lines: bool = False

    def start(self) -> None:
        if not USE_COLOR:
            print(f"{self.engine} on {self.dbname}: {self.total} run{'s' if self.total != 1 else ''}")
            sys.stdout.flush()
            return
        name, count, clock = self.texts()
        room = shutil.get_terminal_size().columns - 1 - len(f"{name}   {count}  {clock}")
        if room < PROGRESS_BAR_MIN_WIDTH:
            self.two_lines = True
            print(f"{bold(self.engine)} on {self.dbname}")
        self.draw()

    def texts(self) -> tuple[str, str, str]:
        minutes, seconds = divmod(int(time.perf_counter() - self.started), 60)
        hours, minutes = divmod(minutes, 60)
        return (f"{self.engine} on {self.dbname}", f"{self.done:>{len(str(self.total))}}/{self.total}",
                f"{hours}:{minutes:02d}:{seconds:02d}")

    def bar(self, width: int) -> str:
        filled = width * self.done // self.total if self.total else width
        return "█" * filled + "·" * (width - filled)

    def draw(self) -> None:
        if not USE_COLOR:
            return
        name, count, clock = self.texts()
        columns = shutil.get_terminal_size().columns - 1
        if self.two_lines:
            width = min(PROGRESS_BAR_WIDTH, columns - len(f" {count}  {clock}"))
            if width < 1:
                line = f"{count}  {clock}"[:columns]
            else:
                pad = " " * (columns - width - len(f" {count}  {clock}"))
                line = f"{pad}{dim(self.bar(width))} {count}  {dim(clock)}"
        else:
            width = min(PROGRESS_BAR_WIDTH, columns - len(f"{name}   {count}  {clock}"))
            if width < PROGRESS_BAR_MIN_WIDTH:
                line = f"{name}  {count}  {clock}"[:columns]
            else:
                pad = " " * (columns - len(f"{name}  ") - width - len(f" {count}  {clock}"))
                line = f"{bold(self.engine)} on {self.dbname}  {pad}{dim(self.bar(width))} {count}  {dim(clock)}"
        print(f"\r\033[K{line}", end="")
        sys.stdout.flush()


def warn(message: str) -> None:
    """Prints `message` in yellow on a line of its own, then redraws the
    progress line it interrupted, if any."""
    interrupting = STATE.progress is not None and USE_COLOR
    print(("\n" if interrupting else "") + yellow(message))
    if interrupting and STATE.progress is not None:
        if STATE.progress.two_lines:
            print(f"{bold(STATE.progress.engine)} on {STATE.progress.dbname}")
        STATE.progress.draw()


def advance_progress() -> None:
    """Counts one run of a query on the engine block's progress line."""
    if STATE.progress is not None:
        STATE.progress.done += 1
        STATE.progress.draw()


# execute() poll ticks between two redraws of STATE.progress: about a second.
PROGRESS_EVERY = 20

# --- interactive selection --------------------------------------------------


def _curses_checkbox_menu(stdscr: "curses.window", title: str, items: list[str]) -> list[str]:
    """Checkbox grid menu: arrows/hjkl move, space toggles, 'a' toggles all,
    enter confirms. Starts fully selected, so enter alone means "everything"."""
    import curses

    curses.curs_set(0)
    # Without this, curses paints the whole screen with an explicit black
    # background instead of the terminal's actual one.
    curses.use_default_colors()
    curses.init_pair(1, curses.COLOR_CYAN, -1)                  # checkmarks
    curses.init_pair(2, curses.COLOR_BLACK, curses.COLOR_CYAN)  # cursor row
    CHECK, CURSOR = curses.color_pair(1), curses.color_pair(2)

    selected = set(items)
    cursor = 0
    top, left, col_gap, row_gap = 3, 4, 3, 0

    while True:
        stdscr.erase()
        height, width = stdscr.getmaxyx()
        stdscr.addstr(1, left, title, curses.A_BOLD)

        item_w = max(len(it) for it in items) + 4  # "[x] " prefix
        avail_w = max(width - 2 * left, item_w)
        n_cols = max(1, min(len(items), (avail_w + col_gap) // (item_w + col_gap)))
        n_rows = -(-len(items) // n_cols)  # ceil

        for i, item in enumerate(items):
            row, col = divmod(i, n_cols)
            y = top + row * (1 + row_gap)
            x = left + col * (item_w + col_gap)
            if y >= height - 3:  # leave room for the footer
                break
            checked = item in selected
            mark = "[x]" if checked else "[ ]"
            attr = CURSOR | curses.A_BOLD if i == cursor else (CHECK if checked else curses.A_NORMAL)
            stdscr.addstr(y, x, f"{mark} {item}".ljust(item_w), attr)

        footer_y = min(top + n_rows * (1 + row_gap) + 1, height - 2)
        stdscr.addstr(footer_y, left, f"{len(selected)}/{len(items)} selected", curses.A_DIM)
        stdscr.addstr(footer_y + 1, left,
                       "↑↓←→/hjkl move   space toggle   a all/none   enter confirm",
                       curses.A_DIM)
        stdscr.refresh()

        key = stdscr.getch()
        row, col = divmod(cursor, n_cols)
        if key in (curses.KEY_UP, ord("k")):
            row = (row - 1) % n_rows
        elif key in (curses.KEY_DOWN, ord("j")):
            row = (row + 1) % n_rows
        elif key in (curses.KEY_LEFT, ord("h")):
            col = (col - 1) % n_cols
        elif key in (curses.KEY_RIGHT, ord("l")):
            col = (col + 1) % n_cols
        elif key == ord(" "):
            selected.symmetric_difference_update({items[cursor]})
        elif key == ord("a"):
            selected = set() if len(selected) == len(items) else set(items)
        elif key in (curses.KEY_ENTER, 10, 13):
            return [item for item in items if item in selected]
        cursor = min(row * n_cols + col, len(items) - 1)


def _prompt_checkbox_menu(title: str, items: list[str]) -> list[str]:
    """Plain-text fallback for when a full-screen curses menu isn't available
    (e.g. stdin/stdout isn't a real terminal)."""
    print(f"{title}:")
    for i, item in enumerate(items, 1):
        print(f"  {i}. {item}")
    raw = input("Select (comma-separated numbers, or blank/'all' for everything): ").strip()
    if not raw or raw.lower() == "all":
        return list(items)
    picked = {int(tok) for tok in raw.split(",") if tok.strip()}
    return [item for i, item in enumerate(items, 1) if i in picked]


def interactive_select(title: str, items: list[str]) -> list[str]:
    """Lets the user pick a subset of `items` interactively. Uses a curses
    checkbox menu when both stdin and stdout are real terminals, else falls
    back to a plain numbered prompt."""
    if not items:
        return []
    if sys.stdin.isatty() and sys.stdout.isatty():
        import curses

        try:
            return curses.wrapper(_curses_checkbox_menu, title, items)
        except curses.error:
            pass
    return _prompt_checkbox_menu(title, items)
