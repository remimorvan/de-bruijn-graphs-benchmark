"""Prints each engine's slowness in benchmark runs: Q1, median and Q3 of its
time / the optimal time, over all graphs, queries and parameter instances
(merge), or separately over reachability and over bubbles (split). The
optimal time of an instance is the least time an engine finished it in, the
NetworkX engines and a compiled engine's execution time alone left out;
instances none of the others finished are left out. Failures rank above every
ratio; a quartile on a failure is all the engine's failure kinds (in its
group). A compiled engine (Soufflé) also gets a row for its execution times
alone. An instance in several runs is taken from the last of them on the
command line. In LaTeX, one line per engine (2 significant digits); in CSV,
raw ratios and each failure kind's count.

Usage: python utils/slowness.py {csv,latex} {merge,split} RUN_DIR...
"""

import argparse
import csv
import io
import math
import statistics
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

ENGINES_FILE = Path(__file__).resolve().parent.parent / "plot_results" / "engines.toml"
# as plot_times.py: a query `<class><suffix>[…]` of `engine` is the variant's engine on `<class>[…]`
VARIANTS = {("neo4j", "_gds"): "neo4j_gds", ("neo4j", "_all"): "neo4j"}
# failure kinds, in the order they are printed
FAILURES = ("TIMEOUT", "OOM", "EXPORT_TIMEOUT", "EXPORT_OOM", "NOEXPORT", "DISKFULL", "ERROR",
            "NOT_IMPLEMENTED", "NOT_EXPRESSIBLE")
# time.csv value -> its failure kind
RENAMED = {"MEMLIMIT": "OOM"}
# time.csv value of a query not run, its export having failed (blank repetition) -> its failure kind
EXPORT_FAILURES = {"TIMEOUT": "EXPORT_TIMEOUT", "OOM": "EXPORT_OOM", "MEMLIMIT": "EXPORT_OOM"}
# time.csv values of a query with no file for the engine, also with a blank repetition
NOT_RUN = ("NOT_IMPLEMENTED", "NOT_EXPRESSIBLE")
IGNORED = ("SKIPPED",)
QUARTILES = (0.25, 0.5, 0.75)
# split mode: each group of query classes, in column order
GROUPS = {"reachability": ("reachability_between_annotations",),
          "bubbles": ("simple_bubbles", "bicoloured_bubbles")}
# engines whose times are not candidates for the optimal time
NOT_OPTIMAL = ("nx_sqlite_signed", "nx_sqlite_signed_ram")
# the row of a compiled engine's execution times alone
EXECUTION = "{} (execution)"

# (graph, query class, query) of a time.csv row, the query with its parameters
Instance = tuple[str, str, str]
# a time in ms, or a failure kind
Value = float | str


def series(engine: str, cls: str, query: str) -> tuple[str, str]:
    for (variant_of, suffix), variant in VARIANTS.items():
        name = cls + suffix
        if engine == variant_of and (query == name or query.startswith(name + "[")):
            return variant, cls + query[len(name):]
    return engine, query


def failure_of(value: str, repetition: str) -> str | None:
    """The failure kind of a time.csv value, None for a time."""
    if value.isdigit():
        return None
    if repetition == "" and value not in NOT_RUN:
        return EXPORT_FAILURES.get(value, "NOEXPORT")
    return RENAMED.get(value, value)


@dataclass
class Repetitions:
    # each repetition's total, and its execution time for a compiled engine ("" for none)
    totals: list[str] = field(default_factory=list)
    executions: list[str] = field(default_factory=list)
    blank: bool = False


def value_of(values: list[str], blank: bool) -> Value:
    """The median of `values` in ms, or the failure of the first one that is not a time."""
    for v in values:
        if (failure := failure_of(v, "" if blank else "1")) is not None:
            return failure
    return statistics.median(float(v) for v in values)


