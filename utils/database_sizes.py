"""Prints the graphs' sizes in benchmark runs: the counts of databases.csv,
then the size of each database from export.csv (full mode only; unknown
elsewhere). In LaTeX, one table, one column per graph, the covid graphs then
the chromosomes; in CSV, one table, one row per graph, with raw values.
A graph in several runs takes each value (count, or database size) from the
last of them on the command line holding it; graphs of no cluster are left out.

Usage: python utils/database_sizes.py {csv,latex} RUN_DIR...
"""

import argparse
import csv
import io
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Context, Decimal
from pathlib import Path

# the plots' graph clusters, in order (as in plot_results/plot_times.py)
COVID = re.compile(r"covid_(?P<id>\d+)g_k\d+_f\d+")
CHROMOSOMES = {
    "Human": re.compile(r"human_chr(?P<id>\w+)_k\d+_f\d+"),
    "Bread Wheat": re.compile(r"wheat_chr(?P<id>\w+)_k\d+_f\d+"),
    "Barley": re.compile(r"barley_chr(?P<id>\w+)_k\d+_f\d+"),
}

# row label -> its databases.csv column
COUNT_ROWS = {
    "nodes": "nodes",
    "edges": "edges",
    "diameter (lower bound)": "diameter (signed graph)",
    "colourings": "colourings",
    "annotations": "annotations",
    "sequences (total bp)": "sequences (bp)",
}
CSV_SIZE_COLUMN = "csv size (bytes)"
# row label -> the export.csv steps whose size it is
VIZITIG_STEPS = ("copy and decompress vizitig graph", "copy vizitig graph", "build vizitig graph")
VIZITIG_LABEL = r"Original graph (built with Vizitig \cite{DegardinsPapermanMarchet2026Vizitig})"
DATABASE_STEPS = {
    "SQLite, bidirected (used by SQLite)": ("sqlite",),
    "SQLite, signed (used by NetworkX/SQLite)": ("signed graph",),
    "DuckDB": ("duckdb",),
    "DuckPGQ": ("duckpgq",),
    "LadybugDB": ("lbug",),
    "Neo4j": ("neo4j",),
    "Virtuoso": ("virtuoso",),
    "QLever": ("qlever",),
    "Soufflé": ("souffle",),
}
UNKNOWN = "?"
THREE_DIGITS = Context(prec=3, rounding=ROUND_HALF_UP)


@dataclass
class Graph:
    run: Path
    # its databases.csv fields
    counts: dict[str, str] = field(default_factory=dict)
    # export.csv step -> its status and size (bytes)
    steps: dict[str, tuple[str, str]] = field(default_factory=dict)


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def read_run(run: Path) -> dict[str, Graph]:
    """The graphs of databases.csv and export.csv."""
    graphs: dict[str, Graph] = {}
    for row in read_csv(run / "databases.csv"):
        graphs.setdefault(row["database"], Graph(run)).counts.update(row)
    for row in read_csv(run / "export.csv"):
        graphs.setdefault(row["database"], Graph(run)).steps[row["step"]] = (row["status"], row["size (bytes)"])
    return graphs


def latest_runs(runs: list[Path]) -> dict[str, Graph]:
    """Each graph, each of its values from the last run holding it on the command line."""
    found: dict[str, list[Graph]] = {}
    for run in runs:
        for name, graph in read_run(run).items():
            found.setdefault(name, []).append(graph)
    for name, holders in found.items():
        if len(holders) > 1:
            merged = ", ".join(str(g.run) for g in holders)
            print(f"database_sizes: {name} merged from {merged} (each value from the last holding it)",
                  file=sys.stderr)
    outside = [name for name in found if not any(p.fullmatch(name) for p in (COVID, *CHROMOSOMES.values()))]
    if outside:
        print(f"database_sizes: left out, in no cluster: {', '.join(sorted(outside))}", file=sys.stderr)
    return {name: merge(name, holders) for name, holders in found.items()}


