#!/usr/bin/env python3

import argparse
import csv
import hashlib
import itertools
import math
import random
from pathlib import Path

TIMEOUT_MS = 600_000
# Kùzu and NetworkDisk, disabled: their entries are commented out below.
ENGINES = ["sqlite3", "duckdb20", "duckpgq", "lbug", "neo4j",
           # "networkdisk_signed", "networkdisk_signed_ram",
           "nx_sqlite_signed", "nx_sqlite_signed_ram", "souffle", "souffle_interpreted"]
COST = {
    "sqlite3": (0.004, 2.0e-6, 2.0e-6),
    "duckdb20": (0.04, 4.0e-7, 1.5e-7),
    "duckpgq": (0.06, 5.0e-7, 2.0e-7),
    # "kuzu": (0.08, 9.0e-7, 4.0e-7),
    "lbug": (0.09, 1.1e-6, 4.5e-7),
    "neo4j": (0.35, 1.5e-6, 8.0e-7),
    # "networkdisk_signed": (0.3, 2.5e-5, 4.0e-5),
    # "networkdisk_signed_ram": (0.3, 7.0e-6, 1.2e-5),
    "nx_sqlite_signed": (0.15, 2.0e-6, 3.0e-6),
    "nx_sqlite_signed_ram": (0.15, 3.0e-6, 4.0e-6),
    "souffle": (0.01, 1.0e-6, 5.0e-7),
    "souffle_interpreted": (0.01, 4.0e-6, 2.0e-6),
}
# engines whose time is a compile time plus an execution time -> their typical compile time, in ms
COMPILE_MS = {"souffle": 4000}
GRAPHS = {
    **{f"covid_{g:06d}g_k31_f1": (int(8e3 * g**0.6), g) for g in (10, 100, 1_000, 10_000, 100_000)},
    "covid_001000g_k63_f1": (int(5e3 * 1_000**0.6), 1_000),
    "human_chr21_k31_f1": (3_000_000, 3), "human_chr08_k31_f1": (10_000_000, 3),
    "human_chr01_k31_f1": (17_000_000, 3),
    "wheat_chr4D_k63_f1": (25_000_000, 3), "wheat_chr1A_k63_f1": (30_000_000, 3),
    "wheat_chr3B_k63_f1": (45_000_000, 3),
    "cic_k31_f1": (25, 14),
    "barley_chr1H_k31_f1": (60_000_000, 3),
}
SPECIAL = {
    ("covid_100000g_k31_f1", "sqlite3", "tips"): "DISKFULL",
    ("wheat_chr3B_k63_f1", "nx_sqlite_signed_ram", "tips"): "OOM",
    ("human_chr08_k31_f1", "duckdb20", "bicoloured_bubbles"): "MEMLIMIT",
    ("human_chr08_k31_f1", "lbug", "tips"): "ERROR",
    ("covid_000010g_k31_f1", "sqlite3", "simple_bubbles"): "0",
    ("human_chr08_k31_f1", "lbug", "reachability_between_annotations['Exon(a)','Exon(c)','Exon']"): "ERROR",
}
# (graph, engine) whose export failed -> its export's status, given to each of its queries, not run
LOST_EXPORTS = {
    ("covid_100000g_k31_f1", "lbug"): "ERROR",
    ("human_chr01_k31_f1", "duckdb20"): "OOM",
    ("wheat_chr4D_k63_f1", "neo4j"): "TIMEOUT",
}
EXPORT_TIMEOUT_MIN = 120
# (engine, query class) with no query file -> its value, given to each of its queries, not run
NOT_RUN = {
    ("duckpgq", "bicoloured_bubbles"): "NOT_EXPRESSIBLE",
    ("nx_sqlite_signed_ram", "bicoloured_bubbles"): "NOT_IMPLEMENTED",
}
# query class -> its groups -> their parameter instances -> factor on the class's time
INSTANCES = {
    "reachability_between_annotations": {
        "near": {
            "reachability_between_annotations['Exon(a)','Exon(b)','Exon']": 1.0,
            "reachability_between_annotations['Exon(a)','Exon(c)','Exon']": 1.02,
            "reachability_between_annotations['Exon(b)','Exon(a)','Exon']": 1.04,
        },
        "far": {"reachability_between_annotations['Exon(b)','Exon(c)','Exon']": 10.0},
    },
}
# swapped instance (<symmetric>) -> the instance it swaps
SWAPS = {"reachability_between_annotations['Exon(b)','Exon(a)','Exon']":
         "reachability_between_annotations['Exon(a)','Exon(b)','Exon']"}