def read_runs(runs: list[Path]) -> dict[str, dict[Instance, Value]]:
    """Each engine (and execution row of a compiled one) -> each instance -> its value, the last run holding
    it winning."""
    found: dict[tuple[str, Instance], Repetitions] = {}
    for run in runs:
        in_run: dict[tuple[str, Instance], Repetitions] = {}
        with (run / "time.csv").open(newline="") as f:
            for row in csv.DictReader(f):
                if row["time (in ms)"] in IGNORED:
                    continue
                engine, query = series(row["engine"], row["query class"], row["query"])
                reps = in_run.setdefault((engine, (row["database"], row["query class"], query)), Repetitions())
                reps.totals.append(row["time (in ms)"])
                reps.executions.append(row.get("execution time (in ms)") or "")
                reps.blank |= row.get("repetition") == ""
        found.update(in_run)
    compiled = {engine for (engine, _), reps in found.items() if any(reps.executions)}
    values: dict[str, dict[Instance, Value]] = {}
    no_execution: dict[str, int] = {}
    for (engine, instance), reps in found.items():
        total = values.setdefault(engine, {})[instance] = value_of(reps.totals, reps.blank)
        if engine in compiled:
            if isinstance(total, str) or all(reps.executions):
                values.setdefault(EXECUTION.format(engine), {})[instance] = (
                    total if isinstance(total, str) else value_of(reps.executions, reps.blank))
            else:
                no_execution[engine] = no_execution.get(engine, 0) + 1
    for engine, n in no_execution.items():
        print(f"slowness: {n} instances of {engine} (all query classes) finished with no execution time, left "
              "out of its execution row", file=sys.stderr)
    return values


def optimal(values: dict[str, dict[Instance, Value]]) -> dict[Instance, float]:
    """Each instance an engine finished -> the least time it was finished in, NOT_OPTIMAL engines and
    execution rows left out (so an instance only they finished has none)."""
    best: dict[Instance, float] = {}
    for engine, by_instance in values.items():
        if engine in NOT_OPTIMAL or engine.endswith(EXECUTION.format("")):
            continue
        for instance, v in by_instance.items():
            if not isinstance(v, str):
                best[instance] = min(best.get(instance, math.inf), max(v, 1.0))
    return best


def ratios(by_instance: dict[Instance, Value], best: dict[Instance, float]) -> list[Value]:
    """time / optimal time of each instance with an optimal time, failures as they are."""
    return [v if isinstance(v, str) else max(v, 1.0) / best[i] for i, v in by_instance.items() if i in best]


def failure_rank(kind: str) -> int:
    return FAILURES.index(kind) if kind in FAILURES else len(FAILURES)


def sort_key(v: Value) -> tuple[int, float]:
    return (1, 0.0) if isinstance(v, str) else (0, v)


def quartiles(values: list[Value]) -> list[Value]:
    """Q1, median, Q3 (inclusive method); on a failure, all failure kinds of `values` joined by '/'."""
    values = sorted(values, key=sort_key)
    kinds = sorted({v for v in values if isinstance(v, str)}, key=failure_rank)
    out: list[Value] = []
    for p in QUARTILES:
        h = (len(values) - 1) * p
        lo, hi = math.floor(h), math.ceil(h)
        a, b = values[lo], values[hi]
        if isinstance(a, str) or isinstance(b, str):
            out.append("/".join(kinds))
        else:
            out.append(a + (h - lo) * (b - a))
    return out


def engine_names(present: set[str]) -> list[tuple[str, str]]:
    """(row, its name) of each engine of engines.toml with values, in its order, each compiled engine
    followed by its execution row."""
    doc = tomllib.loads(ENGINES_FILE.read_text())
    rows = []
    for key, table in doc.items():
        if not isinstance(table, dict) or key == "categories" or key not in present:
            continue
        execution = EXECUTION.format(key)
        if execution in present:
            rows += [(key, f"{table['name']} (compilation & execution)"),
                     (execution, EXECUTION.format(table["name"]))]
        else:
            rows.append((key, table["name"]))
    return rows