def merge(name: str, holders: list[Graph]) -> Graph:
    """The graph, each value from the last of `holders` holding it: a non-empty count, or an export step
    other than SKIPPED (the Vizitig steps counting as one)."""
    graph = Graph(holders[-1].run)
    for holder in holders:
        counts = {column: value for column, value in holder.counts.items() if value}
        steps = {step: value for step, value in holder.steps.items() if value[0] != "SKIPPED"}
        differing = [*(c for c, v in counts.items() if graph.counts.get(c, v) != v),
                     *(s for s, v in steps.items() if graph.steps.get(s, v) != v)]
        if differing:
            print(f"database_sizes: {name}: {holder.run} differs from earlier runs on {', '.join(differing)}"
                  " (its values taken)", file=sys.stderr)
        if any(step in steps for step in VIZITIG_STEPS):
            for step in VIZITIG_STEPS:
                graph.steps.pop(step, None)
        graph.counts.update(counts)
        graph.steps.update(steps)
    return graph


def fmt_count(n: str, sep: str) -> str:
    return f"{int(n):,}".replace(",", sep) if n else UNKNOWN


def fmt_prefixed(n: str, units: tuple[str, ...], space: str) -> str:
    """`n` in the largest of `units` (each 1000 times the previous) below 1000, 3 significant digits."""
    if not n:
        return UNKNOWN
    value = Decimal(n)
    for i, unit in enumerate(units):
        rounded = THREE_DIGITS.plus(value)
        if i == len(units) - 1 or rounded < 1000:
            number = n if i == 0 else f"{rounded.quantize(Decimal(1).scaleb(rounded.adjusted() - 2)):f}"
            return f"{number}{space}{unit}" if unit else number
        value /= 1000
    raise AssertionError


def fmt_gb(n: str) -> str:
    """Bytes in GB, 3 significant digits but at most 3 decimals."""
    if not n:
        return UNKNOWN
    value = Decimal(n) / 10**9
    exponent = max(THREE_DIGITS.plus(value).adjusted() - 2, -3)
    return f"{value.quantize(Decimal(1).scaleb(exponent), rounding=ROUND_HALF_UP):f}"


def step_size(graph: Graph, steps: tuple[str, ...], fmt: Callable[[str], str] = fmt_gb) -> str:
    """The size made by the first of `steps` the graph has, or its status if it failed."""
    for step in steps:
        if step in graph.steps:
            status, size = graph.steps[step]
            return fmt(size) if status == "ok" else status
    return fmt("")


@dataclass
class Column:
    # (cluster, then genomes for covid and nodes for chromosomes), as in the plots
    key: tuple[int, int, str]
    # 'SARS-CoV-2', or the species of a chromosome
    cluster: str
    # the chromosome, None for covid
    chromosome: str | None
    graph: Graph


def columns(graphs: dict[str, Graph], escape: Callable[[str], str]) -> tuple[list[Column], list[Column]]:
    """The covid graphs and the chromosomes, each in the plots' order."""
    covid, chromosomes = [], []
    for name, graph in graphs.items():
        if match := COVID.fullmatch(name):
            covid.append(Column((0, int(match["id"]), name), "SARS-CoV-2", None, graph))
            continue
        for i, (cluster, pattern) in enumerate(CHROMOSOMES.items()):
            if match := pattern.fullmatch(name):
                nodes = graph.counts.get("nodes", "")
                chromosome = escape(re.sub(r"^0+(?=\d)", "", match["id"]))
                chromosomes.append(Column((i, int(nodes) if nodes else sys.maxsize, name), cluster, chromosome, graph))
                break
    return sorted(covid, key=lambda c: c.key), sorted(chromosomes, key=lambda c: c.key)


def genomes(column: Column, sep: str) -> str:
    return fmt_count(column.graph.counts.get("genomes", ""), sep)


def rows(columns: list[Column], space: str) -> list[list[str]]:
    """The rows, each a label then one cell per graph: counts, then sizes under a heading row."""
    cols = [c.graph for c in columns]
    counts = [[label, *(fmt_prefixed(g.counts.get(column, ""), ("", "k", "M", "G", "T"), space) for g in cols)]
              for label, column in COUNT_ROWS.items()]
    sizes = [[VIZITIG_LABEL, *(step_size(g, VIZITIG_STEPS) for g in cols)],
             ["CSV size", *(fmt_gb(g.counts.get(CSV_SIZE_COLUMN, "")) for g in cols)],
             *([label, *(step_size(g, steps) for g in cols)] for label, steps in DATABASE_STEPS.items())]
    blank = [""] * len(cols)
    return [["Counts", *blank], *counts, ["Sizes (in GB)", *blank], *sizes]


