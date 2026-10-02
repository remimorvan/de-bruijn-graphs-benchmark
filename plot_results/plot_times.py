#!/usr/bin/env python3
"""Plots the query times of benchmark runs, one PDF per query class (see .agents/plots.md)."""

import argparse
import csv
import math
import re
import statistics
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib import font_manager, patheffects
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.lines import Line2D

HERE = Path(__file__).resolve().parent

# the paper's \textwidth, in inches
TEXT_WIDTH = 506.30 / 72.27

INK, INK2, MUTED = "#0b0b0b", "#52514e", "#6f6e69"
GRID, AXIS, BAND = "#e1e0d9", "#c3c2b7", "#f3f2ee"
BLUE, PINK, ORANGE = "#2196F3", "#E91E63", "#F59200"

ENGINES = ["sqlite3", "duckdb", "kuzu", "lbug", "neo4j", "networkdisk_signed", "networkdisk_signed_ram"]
ENGINE_NAMES = {
    "sqlite3": "SQLite", "duckdb": "DuckDB", "kuzu": "Kùzu", "lbug": "LadybugDB", "neo4j": "Neo4j",
    "networkdisk_signed": "NetworkDisk", "networkdisk_signed_ram": "NetworkDisk (RAM)",
}
# engine -> (colour, marker, filled): one paper colour per family
ENGINE_STYLE = {
    "sqlite3": (BLUE, "o", True), "duckdb": (BLUE, "o", False),
    "kuzu": (PINK, "^", True), "lbug": (PINK, "^", False), "neo4j": (PINK, "D", True),
    "networkdisk_signed": (ORANGE, "s", True), "networkdisk_signed_ram": (ORANGE, "s", False),
}
# engine -> offset within its database's slot, wider between families
OFFSET = dict(zip(ENGINES, [-0.30, -0.22, -0.09, 0.0, 0.09, 0.22, 0.30]))

CLUSTERS = ["covid", "human", "wheat"]
CLUSTER_NAMES = {"covid": "SARS-CoV-2", "human": "Human", "wheat": "Bread wheat"}
GRAPH_NAME = re.compile(r"(?P<data>.+)_k(?P<k>\d+)_f(?P<f>\d+)")
DATA_NAME = {
    "covid": re.compile(r"covid_(?P<id>\d+)g"),
    "human": re.compile(r"human_chr(?P<id>\w+)"),
    "wheat": re.compile(r"wheat_chr(?P<id>\w+)"),
}

FAILURES = {"TIMEOUT": "timeout", "DISKFULL": "disk full", "OOM": "out of memory"}
NOT_PLOTTED = ("ERROR", "SKIPPED")
PLOT_HEIGHT, BAND_HEIGHT, BAND_GAP = 1.6, 0.11, 0.06
# fewest repetitions of a query whose quartiles are drawn, as in benchmark.py
QUARTILES_FROM = 5
DACHSHUND = HERE / "dachshund.png"
# the paper's label halo, `\contourlength{.9pt}`, on each side of the stroke
HALO = [patheffects.withStroke(linewidth=1.8, foreground="white")]


@dataclass(frozen=True)
class Timing:
    """The median time of a query's repetitions, and its quartiles from QUARTILES_FROM of them, in seconds."""
    median: float
    q1: float | None = None
    q3: float | None = None


Result = Timing | str
Key = tuple[str, str, str]


@dataclass(frozen=True)
class Sizes:
    nodes: int | None
    genomes: int | None
    colourings: int | None
    annotations: int | None
    bases: int | None
    csv_bytes: int | None


SIZE_COLUMNS = {
    "nodes": "nodes", "genomes": "genomes", "colourings": "colourings", "annotations": "annotations",
    "bases": "sequences (bp)", "csv_bytes": "csv size (bytes)",
}


@dataclass(frozen=True)
class Database:
    name: str
    cluster: str
    label: str
    order: int | None
    sizes: Sizes
    k: int
    f: int