def two_digits(x: float) -> str:
    """`x` to 2 significant digits, without exponent, thousands separated by a thin space."""
    rounded = float(f"{x:.2g}")
    digits = 1 - math.floor(math.log10(rounded))
    text = f"{rounded:,.{max(digits, 0)}f}" if digits > 0 else f"{int(rounded):,}"
    return text.replace(",", r"\,")


# an engine's number of instances, quartiles and count of each failure kind in a group; None for no instance
Stats = tuple[int, list[Value], dict[str, int]] | None


def stats(rs: list[Value]) -> Stats:
    if not rs:
        return None
    counts: dict[str, int] = {}
    for v in rs:
        if isinstance(v, str):
            counts[v] = counts.get(v, 0) + 1
    return len(rs), quartiles(rs), dict(sorted(counts.items(), key=lambda kc: failure_rank(kc[0])))


def table(runs: list[Path], groups: dict[str, tuple[str, ...]] | None) -> list[tuple[str, list[Stats]]]:
    """Each engine's name and its stats in each of `groups` (None: one group, all query classes), engines with
    no instance left out."""
    values = read_runs(runs)
    names = engine_names(set(values))
    best = optimal({key: values[key] for key, _ in names})
    if not best:
        print("slowness: no instance finished by an engine that may be optimal, so the table is empty",
              file=sys.stderr)
    if groups is not None:
        grouped = {c for classes in groups.values() for c in classes}
        outside = sorted({i[1] for key, _ in names for i in values[key]} - grouped)
        if outside:
            print(f"slowness: left out, in no group: {', '.join(outside)}", file=sys.stderr)
        for group, classes in groups.items():
            if best and not any(i[1] in classes for i in best):
                print(f"slowness: no {group} instance finished by an engine that may be optimal, so its columns "
                      "are empty", file=sys.stderr)
    rows = []
    for key, name in names:
        cells = [stats(ratios({i: v for i, v in values[key].items() if classes is None or i[1] in classes}, best))
                 for classes in (groups.values() if groups is not None else [None])]
        if any(cells):
            rows.append((name, cells))
    return rows


def csv_table(runs: list[Path], groups: dict[str, tuple[str, ...]] | None) -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    prefixes = [f"{g} " for g in groups] if groups is not None else [""]
    writer.writerow(["engine", *(f"{p}{c}" for p in prefixes for c in ("instances", "Q1", "median", "Q3", "failures"))])
    for name, cells in table(runs, groups):
        row: list[str | int | float] = [name]
        for cell in cells:
            row += (["", "", "", "", ""] if cell is None
                    else [cell[0], *cell[1], " ".join(f"{k}:{n}" for k, n in cell[2].items())])
        writer.writerow(row)
    return out.getvalue()


def latex_escape(text: str) -> str:
    return text.replace("&", r"\&").replace("_", r"\_")


def latex_cells(cell: Stats) -> list[str]:
    if cell is None:
        return ["", "", ""]
    return [latex_escape(v) if isinstance(v, str) else two_digits(v) for v in cell[1]]


def latex_table(runs: list[Path], groups: dict[str, tuple[str, ...]] | None) -> str:
    return "".join(" & ".join([latex_escape(name), *(c for cell in cells for c in latex_cells(cell))]) + " \\\\\n"
                   for name, cells in table(runs, groups))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("format", choices=["csv", "latex"])
    parser.add_argument("mode", choices=["merge", "split"])
    parser.add_argument("runs", nargs="+", type=Path, metavar="RUN_DIR")
    args = parser.parse_args()
    missing = [str(r) for r in args.runs if not (r / "time.csv").is_file()]
    if missing:
        sys.exit(f"slowness: no time.csv in: {', '.join(missing)}")
    groups = GROUPS if args.mode == "split" else None
    print((csv_table if args.format == "csv" else latex_table)(args.runs, groups), end="")


if __name__ == "__main__":
    main()