# (graph, engine, instance) -> its row count, when not 1: a swapped instance whose count differs from its original's
ROW_COUNTS = {("human_chr21_k31_f1", "lbug", "reachability_between_annotations['Exon(b)','Exon(a)','Exon']"): 2}
# (graph, query) -> the engines whose output differs from the others': a wrong answer, or half of them, a tie
OTHER_OUTPUT = {
    ("covid_001000g_k31_f1", "simple_bubbles"): {"lbug"},
    ("human_chr21_k31_f1", "tips"): {"nx_sqlite_signed"},
    ("covid_000100g_k31_f1", "reachability_between_annotations['Exon(a)','Exon(b)','Exon']"):
        {"sqlite3", "duckdb20", "duckpgq", "lbug"},
    ("covid_100000g_k31_f1", "tips"): {"sqlite3"},
}
# (graph, query class without parameters or groups) -> an engine not in engines.toml, run on it alone, with
# another output than the others'
UNPLOTTED = {("covid_000100g_k31_f1", "tips"): "kuzu"}
# (graph, engine, query) -> the one repetition whose output differs from the others'
INCONSISTENT = {("covid_000010g_k31_f1", "duckdb20", "tips"): 2}
# timeouts other than TIMEOUT_MS, by (query class, group)
GROUP_TIMEOUT_MS = {("reachability_between_annotations", "far"): 6_000_000}
# (engine, query class) -> its query variants, `<class><suffix>`, and their factor on the class's time
VARIANTS = {("neo4j", "reachability_between_annotations"): {"_gds": 1.0, "_all": 20.0}}
RUNS = {
    "run-covid": [g for g in GRAPHS if g.startswith("covid") and g.endswith("k31_f1")] + ["cic_k31_f1"],
    "run-chromosomes": [g for g in GRAPHS if g.startswith(("human", "wheat"))],
    "run-overlap": ["human_chr21_k31_f1", "covid_001000g_k31_f1"],
    "run-other-k": ["covid_001000g_k63_f1"],
    "run-size-conflict": ["human_chr21_k31_f1"],
    "run-timeout-conflict": ["barley_chr1H_k31_f1"],
}
# repetitions per experiment; 1 elsewhere, and no repetition, group or timeout column at all in OLD_FORMAT
REPEATS = {"run-covid": 5, "run-chromosomes": 3}
# log-normal spread of one experiment's repetitions
REPETITION_SPREAD = 0.6
OLD_FORMAT = {"run-overlap"}
# factor on every timeout of a run
TIMEOUT_FACTOR = {"run-timeout-conflict": 2}