@dataclass
class Data:
    results: dict[Key, Result]
    databases: dict[str, Database]
    timeout_s: float


def note(message: str) -> None:
    print(f"plot_times: {message}", file=sys.stderr)


def listing(items: list[str], limit: int = 12) -> str:
    shown = [f"  {item}" for item in items[:limit]]
    if len(items) > limit:
        shown.append(f"  … and {len(items) - limit} more")
    return "\n".join(shown)


def read_timeout_s(run: Path) -> float:
    log = run / "environment.log"
    match = re.search(r"^timeout\s+(\d+) ms$", log.read_text(), re.MULTILINE) if log.exists() else None
    if match is None:
        sys.exit(f"plot_times: no timeout found in {log}")
    return int(match[1]) / 1000


def read_sizes(run: Path) -> dict[str, Sizes]:
    path = run / "databases.csv"
    if not path.exists():
        sys.exit(f"plot_times: {run} has no databases.csv (the run predates it), so its graphs' sizes are unknown")
    sizes = {}
    with path.open(newline="") as f:
        reader = csv.DictReader(f)
        missing = [c for c in SIZE_COLUMNS.values() if c not in (reader.fieldnames or [])]
        if missing:
            sys.exit(f"plot_times: {path} lacks the columns {', '.join(missing)} (written by an older benchmark.py)")
        for row in reader:
            sizes[row["database"]] = Sizes(*(int(row[c]) if row[c] else None for c in SIZE_COLUMNS.values()))
    return sizes


def parse_database(name: str, sizes: Sizes) -> Database | None:
    graph = GRAPH_NAME.fullmatch(name)
    if graph is None:
        return None
    k, f = int(graph["k"]), int(graph["f"])
    for cluster, pattern in DATA_NAME.items():
        data = pattern.fullmatch(graph["data"])
        if data is None:
            continue
        if cluster == "covid":
            n = int(data["id"])
            return Database(name, cluster, fmt_count(n), n, sizes, k, f)
        label = f"chr {data['id']}"
        return Database(name, cluster, label, sizes.nodes, sizes, k, f)
    return None


def confirm_duplicates(duplicates: dict[Key, list[Path]]) -> None:
    lines = [f"{c} on {db} with {e}: {', '.join(str(r) for r in runs)}"
             for (db, e, c), runs in sorted(duplicates.items())]
    note(f"WARNING: {len(lines)} experiment(s) appear in more than one run:\n{listing(lines)}\n"
         "Each takes its value (a time or a status) from the last of its runs on the command line; "
         "the values from the other runs are ignored.")
    if not sys.stdin.isatty():
        sys.exit("plot_times: stopping, as there is no terminal to confirm on")
    try:
        answer = input("Continue? [y/N] ")
    except (EOFError, KeyboardInterrupt):
        print(file=sys.stderr)
        answer = ""
    if answer.strip().lower() not in ("y", "yes"):
        sys.exit("plot_times: stopped")


