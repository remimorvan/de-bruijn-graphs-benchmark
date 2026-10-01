#!/usr/bin/env python3

import argparse
import csv
import math
import random
from pathlib import Path

TIMEOUT_MS = 600_000
ENGINES = ["sqlite3", "duckdb", "kuzu", "lbug", "networkdisk_signed", "networkdisk_signed_ram"]
COST = {
    "sqlite3": (0.004, 2.0e-6, 2.0e-6),
    "duckdb": (0.04, 4.0e-7, 1.5e-7),
    "kuzu": (0.08, 9.0e-7, 4.0e-7),
    "lbug": (0.09, 1.1e-6, 4.5e-7),
    "networkdisk_signed": (0.3, 2.5e-5, 4.0e-5),
    "networkdisk_signed_ram": (0.3, 7.0e-6, 1.2e-5),
}
GRAPHS = {
    **{f"covid_{g:06d}g_k31_f1": (int(8e3 * g**0.6), g) for g in (10, 100, 1_000, 10_000, 100_000)},
    "covid_001000g_k63_f1": (int(5e3 * 1_000**0.6), 1_000),
    "human_chr21_k31_f1": (3_000_000, 3), "human_chr08_k31_f1": (10_000_000, 3),
    "human_chr01_k31_f1": (17_000_000, 3),
    "wheat_chr4D_k63_f1": (25_000_000, 3), "wheat_chr1A_k63_f1": (30_000_000, 3),
    "wheat_chr3B_k63_f1": (45_000_000, 3),
    "cic_k31_f1": (25, 14),
}
SPECIAL = {
    ("covid_100000g_k31_f1", "sqlite3", "tips"): "DISKFULL",
    ("wheat_chr3B_k63_f1", "networkdisk_signed_ram", "tips"): "OOM",
    ("human_chr08_k31_f1", "lbug", "tips"): "ERROR",
    ("covid_000010g_k31_f1", "sqlite3", "simple_bubbles"): "0",
}
RUNS = {
    "run-covid": [g for g in GRAPHS if g.startswith("covid") and g.endswith("k31_f1")] + ["cic_k31_f1"],
    "run-chromosomes": [g for g in GRAPHS if g.startswith(("human", "wheat"))],
    "run-overlap": ["human_chr21_k31_f1", "covid_001000g_k31_f1"],
    "run-other-k": ["covid_001000g_k63_f1"],
    "run-size-conflict": ["human_chr21_k31_f1"],
}


def write_run(run: Path, graphs: list[str], seed: int) -> None:
    rng = random.Random(seed)
    run.mkdir(parents=True, exist_ok=True)
    (run / "environment.log").write_text(f"[run]\nstarted       invented\ntimeout       {TIMEOUT_MS} ms\n")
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
    with (run / "time.csv").open("w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["database", "engine", "query class", "query", "time (in ms)", "max ram (MB)", "max disk (MB)"])
        for g in graphs:
            nodes, genomes = GRAPHS[g]
            for e in ENGINES:
                overhead, per_node, per_colour = COST[e]
                load = nodes * 4e-6 if e == "networkdisk_signed_ram" else 0.0
                seconds = {
                    "simple_bubbles": overhead + load + per_node * nodes * (1 + 0.15 * math.log10(genomes)),
                    "tips": overhead + load + per_colour * nodes * genomes**0.5,
                }
                for cls, t in seconds.items():
                    ms = t * 1000 * math.exp(rng.gauss(0, 0.1))
                    value = SPECIAL.get((g, e, cls), "TIMEOUT" if ms > TIMEOUT_MS else str(round(ms)))
                    w.writerow([g, e, cls, cls, value, "", ""])
            if g == "human_chr21_k31_f1":
                w.writerow([g, "sqlite3", "reachability_between_exons",
                            "reachability_between_exons['Exon(a)','Exon(b)']", "1234", "", ""])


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