def csv_table(graphs: dict[str, Graph]) -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["graph", "genomes", *COUNT_ROWS, "Vizitig (bytes)", "CSV size (bytes)",
                     *(f"{label} (bytes)" for label in DATABASE_STEPS)])
    for c in (c for cols in columns(graphs, lambda s: s) for c in cols):
        g = c.graph
        writer.writerow([c.key[2], g.counts.get("genomes", ""), *(g.counts.get(col, "") for col in COUNT_ROWS.values()),
                         step_size(g, VIZITIG_STEPS, str), g.counts.get(CSV_SIZE_COLUMN, ""),
                         *(step_size(g, steps, str) for steps in DATABASE_STEPS.values())])
    return out.getvalue()


def latex_escape(text: str) -> str:
    return re.sub(r"([_&%#$])", r"\\\1", text)


def latex_label(label: str) -> str:
    """`label` with its final parenthesised part in \\footnotesize."""
    return re.sub(r" (\(.*\))$", r" {\\footnotesize \1}", label)


def latex_header(cols: list[Column]) -> list[str]:
    """Each cluster's title over its columns, then each column's genome count (covid) or chromosome."""
    groups: list[tuple[str, int]] = []
    for c in cols:
        title = "SARS-CoV-2, number of genomes" if c.chromosome is None else f"{c.cluster}, {genomes(c, r'\,')} gnm"
        if groups and groups[-1][0] == title:
            groups[-1] = (title, groups[-1][1] + 1)
        else:
            groups.append((title, 1))
    titles, rules, first = [], [], 2
    for title, width in groups:
        titles.append(rf"\multicolumn{{{width}}}{{c}}{{{title}}}")
        rules.append(rf"\cmidrule(lr){{{first}-{first + width - 1}}}")
        first += width
    subtitles = [genomes(c, r'\,') if c.chromosome is None else f'chr {c.chromosome}' for c in cols]
    return [" & ".join(["", *titles]) + r" \\", " ".join(rules), " & ".join(["", *subtitles]) + r" \\"]


def latex_table(graphs: dict[str, Graph]) -> str:
    covid, chromosomes = columns(graphs, latex_escape)
    cols = covid + chromosomes
    if not cols:
        return ""
    lines = [r"\begin{tabular}{@{}l" + "r" * len(cols) + "@{}}", r"\toprule",
             *latex_header(cols), r"\midrule"]
    for j, row in enumerate(rows(cols, r"\,")):
        if j == len(COUNT_ROWS) + 1:
            lines.append(r"\midrule")
        label, *cells = (latex_escape(cell) for cell in row)
        lines.append(" & ".join([latex_label(label), *cells]) + r" \\")
    lines.extend([r"\bottomrule", r"\end{tabular}%"])
    return "".join(f"{line}\n" for line in lines)


def write_tables(runs: list[Path], out_dir: Path) -> None:
    """Writes database_sizes.csv and database_sizes.tex into out_dir."""
    graphs = latest_runs(runs)
    if not graphs:
        print("database_sizes: no graph in databases.csv or export.csv of the runs, so the tables are empty",
              file=sys.stderr)
    (out_dir / "database_sizes.csv").write_text(csv_table(graphs), encoding="utf-8")
    (out_dir / "database_sizes.tex").write_text(latex_table(graphs), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("format", choices=["csv", "latex"])
    parser.add_argument("runs", nargs="+", type=Path, metavar="RUN_DIR")
    args = parser.parse_args()
    missing = [str(r) for r in args.runs if not r.is_dir()]
    if missing:
        sys.exit(f"database_sizes: not a directory: {', '.join(missing)}")
    graphs = latest_runs(args.runs)
    if not graphs:
        sys.exit("database_sizes: no graph in databases.csv or export.csv of the given runs")
    print((csv_table if args.format == "csv" else latex_table)(graphs), end="")


if __name__ == "__main__":
    main()