def load(runs: list[Path]) -> Data:
    results: dict[Key, Result] = {}
    seen: dict[Key, list[Path]] = {}
    sizes: dict[str, Sizes] = {}
    size_runs: dict[str, Path] = {}
    timeouts = []
    with_parameters, unknown_engines, not_plotted, below_1ms = set(), set(), [], 0
    for run in runs:
        if not run.is_dir():
            sys.exit(f"plot_times: {run} {'is not a directory' if run.exists() else 'does not exist'}")
        if not (run / "time.csv").exists():
            sys.exit(f"plot_times: {run} has no time.csv")
        timeouts.append(read_timeout_s(run))
        for name, size in read_sizes(run).items():
            if name in sizes and sizes[name] != size:
                sys.exit(f"plot_times: {name} has different sizes in {size_runs[name]} ({sizes[name]}) "
                         f"and in {run} ({size})")
            sizes[name], size_runs[name] = size, run
        repetitions: dict[Key, list[str]] = {}
        with (run / "time.csv").open(newline="") as f:
            for row in csv.DictReader(f):
                db, engine, cls, value = row["database"], row["engine"], row["query class"], row["time (in ms)"]
                if row["query"] != cls:
                    with_parameters.add(cls)
                    continue
                if engine not in ENGINES:
                    unknown_engines.add(engine)
                    continue
                repetitions.setdefault((db, engine, cls), []).append(value)
        for key, values in repetitions.items():
            db, engine, cls = key
            seen.setdefault(key, []).append(run)
            failure = next((v for v in values if v in NOT_PLOTTED or v in FAILURES), None)
            if failure in NOT_PLOTTED:
                not_plotted.append(f"{cls} on {db} with {engine}: {failure} ({run})")
                results.pop(key, None)
            elif failure is not None:
                results[key] = failure
            else:
                ms = [int(v) for v in values]
                below_1ms += ms.count(0)
                seconds = [max(t, 1) / 1000 for t in ms]
                quartiles = (statistics.quantiles(seconds, n=4, method="inclusive")
                             if len(seconds) >= QUARTILES_FROM else None)
                results[key] = Timing(statistics.median(seconds), *((quartiles[0], quartiles[2]) if quartiles else ()))
    duplicates = {key: rs for key, rs in seen.items() if len(rs) > 1}
    if duplicates:
        confirm_duplicates(duplicates)
    if with_parameters:
        note(f"classes with parameters are not plotted: {', '.join(sorted(with_parameters))}")
    if unknown_engines:
        note(f"unknown engines, not plotted: {', '.join(sorted(unknown_engines))}")
    if not_plotted:
        note(f"{len(not_plotted)} experiment(s) without a time are not plotted:\n{listing(not_plotted)}")
    if below_1ms:
        note(f"{below_1ms} time(s) of 0 ms are plotted at 1 ms, the resolution of time.csv")
    if len(set(timeouts)) > 1:
        note(f"the runs have different timeouts ({', '.join(f'{t:g} s' for t in sorted(set(timeouts)))}); "
             "the time axis goes up to the largest")

    databases, outside, unknown = {}, [], []
    for name in sorted({db for db, _, _ in results}):
        size = sizes.get(name, Sizes(None, None, None, None, None, None))
        parsed = parse_database(name, size)
        if parsed is None:
            outside.append(name)
            continue
        databases[name] = parsed
        if None in vars(size).values():
            unknown.append(name)
    if outside:
        note(f"graphs outside the clusters, not plotted: {', '.join(outside)}")
    if unknown:
        note(f"graphs of partly or wholly unknown size, shown with '?': {', '.join(unknown)}")
    for cluster in CLUSTERS:
        names = sorted(d.name for d in databases.values() if d.cluster == cluster)
        if len({(databases[n].k, databases[n].f) for n in names}) > 1:
            sys.exit(f"plot_times: the {cluster} graphs mix values of k or f: {', '.join(names)}")
    return Data({k: v for k, v in results.items() if k[0] in databases}, databases, max(timeouts))


def setup_style(halo: bool) -> None:
    try:
        found = subprocess.run(["kpsewhich", "LinLibertine_R.otf"], capture_output=True, text=True).stdout.strip()
    except OSError:
        found = ""
    if not found:
        sys.exit("plot_times: kpsewhich cannot find LinLibertine_R.otf (TeX Live's libertine package)")
    fonts = Path(found).parent
    for name in ("LinLibertine_R.otf", "LinLibertine_RI.otf", "LinLibertine_RB.otf"):
        font_manager.fontManager.addfont(str(fonts / name))
    plt.rcParams.update({
        "font.family": "Linux Libertine O",
        "mathtext.fontset": "custom", "mathtext.rm": "Linux Libertine O",
        "font.size": 8, "axes.labelsize": 8, "axes.titlesize": 8, "legend.fontsize": 7,
        "xtick.labelsize": 7, "ytick.labelsize": 7,
        "text.color": INK, "axes.labelcolor": INK2, "xtick.color": MUTED, "ytick.color": MUTED,
        "xtick.labelcolor": INK2, "ytick.labelcolor": INK2,
        "axes.edgecolor": AXIS, "axes.linewidth": 0.6, "xtick.major.width": 0.6, "ytick.major.width": 0.6,
        "axes.spines.top": False, "axes.spines.right": False,
        "legend.frameon": False, "pdf.fonttype": 42,
        "path.effects": HALO if halo else [],
    })


