# `plot_results/` internals

Read before changing `plot_results/`. The user-facing summary is the
"Plot" paragraph of `README.md`.

## Running

`plot_times.sh RUN_DIR... [-o OUT_DIR] [--engines FILE] [--all] [--dachshund] [--legend top|right] [--open]` creates `plot_results/venv` if it is
missing, reinstalls `requirements.txt` whenever it differs from the copy kept
in `venv/requirements.txt`, then runs `plot_times.py`. The vizitig venv is
not used. Output: `<class>.pdf` and `<class>.png` (300 dpi), or
`<class>.<group>.pdf` and `.png` per `.params` group (one figure per (class,
group)), one panel per cluster, under the class name as a title (then `, `
and the group, underscores as spaces) in Linux Libertine Small Caps
(10.5 pt, title-cased, left-aligned with the first panel, `TITLE_HEIGHT = 0.27`)
and the engine legend (left-aligned with the title and panel; one row per
`legend_row` of `engines.toml`, now the database engines but GDS, then GDS,
the networkx-based ones and Soufflé, the panels moving down by `LEGEND_ROW_HEIGHT` per row
after the first; with `--legend right`, at the figure's right edge instead:
one engine per line, under its category's title in small caps (7.5 pt), the
first title level with the highest failure band's label, `LEGEND_CATEGORY_GAP`
between categories, the panels narrowing to leave it `LEGEND_GAP`, a thin rule
in the middle of that gap (from the legend's top down to the lower of the
panels and the legend), and the figure growing at the bottom when the legend
goes below the panels),
as wide as the paper's `\textwidth`. They go into a new
`../results/<UTC time>-plot/` (the run directories' time format, at the start
of plotting; `*plot*/` is gitignored on the results branch), or into `-o
OUT_DIR`, with `plot.log`: `cd <cwd> && <command>`, its arguments as the shell
expanded them (plot_times.sh passes its `$0` in `DBG_PLOT_ARGV0`), a blank
line, then everything printed on stdout and stderr, colours stripped (a `Tee`
on both; kept in memory until the inputs are checked, so that a failed check
leaves no directory, then written as it goes; the duplicates prompt and its
answer recorded too). A plot started in the same second gets `<time>-2-plot`;
run directories given by mistake that end in `-plot` are skipped, with a note. The produced files are not
listed, only their directory (last line). The directory also gets
`database_sizes.csv` and `database_sizes.tex`, written by
`utils/database_sizes.py`'s `write_tables()` on the same runs (imported:
standard library only, so it runs in this venv), in both modes; its messages
(a graph merged from several runs, graphs in no cluster) go into `plot.log`. With `--open`, the directory is then opened (`open` on macOS, `xdg-open` on Linux with
a display, else nothing); by default it is not. A one-row-per-database layout at `\columnwidth` was tried and
dropped by the user.

