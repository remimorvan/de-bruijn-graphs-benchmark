# Final bench (VLDB submission)

## Overview 
The 16 Grid'5000 runs (granite, 64 GiB / 32 CPU cap) of the final bench, on 6 graphs: covid 128, 2048 and 32768,
human chr01, wheat chr3B, barley chr1H. Each subfolder is a copy of the run of the same name in `../`, with these a few
rows removed, corresponding to out-of-date or irrelevant results:

- the third pair of each reachability group (both orientations), on human chr01, barley chr1H and covid 32768,
  so that every graph has 2 pairs per group (we removed the rows that are commented-out in `reachability_between_annotations.params`);
- QLever in jobs 7071994, 7071995 and 7071998 (its `rdf` and `qlever` exports included), replaced by the reruns
  7093779 (barley, chr01) and 7093784 (covid 32768);
- LadybugDB in 7071994 (barley: failed export), replaced by 7085815.

In `time.csv`, `NOT_IMPLEMENTED` was renamed `NOT_EXPRESSIBLE`: this is justified in the paper.

## Plotting the results

Results can be plotted with the command
```code/plot_results/plot_times.sh results/2026-12-01-final-bench-vldb-submission/*/```

## Reproducing the results

Each job folder contains an `environment.log` and `pip.log` files that precisely describes the configuration of the machine, and software versions, on the machine that ran the benchmark. The command used to run it
is available in the third line (labelled "command") of `environment.log`.
Launching the benchmark requires having the following data.

## Data

The graphs (built using Vizitig from raw assembly genomes) can be obtained in two ways:
- either by using the `code/build_graphs` utils, see `code/README.md`, or
- by downloading the (compressed) graphs on Zenodo: [SARS-CoV-2](https://zenodo.org/records/23661784), [Human](https://zenodo.org/records/23662337), [Wheat](https://zenodo.org/records/23662824), [Barley](https://zenodo.org/records/24753097).

## Jobs detail

| graph | runs |
|---|---|
| covid 128 | 7093783 (all engines) |
| covid 2048 | 7093780 (all but Neo4j), 7093785 (Neo4j) |
| covid 32768 | 7071998 (all but Neo4j), 7071997 (Neo4j), 7093784 (QLever) |
| human chr01 | 7071995 (all but Neo4j), 7071996 (Neo4j), 7093779 (QLever) |
| wheat chr3B | 7093781 (SQL engines), 7093782 (Neo4j), 7093778 (the others) |
| barley chr1H | 7071993 (SQL engines), 7085807 (Neo4j), 7085815 (LadybugDB), 7071994 (the others), 7093779 (QLever) |