def sig2(x: float) -> str:
    return f"{float(f'{x:.2g}'):,g}"


def fmt_time(t: float) -> str:
    return f"{sig2(t)} s" if t >= 1 else f"{sig2(t * 1000)} ms"


def fmt_count(n: int) -> str:
    for scale, prefix in ((1e9, "G"), (1e6, "M"), (1e3, "k")):
        if n >= scale:
            return f"{sig2(n / scale)} {prefix}"
    return str(n)


def fmt_bytes(n: int) -> str:
    return f"{fmt_count(n)}B" if n >= 1e3 else f"{n} B"


def fmt_size(fmt: Callable[[int], str], n: int | None) -> str:
    return "?" if n is None else fmt(n)


SIZE_ROWS: list[tuple[str, Callable[[Sizes], str], str]] = [
    ("nodes", lambda s: fmt_size(fmt_count, s.nodes), MUTED),
    ("colourings", lambda s: fmt_size(fmt_count, s.colourings), MUTED),
    ("annotations", lambda s: fmt_size(fmt_count, s.annotations), MUTED),
    ("sequences (total bp)", lambda s: fmt_size(fmt_count, s.bases), MUTED),
    ("total CSV size", lambda s: fmt_size(fmt_bytes, s.csv_bytes), INK),
]


def describe(cluster: str, dbs: list[Database]) -> str:
    if cluster == "covid":
        return "by number of genomes"
    genomes = {d.sizes.genomes for d in dbs}
    if len(genomes) == 1 and None not in genomes:
        return f"by chromosome, {genomes.pop()} genomes each"
    return "by chromosome"


@dataclass
class TimeScale:
    lo: float
    hi: float
    bands: dict[str, tuple[float, float]]
    top: float

    def position(self, r: Result) -> float:
        if isinstance(r, Timing):
            return r.median
        a, b = self.bands[r]
        return math.sqrt(a * b)


def time_scale(values: list[Result], timeout_s: float) -> TimeScale:
    measured = [v.median if v.q1 is None else v.q1 for v in values if isinstance(v, Timing)]
    hi = timeout_s
    lo = 10 ** math.floor(math.log10(min(measured) / 1.5)) if measured else hi / 1000
    decades_per_inch = math.log10(hi / lo) / (PLOT_HEIGHT - BAND_GAP - len(FAILURES) * BAND_HEIGHT)
    band_factor = 10 ** (decades_per_inch * BAND_HEIGHT)
    bands, start = {}, hi * 10 ** (decades_per_inch * BAND_GAP)
    for f in FAILURES:
        bands[f] = (start, start * band_factor)
        start *= band_factor
    return TimeScale(lo, hi, bands, start)


def band_label(failure: str, timeout_s: float) -> str:
    return f"{FAILURES[failure]} ({sig2(timeout_s / 60)} min)" if failure == "TIMEOUT" else FAILURES[failure]