By default, each graph gets a single column holding all its parameter
instances. For each engine, points within 4 pt (`overlap_pt`, a marker's drawn size) of the lowest
point of their group are merged into one marker at their mean position, with the
group's size written above-right in the engine's colour (Linux Biolinum 4.8 pt,
thin white stroke); a vertical bar joins the lowest and highest markers.
`TIMEOUT`, `DISKFULL`, `OOM`, the three export bands, "wrong answer" and the two bands of queries without a file take part at their band's centre. Q1–Q3 bars
are never drawn in this mode, even for a class without parameters. A column
merging fewer instances than its graph has (an `ERROR`, a `SKIPPED`, or a
missing row) is listed in one "Partial columns" warning for all figures, before plotting; engines with no
result on the graph are not.

An engine whose `time.csv` rows have an `execution time (in ms)` (Soufflé) also
gets, for each experiment plotted as a time, a hollow marker at the median of
its execution times, compile time excluded (`Timing.execution`, `execution_style()`;
user decision 2026-12-01, replacing compile times), in the same column
as its filled marker (its total), merged by the same rule, drawn before it
so that a total close to its execution time covers it; in the legend, the
engine is "<engine> (compilation & execution)", followed by "<engine> (execution)".
No execution marker for a failure. The time axis starts low enough for the
execution markers too.

`--all` gives each parameter instance its own column, with its Q1–Q3 bar
(none for the execution markers).
Both modes write to the same output directory.

## Engines

`engines.toml` (or `--engines FILE`), read before the runs, lists the engines
to plot as TOML tables `[<engine>]`, each with `name` (legend label),
`colour` (`blue`, `pink`, `orange`, `green`, `purple` from `PALETTE`, or any
matplotlib colour; the palette names win over matplotlib's), `marker` (a key of
`Line2D.markers`; drawn at 3.1 pt in the panels and 3.6 pt in the legend,
times `MARKER_SCALE` of the marker, 1.44 for the pentagon `p`, 1.2 for
the down triangle `v` and 1.3 for the plus `P` and the x `X`, since the user found them small), `fill` (`FILLS`: `full`, `none` for hollow with a white
face, or the filled half, `left`, `right`, `top`, `bottom`, the other half
white) and `legend_row` (≥ 1). A top-level `offset_step` (required) must
come before the tables. A `[categories]` table (required) maps each colour, as written in the engines'
`colour`, to its category's title for `--legend right`, in that legend's
order. A missing or unknown key, a wrong type, an invalid colour, marker or
fill, or a colour without a category, is an error naming the engine, and a
category whose colour no engine has is an error naming it; an engine in `time.csv` but not in the file
is reported as unknown and not plotted.

The file's order is the legend order, the drawing order, and the
left-to-right order within a column. Offsets are per figure: the engines
present in the class, in file order, `offset_step` apart, centred on the
column; so an engine's position may differ between figures. Legend rows
are the distinct `legend_row` values, in increasing order, keeping only the
engines present; so are the right-hand legend's categories.

## Inputs

Per run: `time.csv`, `databases.csv` (graph sizes, of which only the CSV
size is shown, after the graph's name, e.g. `chr 21 (420 MB)`; the size
rows once shown under each database (nodes, colourings, annotations, total
sequence length, CSV size) were dropped by the user; written by the benchmark; a run without it, or without
its `nodes`, `genomes` or `csv size (bytes)` column, is refused, there is no fallback to `dbs/`), and each
`time.csv` row's `group` and `timeout (in ms)`; a run without these columns
(before 2026-10-25) has no group and the `timeout` line of
`environment.log`; and the `export timeout` line of `environment.log`
(`<n> min`, or `none`; a run without it has none). Runs older than `databases.csv` are not meant to be plotted.
`export.csv` is read for the size tables only (none: sizes unknown, `?` in
the `.tex`, blank in the `.csv`). There, a graph in several runs takes each
value (a count, or one export step's size or status) from the last of them on
the command line holding it, with a message and no prompt, since the final
bench splits a graph's engines across runs; its cluster names are
`database_sizes.py`'s own (`Bread Wheat`, as in the paper), not
`CLUSTER_NAMES`.

`fake_runs.py [DIR]` writes invented runs for testing into `DIR`, by default
`plot_results/fake_results/` (committed, regenerated by running it), one per
case:
`run-covid` and `run-chromosomes` together give a complete figure (all nine
bands: the three export bands from `LOST_EXPORTS`, lbug on covid 100000 (failed), duckdb20
on chr 01 (out of memory) and neo4j on wheat chr 4D (timeout, with
`EXPORT_TIMEOUT_MIN`, 120 min, in every run's `environment.log` but `run-overlap`'s), the two from `NOT_RUN`, duckpgq and nx_sqlite_signed_ram
on bicoloured bubbles, and "wrong answer" from `OTHER_OUTPUT`, lbug's simple
bubbles on covid 1000, nx_sqlite_signed's tips on chr 21, and duckdb20's tips
on covid 10, whose second repetition differs (`INCONSISTENT`), with a tie on
`reachability_between_annotations`' first instance on covid 100; sqlite3's tips on covid 100000
differ too but keep their "disk full" band; `UNPLOTTED`: `kuzu`, unknown, alone on covid 100's tips with
another output, in `run-covid` only), an `ERROR`, a `0 ms`, `cic`, and
`reachability_between_annotations` with 3 instances, `INSTANCES`, run by
Neo4j as its `_gds` and `_all` variants (`VARIANTS`, the latter 20× slower), on every
graph: in group `near`, two nearly equal, which merge, with timeouts that
merge in the band, and an `ERROR` on one instance for lbug on chr 08; in
group `far`, one 10× slower, with a 100-minute timeout, `GROUP_TIMEOUT_MS`);
`wheat` is at k = 63, the others at 31; `run-overlap` triggers the duplicate
prompt, `run-other-k` (a covid graph at k = 63) the k error, and
`run-size-conflict` the size error, and `run-timeout-conflict` (a barley
graph, every timeout doubled, `TIMEOUT_FACTOR`) the timeout error with
`run-covid`. `run-covid` has 5 repetitions per
experiment (quartile bars under `--all`, with a wide spread,
`REPETITION_SPREAD`, so the bars show), `run-chromosomes` 3 (medians only), with each failure after two
successful repetitions (but a `LOST_EXPORTS` query: one row, blank `repetition`); `run-overlap` has no `repetition`, `group` or
`timeout (in ms)` column. `souffle` has compile and execution times (`COMPILE_MS`,
about 4 s, the execution time being the rest of its total, the hollow markers) in every run but
`run-overlap`. Adding `run-overlap` to those two shows disputes overridden by a later run.
Group `near` also holds a swapped instance (`SWAPS`, `swap of` set), on which
lbug gives 2 rows on chr 21 (`ROW_COUNTS`), against 1 on its original: the
orientation warning. duckdb20's bicoloured bubbles on chr 08 are `MEMLIMIT`
(`SPECIAL`): the "Engine memory limits" warning.

- Runs are merged in command-line order. An experiment (graph, engine, query
  class) present in several runs takes its value from the last one, but only
  after a warning listing them all and a `y` on a terminal; without a
  terminal the script stops.
- Wrong answers (`disputes()`): in each run's `result.csv` (none: nothing
  marked; runs without a `repetition` column have one row per experiment),
  per graph and parameter instance, a query is disputed when its hashes differ
  across engines or repetitions, every engine counted (the runner's
  `mismatches.log` criterion; that file is not read). An engine whose repetitions
  returned different hashes varies, is wrong and does not vote; every other engine of
  the file that `engines.toml` plots votes for its hash (Neo4j's `_gds` and
  `_all` as two engines, through `series()`; an unknown engine does not
  vote), the hash with strictly the most votes is the most common, and an
  engine with another hash is wrong. A tie marks no voting engine. A wrong
  engine is plotted as `WRONG` (the "wrong answer" band) when its value would
  be a time, a failure keeping its band.