def write_run(run: Path, graphs: list[str], seed: int) -> None:
    rng = random.Random(seed)
    run.mkdir(parents=True, exist_ok=True)
    repeats, old = REPEATS.get(run.name, 1), run.name in OLD_FORMAT
    timeout_factor = 1 if old else TIMEOUT_FACTOR.get(run.name, 1)
    overrides = "" if old else "".join(f"timeout {cls}.{group}  {ms * timeout_factor} ms\n"
                                       for (cls, group), ms in GROUP_TIMEOUT_MS.items())
    (run / "environment.log").write_text(f"[run]\nstarted       invented\n"
                                         f"timeout       {TIMEOUT_MS * timeout_factor} ms\n" + overrides
                                         + ("" if old else f"export timeout  {EXPORT_TIMEOUT_MIN} min\n"))
    with (run / "databases.csv").open("w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["database", "nodes", "genomes", "colourings", "annotations", "sequences (bp)",
                    "csv size (bytes)"])
        for g in graphs:
            nodes, genomes = GRAPHS[g]
            colourings, annotations, bases = round(nodes * genomes**0.5), nodes // 3, nodes * 80
            csv_bytes = nodes * 20 + colourings * 18 + annotations * 30 + bases
            w.writerow([g, nodes + (1 if run.name == "run-size-conflict" else 0), genomes, colourings, annotations,
                        bases, csv_bytes])

    def row(g: str, e: str, cls: str, group: str, query: str, repetition: int | str, timeout_ms: int,
            value: str, compile_ms: int | str = "", exec_ms: int | str = "") -> list[str | int]:
        if old:
            return [g, e, cls, query, value, "", ""]
        return [g, e, cls, group, query, swap_of(query), repetition, timeout_ms, value, compile_ms, exec_ms]

    def swap_of(query: str) -> str:
        instance = cls_instance(query)
        return "" if instance not in SWAPS else query[:query.index("[")] + SWAPS[instance][SWAPS[instance].index("["):]

    def cls_instance(query: str) -> str:
        cls = next((c for c in INSTANCES if query.startswith(c)), None)
        return query if cls is None or "[" not in query else cls + query[query.index("["):]

    outputs: list[list[str | int]] = []
    with (run / "time.csv").open("w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["database", "engine", "query class", "query", "time (in ms)", "max ram (MB)", "max disk (MB)"]
                   if old else ["database", "engine", "query class", "group", "query", "swap of", "repetition",
                                "timeout (in ms)", "time (in ms)", "compile time (in ms)",
                                "execution time (in ms)"])
        for g in graphs:
            nodes, genomes = GRAPHS[g]
            for e in ENGINES:
                overhead, per_node, per_colour = COST[e]
                load = nodes * 4e-6 if e == "networkdisk_signed_ram" else 0.0
                seconds = {
                    "simple_bubbles": overhead + load + per_node * nodes * (1 + 0.15 * math.log10(genomes)),
                    "tips": overhead + load + per_colour * nodes * genomes**0.5,
                    "reachability_between_annotations": overhead + load + 3 * per_node * nodes,
                    "bicoloured_bubbles": overhead + load + 5 * per_colour * nodes * genomes**0.5,
                }
                for cls, t in seconds.items():
                    typical = t * 1000 * math.exp(rng.gauss(0, 0.1))
                    draws = [math.exp(rng.gauss(0, REPETITION_SPREAD)) if repeats > 1 else 1
                             for _ in range(repeats)]
                    for group, instances in INSTANCES.get(cls, {"": {cls: 1.0}}).items():
                        timeout_ms = timeout_factor * (TIMEOUT_MS if old
                                                       else GROUP_TIMEOUT_MS.get((cls, group), TIMEOUT_MS))
                        for (instance, factor), (suffix, variant) in itertools.product(
                                instances.items(), VARIANTS.get((e, cls), {"": 1.0}).items()):
                            query = cls + suffix + instance[len(cls):]
                            special = SPECIAL.get((g, e, query), "")
                            if (e, cls) in NOT_RUN:
                                w.writerow(row(g, e, cls, group, query, "", timeout_ms, NOT_RUN[(e, cls)]))
                                outputs.append([g, e, cls, group, query, swap_of(query), "", "", ""])
                                continue
                            if (g, e) in LOST_EXPORTS:
                                w.writerow(row(g, e, cls, group, query, "", timeout_ms, LOST_EXPORTS[(g, e)]))
                                outputs.append([g, e, cls, group, query, swap_of(query), "", "", ""])
                                continue
                            for repetition, draw in enumerate(draws, 1):
                                compile_ms = (round(COMPILE_MS[e] * math.exp(rng.gauss(0, 0.05)))
                                              if e in COMPILE_MS else None)
                                ms = typical * factor * variant * draw + (compile_ms or 0)
                                if special == "0" or (special and repetition == min(3, repeats)):
                                    value = special
                                elif special:
                                    value = str(round(min(ms, timeout_ms - 1)))
                                else:
                                    value = "TIMEOUT" if ms > timeout_ms else str(round(ms))
                                parts = (("", "") if compile_ms is None
                                         else (compile_ms, int(value) - compile_ms)
                                         if value.isdigit() and int(value) >= compile_ms
                                         else (compile_ms, ""))
                                w.writerow(row(g, e, cls, group, query, repetition, timeout_ms, value, *parts))
                                answer = ("other" if e in OTHER_OUTPUT.get((g, instance), ())
                                          or INCONSISTENT.get((g, e, instance)) == repetition else "same")
                                sha = hashlib.sha256(f"{g} {instance} {answer}".encode()).hexdigest()
                                rows = ROW_COUNTS.get((g, e, instance), 1)
                                outputs.append([g, e, cls, group, query, swap_of(query), repetition,
                                                *((rows, sha) if value.isdigit() else ("", ""))])
                                if value in ("TIMEOUT", "DISKFULL", "OOM", "MEMLIMIT", "ERROR"):
                                    break
            for (graph, cls), e in UNPLOTTED.items():
                if graph != g or old:
                    continue
                sha = hashlib.sha256(f"{g} {cls} {e}".encode()).hexdigest()
                for repetition in range(1, repeats + 1):
                    w.writerow(row(g, e, cls, "", cls, repetition, TIMEOUT_MS * timeout_factor, "1000"))
                    outputs.append([g, e, cls, "", cls, "", repetition, 1, sha])

    if not old:
        with (run / "result.csv").open("w", newline="") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(["database", "engine", "query class", "group", "query", "swap of", "repetition", "rows",
                        "sha256"])
            w.writerows(outputs)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Writes invented benchmark runs into DIR, one per case to test: "
                    + ", ".join(RUNS) + ". Plot run-covid with run-chromosomes for a complete figure.")
    parser.add_argument("dir", type=Path, metavar="DIR", nargs="?",
                        default=Path(__file__).resolve().parent / "fake_results",
                        help="default: %(default)s")
    args = parser.parse_args()
    for seed, (name, graphs) in enumerate(RUNS.items()):
        write_run(args.dir / name, graphs, seed)
        print(args.dir / name)


if __name__ == "__main__":
    main()