def draw_time_axis(ax: Axes, scale: TimeScale, label: str, band_alpha: float | None) -> None:
    ks = range(math.floor(math.log10(scale.lo)), math.floor(math.log10(scale.hi)) + 1)
    decades = [10.0**k for k in ks if scale.lo <= 10.0**k <= scale.hi]
    halves = [10.0 ** (k + 0.5) for k in ks if scale.lo <= 10.0 ** (k + 0.5) <= scale.hi]
    ax.set_yscale("log")
    ax.set_ylim(scale.lo, scale.top)
    ax.set_yticks(decades + [math.sqrt(a * b) for a, b in scale.bands.values()],
                  [fmt_time(v) for v in decades] + [band_label(f, scale.hi) for f in scale.bands])
    ax.set_ylabel(label)
    ax.minorticks_off()
    ax.grid(False)
    for v in decades + halves:
        ax.axhline(v, color=GRID, lw=0.5, zorder=0, path_effects=[])
    for a, b in scale.bands.values():
        ax.axhspan(a, b, color=BAND, alpha=band_alpha, lw=0, zorder=0, path_effects=[])
    for _, b in list(scale.bands.values())[:-1]:
        ax.axhline(b, color="white", lw=1.0, zorder=0.5, path_effects=[])


def dot(ax: Axes, engine: str, x: float, y: float) -> None:
    colour, marker, filled = ENGINE_STYLE[engine]
    ax.plot([x], [y], ls="none", marker=marker, ms=3.1, mfc=colour if filled else "white", mec=colour, mew=0.9,
            zorder=3, clip_on=False)


def quartile_bar(ax: Axes, engine: str, x: float, timing: Timing) -> None:
    if timing.q1 is None or timing.q3 is None:
        return
    ax.plot([x, x], [timing.q1, timing.q3], color=ENGINE_STYLE[engine][0], lw=0.7, solid_capstyle="butt",
            zorder=2.5, clip_on=False)


def engine_handle(engine: str) -> Line2D:
    colour, marker, filled = ENGINE_STYLE[engine]
    return Line2D([], [], ls="none", marker=marker, ms=3.6, mfc=colour if filled else "white", mec=colour, mew=0.9,
                  label=ENGINE_NAMES[engine])


def by_cluster(dbs: list[Database]) -> dict[str, list[Database]]:
    groups = {c: sorted((d for d in dbs if d.cluster == c), key=lambda d: (d.order is None, d.order or 0, d.name))
              for c in CLUSTERS}
    return {c: g for c, g in groups.items() if g}


def place(fig: Figure, left: float, right: float, top: float, bottom: float, plot_height: float) -> None:
    height, width = top + plot_height + bottom, fig.get_figwidth()
    fig.set_figheight(height)
    fig.subplots_adjust(left=left / width, right=1 - right / width, top=1 - top / height, bottom=bottom / height)


def fit(fig: Figure, axes: list[Axes], left: float, right: float, top: float, bottom: float,
        plot_height: float, pad: float = 0.03) -> None:
    """Places the axes, growing the left and bottom margins to fit their labels."""
    place(fig, left, right, top, bottom, plot_height)
    fig.canvas.draw()
    boxes = [ax.get_tightbbox() for ax in axes]
    x0 = min(b.x0 for b in boxes if b is not None) / fig.dpi
    y0 = min(b.y0 for b in boxes if b is not None) / fig.dpi
    place(fig, left - x0 + pad, right, top, bottom - y0 + pad, plot_height)


def draw_background(fig: Figure, image: np.ndarray) -> None:
    """Draws `image` behind the axes, as wide as the figure and centred vertically."""
    height = fig.get_figwidth() * image.shape[0] / image.shape[1] / fig.get_figheight()
    ax = fig.add_axes((0, (1 - height) / 2, 1, height), zorder=-1)
    ax.imshow(image, aspect="auto", interpolation="none")
    ax.set_axis_off()
    for a in fig.axes:
        a.patch.set_visible(False)