- One "Differing outputs" warning (`differing_outputs()`, last of `load()`'s)
  lists every disputed query of every run, uncapped: a count line, then per
  query (run order, then graph and query) a heading and a table of its engines
  (`engines.toml` order, unknown ones last): `rep` (filled, one line per
  repetition, only for an engine whose repetitions vary), `rows`, the hash's first 12
  hex digits, and the verdict: the vote (`most common`, `other output`,
  `varies`, `tie`, `not plotted (unknown engine)`), for a wrong one where it
  is plotted (the "wrong answer" band, its failure's band, not plotted with
  its status, or graph not plotted), and `; overridden by <run>` when a later
  run gives the experiment its value. On a terminal, the rows of wrong
  engines (other output, varies) are red and those of a tie yellow
  (`VOTE_COLOURS`); `plot.log` is plain, as always.
- A swapped instance (`result.csv`'s `swap of`, from a `<symmetric>` line)
  is plotted as one more instance of its graph's column, merged like the
  others. A "Row counts differ between orientations" warning
  (`asymmetric_counts()`) lists each graph, engine and swapped instance whose
  row count differs from the instance it swaps (both with an output; runs
  without the column have none).
- Warnings listing several fields are tables (`table()`: aligned columns,
  integer ones right-aligned, 12 rows then `… and N more`): duplicates,
  errors, failed exports, partial columns; one-field lists use `listing()`.
- Warnings go to stderr, each kind under its own headline (`note(title,
  message)`: an empty line, then the title, bold and orange on a terminal).
- A graph whose sizes differ between runs is an error; a blank cell of
  `databases.csv` counts as a value, so unknown in one run and known in
  another is a conflict too.
- Unknown sizes (blank cells, or a graph in no `databases.csv` row) are
  shown as `?`, and the graph is still plotted. In a
  chromosome cluster, graphs of unknown node count come last, by name; a
  chromosome cluster's subtitle is "N genomes each", or empty when the
  genome count is unknown; a covid cluster's is "by number of genomes".
- A run's rows of one experiment are its repetitions: the experiment takes
  the failure of one of them if any, else the median time, and Q1–Q3 when
  there are at least 5 (`QUARTILES_FROM`, as in `utils/recording.py`), drawn under
  `--all` only, as a bar in the engine's colour behind the dot. Runs without a `repetition`
  column (before `--repeat`) have one row per experiment and load the same.
- Query variants are mapped to engines (`series()`, `VARIANTS`): a `neo4j`
  row of query `<class>_gds[…]` or `<class>_all[…]` is plotted as
  `neo4j_gds` ("GDS/Neo4j", an engine of its own) or as `neo4j` itself
  ("Neo4j", the engine of the classes without variants), on the instance
  `<class>[…]`, so it lines up with the other engines. Kùzu and
  NetworkDisk are disabled, commented out in `engines.toml`, and TigerGraph
  was removed from it: a run's `kuzu`, `networkdisk_signed*` and
  `tigergraph*` rows are reported as unknown engines and not plotted.
- An experiment is a (graph, engine, query): a class with parameters has one
  per parameter instance (the `query` column), merged into the graph's
  column, or each in its own column under `--all`. All columns have uniform
  width. Thin vertical grid lines separate columns within each cluster;
  under `--all`, the lines separating different graphs extend slightly below
  the x-axis and above the plot (`GRAPH_LINE_EXTEND`).
- When the total number of columns across clusters exceeds 6 (`MAX_COLUMNS`),
  the plot is split into multiple rows of subplots (`ROW_GAP` apart).
  Rows are created without splitting graph blocks or clusters whenever possible;
  a new row is created only after reaching at least 4 columns (`MIN_COLUMNS`),
  with later rows taking the remainder. Each row aligns on the left and maintains
  consistent column widths across rows. `ERROR` and `SKIPPED` (written only by `--faster`, removed on
  2026-10-25) are dropped with a warning; `TIMEOUT`,
  `DISKFULL` and `OOM` (and `MEMLIMIT`, an engine out of the memory it may
  use, listed in an "Engine memory limits" warning) are drawn in shaded bands above the measured range,
  in that order, then the three export bands, "export timeout"
  (`EXPORT_TIMEOUT`), "export out of memory" (`EXPORT_OOM`) and "export
  failed" (`NOEXPORT`), none a `time.csv` value: every row with a blank
  `repetition`, which the runner writes for a query not run because its
  database's export failed, by its value (`TIMEOUT`, `OOM` or `MEMLIMIT`, anything else:
  `ERROR`, `DISKFULL`; `EXPORT_FAILURES`; runs before 2026-11-13 wrote
  `ERROR` for an export's `TIMEOUT`, so theirs are "export failed"), but for the two
  values `NOT_RUN` of a class an engine has no file for, which get bands of
  their own, on top: "not implemented yet" (`NOT_IMPLEMENTED`), then "wrong
  answer" (`WRONG`, not a `time.csv` value, see above), then "not
  expressible" (`NOT_EXPRESSIBLE`, the highest). The timeout band
  is always drawn, as its label gives the timeout; another band is drawn
  only in the figures that have a result in it, so figures of the same
  runs can differ in height; the
  measured range always goes up to the timeout, and starts a decade boundary
  below the lowest drawn value divided by 1.5: the lowest median, or under
  `--all` the lowest Q1. Band heights are fixed in
  inches (`BAND_HEIGHT`), not in decades, so they match across figures whose
  time axes span different ranges. `0 ms` is drawn at 1 ms, the resolution of `time.csv`. The `query time` label is
  centred vertically on the measured range (bands excluded), and horizontally
  between the left edges of the widest band label and of the measured range's
  widest tick label (`align_time_labels()`).
- Clusters come from graph names: `covid_<n>g_…` (ordered by genomes),
  `human_chr<id>_…`, `wheat_chr<id>_…` and `barley_chr<id>_…` (ordered by node count). Other
  graphs, such as `cic_k31_f1`, are skipped. All graphs of a cluster must
  share k and f (an error otherwise); clusters may differ, and k and f are
  not shown.
- A figure has one timeout: the time axis goes up to it, and the timeout
  band's label gives it in minutes, e.g. `timeout (10 min)`. Experiments of
  one figure with different timeouts (from different runs) stop the script,
  which lists them by timeout and run. An older run's rows have no group, so
  they go to the class's own figure, apart from a newer run's group figures.
- The "export timeout" band's label gives the export timeout of the runs the
  figure's results come from, e.g. `export timeout (240 min)`, or
  `export timeout (varying)` if they differ (none counting as a value), with
  no number if none has one (`export_limit_label()`).

## `--dachshund`

Draws `dachshund.png` (opaque, made at the figure's size: 2101×902 px at
300 dpi) behind the axes, as wide as the figure and centred vertically,
cropped or leaving white strips if the figure's height differs. The axes
backgrounds become transparent; the failure bands get opacity 0.7. Everything
else gets the paper's label halo (`\contourlength{.9pt}` in white,
`paper/header/tikz.tex`), through the `path.effects` rcParam, except the
grid lines and the bands (and their white separators), by user choice.
Without the flag, the output is unchanged, except that the multiplicity digits
always have their own thin white stroke, so they are drawn as outlines, not
text. With it, matplotlib draws text
with path effects as outlines, so the PDF has no embedded fonts and its
text is not selectable.

## Matching the paper

- The width is the paper's `\textwidth` (506.30 pt), measured with `acmart`
  `sigconf` + `pvldb.sty`; figures are saved without `bbox_inches="tight"`
  so they keep it, and `fit()` grows the margins to whatever the labels
  need.
- Engine colours (in `engines.toml`) are the paper's `mBlue`, `mPink`, `mOrange`
  (`paper/header/palette.tex`), one per query language (SQL, Cypher, Python;
  user decision), plus `mGreen` for Datalog (Soufflé) and `mPurple` for
  DuckPGQ. SQLite is a filled upper triangle, DuckDB 1.5 a hollow circle, DuckDB 2.0
  a filled one, DuckPGQ a circle with its left half filled, Virtuoso a
  hollow square, QLever a filled one, Soufflé a filled plus (user decision),
  Soufflé interpreted a filled x, `X` (user decision: the hollow plus is
  Soufflé's execution markers, and a half-filled plus read as a filled one);
  the other engines' styles are in `engines.toml`.
- Libertine is loaded from TeX Live's `LinLibertine_*.otf` (found with
  `kpsewhich`) and embedded directly (`pdf.fonttype` 42, never Type 3).
  `pdffonts` warns "Mismatch between font type and embedded font file" on
  these PDFs: expected for CFF-based OpenType fonts; they render fine,
  including inside the paper.
- The title's small caps come from a copy of `LinLibertine_R.otf` whose
  lowercase letters map to its `.sc` glyphs, built with fontTools and cached
  in the temporary directory as `LinLibertine_SC-<uid>-<hash of the font>.otf`
  (written atomically; about 1.7 s to build).