def figure(times: dict[tuple[str, str], Result], dbs: list[Database], timeout_s: float,
           background: np.ndarray | None) -> Figure:
    scale = time_scale(list(times.values()), timeout_s)
    groups = by_cluster(dbs)
    fig, grid = plt.subplots(1, len(groups), figsize=(TEXT_WIDTH, 2.5), sharey=True, squeeze=False,
                             gridspec_kw={"width_ratios": [len(g) + 0.2 for g in groups.values()], "wspace": 0.05})
    axes = list(grid[0])
    for i, (ax, (cluster, group)) in enumerate(zip(axes, groups.items())):
        draw_time_axis(ax, scale, "query time" if i == 0 else "", None if background is None else 0.7)
        for x, d in enumerate(group):
            for engine in ENGINES:
                if (d.name, engine) in times:
                    result = times[(d.name, engine)]
                    if isinstance(result, Timing):
                        quartile_bar(ax, engine, x + OFFSET[engine], result)
                    dot(ax, engine, x + OFFSET[engine], scale.position(result))
        ax.set_xticks([])
        ax.set_xlim(-0.55, len(group) - 0.45)
        below = ax.get_xaxis_transform()
        for x, d in enumerate(group):
            ax.annotate(d.label, (x, 1), xycoords=below, xytext=(0, 3), textcoords="offset points",
                        ha="center", va="bottom", fontsize=7, color=INK2)
            for j, (_, value, colour) in enumerate(SIZE_ROWS):
                ax.annotate(value(d.sizes), (x, 0), xycoords=below, xytext=(0, -10 - 8 * j),
                            textcoords="offset points", ha="center", va="top", fontsize=6, color=colour)
        if i == 0:
            for j, (header, _, colour) in enumerate(SIZE_ROWS):
                ax.annotate(header, (0, 0), xycoords="axes fraction", xytext=(-4, -10 - 8 * j),
                            textcoords="offset points", ha="right", va="top", fontsize=6, color=colour)
        else:
            ax.tick_params(axis="y", length=0)
        ax.set_title(CLUSTER_NAMES[cluster], loc="left", color=INK, pad=24)
        ax.annotate(describe(cluster, group), (0, 1), xycoords="axes fraction", xytext=(0, 15),
                    textcoords="offset points", fontsize=6.5, color=MUTED, va="bottom")
    present = [e for e in ENGINES if any(k[1] == e for k in times)]
    fig.legend(handles=[engine_handle(e) for e in present], loc="upper center", ncol=len(present),
               bbox_to_anchor=(0.5, 1.0), columnspacing=1.6, handletextpad=0.3)
    fit(fig, axes, left=0.6, right=0.03, top=0.7, bottom=0.3, plot_height=PLOT_HEIGHT)
    if background is not None:
        draw_background(fig, background)
    return fig


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="plot_times.sh",
        description="Plots the query times of benchmark runs: one PDF and one PNG per query class, "
                    "<class>.pdf and <class>.png, as wide as the paper's text.")
    parser.add_argument("runs", nargs="+", type=Path, metavar="RUN_DIR")
    parser.add_argument("-o", "--out", type=Path, default=HERE / "out", metavar="OUT_DIR",
                        help="where to write the PDFs and PNGs (default: %(default)s)")
    parser.add_argument("--dachshund", action="store_true",
                        help=f"draw {DACHSHUND.name} behind the plots, and a white halo around everything on it")
    args = parser.parse_args()
    data = load(args.runs)
    background = plt.imread(DACHSHUND) if args.dachshund else None
    setup_style(halo=args.dachshund)
    args.out.mkdir(parents=True, exist_ok=True)
    for cls in sorted({c for _, _, c in data.results}):
        times = {(db, e): v for (db, e, c), v in data.results.items() if c == cls}
        dbs = [data.databases[name] for name in sorted({db for db, _ in times})]
        fig = figure(times, dbs, data.timeout_s, background)
        pdf, png = args.out / f"{cls}.pdf", args.out / f"{cls}.png"
        fig.savefig(pdf, metadata={"CreationDate": None})
        fig.savefig(png, dpi=300)
        plt.close(fig)
        print(pdf)
        print(png)


if __name__ == "__main__":
    main()
