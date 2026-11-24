"""A benchmark run, shared by benchmark_test.py and benchmark_full.py: the
checks before it starts, environment.log, the graphs one by one, and how it
ends (completed, interrupted or crashed)."""

import os
import shlex
import shutil
import signal
import sqlite3
import sys
import time
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path
from types import FrameType
from typing import NoReturn

from utils.console import bold, dim, dirty_file_lines, format_dirty, green, red, yellow
from utils.engines import ALL_ENGINES, NEO4J_ENGINE, NEO4J_TIMEOUT_MARGIN_S, QLEVER_ENGINE, QLEVER_TIMEOUT_MARGIN_S
from utils.environment import append_completion, append_interrupted, write_environment_log
from utils.neo4j_server import (GDS_HEAP_MAX_MB, GDS_HEAP_SHARE, GDS_QUERY_SUFFIX, GDS_TRANSACTION_SHARE, Neo4jError,
                                gds_memory, memory_recommendation, orphaned_servers)
from utils.resource_cap import MemoryProbeError, available_memory_mb
from utils.qlever_server import memory_for as qlever_memory_for, orphaned_servers as orphaned_qlever_servers
from utils.virtuoso_docker import DOCKER_IMAGE
from utils.virtuoso_server import (BUFFER_SHARE, EXPORT_BUFFER_SHARE, memory_for,
                                   orphaned_servers as orphaned_virtuoso_servers)
from utils.execution import Sections, choose_eviction, engine_has_queries, record_not_run, run_engine_block
from utils.query_specs import (MAXDEPTH_PLACEHOLDER, NOT_EXPRESSIBLE_MARKER, QuerySpec, combo_groups, combo_swaps,
                               read_data_rows,
                               read_header_tokens, read_output_types, read_placeholders)
from utils.recording import (NO_OUTPUT_VALUES, NOT_EXPRESSIBLE, NOT_IMPLEMENTED, database_sizes, log_error,
                             check_orientations, print_run_dir, print_section, query_outcomes, write_databases_csv, write_result_csvs)
from utils.results_git import (CRASHED_SUFFIX, commit_run_dir, ensure_results_worktree, finish_interrupted,
                               mark_run_dir, push_run_dir)
from utils.run_state import CODE_DIR as HERE, PYTHON, QUERIESDIR, RESULTS_DIR, STATE, Timeouts

NEO4J_SETTINGS_NOTE = ("(one server per graph, restarted before each query (file and parameter row)"
                       " but its first, untimed; query caches cleared before each run)")
QLEVER_SETTINGS_NOTE = ("(one server per graph, restarted before each query (file and parameter row)"
                        " but its first and after a timeout, untimed; query cache cleared before each run)")
VIRTUOSO_SETTINGS_NOTE = ("(one server per graph, restarted before each query (file and parameter row)"
                          " but its first and after a timeout, untimed; buffers and compiled queries kept"
                          " between runs: no call clears them)")


@dataclass
class Selection:
    """What a run measures, and where it writes."""
    graphs: list[str]
    classes: list[str]
    engines: list[str]
    specs: list[QuerySpec]
    timeouts: Timeouts
    repeat: int
    evict: bool
    run_dir: Path
    scratch_dir: Path
    no_commit: bool
    scratch_results: bool
    # graphs a .params row may name; None to skip that check
    known_graphs: list[str] | None
    run_fields: list[tuple[str, str]] = field(default_factory=list)
    storage: list[tuple[str, Path]] = field(default_factory=list)
    config: Path | None = None
    # count each graph for databases.csv once it is ready, rather than after its engine blocks
    count_before_engines: bool = False
    # run virtuoso in Docker rather than from tools/
    virtuoso_docker: bool = False


class GraphHooks:
    """What happens around each graph's engine blocks; nothing, by default."""

    def start(self, run_dir: Path) -> None:
        """Called once the run directory and environment.log exist."""

    def before_graph(self, dbname: str) -> bool:
        """Gets the graph ready; False to skip it."""
        return True

    def before_engine(self, dbname: str, engine: str) -> None:
        """Gets the engine's database ready, before its block on the graph."""

    def after_engine(self, dbname: str, engine: str, later: list[str]) -> None:
        """Called after the engine's block, even when interrupted; `later` are the graph's engines still to run."""

    def after_graph(self, dbname: str) -> None:
        """Called after the graph's engine blocks, even when they were interrupted."""

    def write(self, run_dir: Path) -> None:
        """Writes what the hooks record, with time.csv."""


def extract_valued_flag(argv: list[str], flag: str) -> tuple[list[str], str | None]:
    """Removes `flag value` from argv (wherever it appears) and returns
    (remaining_argv, value), or (argv, None) if `flag` isn't present."""
    if flag not in argv:
        return argv, None
    i = argv.index(flag)
    if i + 1 >= len(argv):
        print(f"{Path(argv[0]).name}: {flag} requires a value", file=sys.stderr)
        sys.exit(2)
    return argv[:i] + argv[i + 2:], argv[i + 1]


def parse_results_flags(argv: list[str]) -> tuple[list[str], Path, bool, bool]:
    """Removes --no-commit and --results-dir from argv; returns the rest, the
    run directory, whether the run is left uncommitted, and whether it goes
    to --results-dir."""
    no_commit = "--no-commit" in argv
    argv = [a for a in argv if a != "--no-commit"]
    argv, results_dir_arg = extract_valued_flag(argv, "--results-dir")
    # A run sent elsewhere never reaches the results branch, so it is never
    # committed and the worktree machinery is never pointed at that directory.
    scratch_results = results_dir_arg is not None
    results_dir = Path(results_dir_arg).resolve() if results_dir_arg is not None else RESULTS_DIR
    no_commit = no_commit or scratch_results
    # Named for when the run was launched; created only once everything has
    # been validated, so an aborted run leaves no empty directory behind.
    run_dir = results_dir / time.strftime("%Y-%m-%d-%H-%M-%S-UTC", time.gmtime())
    return argv, run_dir, no_commit, scratch_results


def neo4j_settings() -> str:
    memory = STATE.neo4j_memory
    if memory is None:
        return "(not run)"
    return (f"heap={memory.heap}   pagecache={memory.pagecache}   "
            f"(neo4j-admin memory-recommendation for {memory.available_mb} MB available)   "
            f"dbms.memory.transaction.total.max=default (70% of the heap)   -XX:+ExitOnOutOfMemoryError   "
            f"db.transaction.timeout={STATE.timeouts.max_s() + NEO4J_TIMEOUT_MARGIN_S:.0f}s   read-only   "
            + NEO4J_SETTINGS_NOTE + gds_settings())


def gds_settings() -> str:
    """The `_gds` queries' memory, as part of neo4j_settings."""
    memory = STATE.neo4j_gds_memory
    if memory is None:
        return ""
    return (f";   *{GDS_QUERY_SUFFIX} queries instead: heap={memory.heap}   pagecache={memory.pagecache}   "
            f"dbms.memory.transaction.total.max={memory.transaction_max}   "
            f"(heap min({GDS_HEAP_MAX_MB}m, {GDS_HEAP_SHARE:.0%}) of the same total, "
            f"transactions {GDS_TRANSACTION_SHARE:.0%} of it)")


def virtuoso_settings() -> str:
    if STATE.virtuoso_docker and "virtuoso" in STATE.selected_engines:
        return f"docker ({DOCKER_IMAGE}), with the image's virtuoso.ini"
    memory = STATE.virtuoso_memory
    if memory is None:
        return "(not run)"
    return (f"NumberOfBuffers={memory.buffers}   MaxDirtyBuffers={memory.dirty_buffers}   "
            f"MaxQueryMem={memory.query_mem_mb}M   "
            f"tn_max_memory={memory.transitive_mb}M   "
            f"ThreadsPerQuery={memory.threads}   "
            f"(for {memory.available_mb} MB available)   CheckpointInterval=0   " + VIRTUOSO_SETTINGS_NOTE
            + f"   (export_virtuoso.py loads with buffers by {EXPORT_BUFFER_SHARE} instead of {BUFFER_SHARE},"
            " since 2026-11-16)")


def qlever_settings() -> str:
    if QLEVER_ENGINE not in STATE.selected_engines:
        return "(not run)"
    memory = STATE.qlever_memory
    assert memory is not None
    return (f"{' '.join(memory.options())}   (for {memory.available_mb} MB available)   "
            f"per-query timeout = the query's + {QLEVER_TIMEOUT_MARGIN_S}s   " + QLEVER_SETTINGS_NOTE)


def signal_as_interrupt(signum: int, frame: FrameType | None) -> NoReturn:
    """Makes `kill` unwind like Ctrl-C, so a terminated run still records
    that it was killed and still clears its scratch directory."""
    raise KeyboardInterrupt


def hangup_as_interrupt(signum: int, frame: FrameType | None) -> NoReturn:
    """Makes a closed terminal (SIGHUP) unwind like Ctrl-C, with the console
    replaced by /dev/null from then on."""
    signal.signal(signal.SIGHUP, signal.SIG_IGN)
    sys.stdin = open(os.devnull)
    sys.stdout = sys.stderr = open(os.devnull, "w")
    raise KeyboardInterrupt


def handle_stop_signals() -> None:
    """SIGTERM, SIGHUP (unless ignored, as under nohup) and SIGUSR2 (OAR's
    checkpoint signal, sent before the walltime) stop a run as Ctrl-C does."""
    for signum in (signal.SIGTERM, signal.SIGUSR2):
        signal.signal(signum, signal_as_interrupt)
    if signal.getsignal(signal.SIGHUP) is not signal.SIG_IGN:
        signal.signal(signal.SIGHUP, hangup_as_interrupt)


def run(sel: Selection, hooks: GraphHooks | None = None) -> None:
    _run(sel, hooks or GraphHooks())


def check_maxdepth(dbname: str, class_combos: dict[str, list[tuple[str, ...]]]) -> None:
    """Warns, on the console and in errors.log, about every `:MAXDEPTH` value
    of the graph's combos other than 2 × |nodes|, the signed graph's order."""
    classes = [c for c in class_combos if MAXDEPTH_PLACEHOLDER in STATE.placeholders[c]]
    if not classes:
        return
    sqlite_file = STATE.db_dir / f"{dbname}.sqlite"
    expected = None
    if sqlite_file.exists():
        with closing(sqlite3.connect(sqlite_file.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            expected = str(2 * db.execute("SELECT COUNT(*) FROM nodes").fetchone()[0])
    for queryclass in classes:
        values = {combo[STATE.placeholders[queryclass].index(MAXDEPTH_PLACEHOLDER)]
                  for combo in class_combos[queryclass]}
        for value in sorted(values - {expected}):
            note = (f"{queryclass}.params: {MAXDEPTH_PLACEHOLDER}={value} for {dbname}, "
                    + (f"expected 2 × |nodes| = {expected}" if expected is not None
                       else f"not checked: {sqlite_file} not found"))
            print(red(bold(f"⚠ {note}")))
            log_error(dbname, "(all)", queryclass, MAXDEPTH_PLACEHOLDER, note=note, value="MAXDEPTH")


def _run(sel: Selection, hooks: GraphHooks) -> None:
    STATE.timeouts = Timeouts(sel.timeouts.default_s,
                              {c: t for c, t in sel.timeouts.by_class.items() if c in sel.classes})
    STATE.repeat = sel.repeat
    run_dir = sel.run_dir
    STATE.query_dir, STATE.scratch_dir = run_dir / "query", sel.scratch_dir
    STATE.selected_engines = set(sel.engines)
    STATE.virtuoso_docker = sel.virtuoso_docker
    graphs, classes, specs = sel.graphs, sel.classes, [s for s in sel.specs if s.queryclass in sel.classes]

    # Fail fast: read every class's shared params file once, up front, before
    # touching any graph -- a missing/malformed <output> declaration aborts
    # immediately rather than after hours of a partial run.
    class_params: dict[str, Path] = {}
    for queryclass in classes:
        params_path = next(s.params for s in specs if s.queryclass == queryclass)
        class_params[queryclass] = params_path
        STATE.placeholders[queryclass] = read_placeholders(params_path)
        STATE.output_types[queryclass] = read_output_types(params_path)
        declared = read_header_tokens(params_path, NOT_EXPRESSIBLE_MARKER) or []
        implemented = {e for s in specs if s.queryclass == queryclass for e in s.engines}
        unknown = [e for e in declared if e not in ALL_ENGINES]
        if unknown:
            sys.exit(f"benchmark: {params_path}: {NOT_EXPRESSIBLE_MARKER} names unknown engines: "
                     f"{', '.join(unknown)}")
        contradicted = [e for e in declared if e in implemented]
        if contradicted:
            sys.exit(f"benchmark: {params_path}: {NOT_EXPRESSIBLE_MARKER} names engines with a query file "
                     f"for {queryclass}: {', '.join(contradicted)}")
        STATE.not_run[queryclass] = {e: NOT_EXPRESSIBLE if e in declared else NOT_IMPLEMENTED
                                     for e in sel.engines if e not in implemented}

    for queryclass in classes:
        if not STATE.placeholders[queryclass]:
            continue
        params_path = class_params[queryclass]
        try:
            rows = read_data_rows(params_path)
            for name in dict.fromkeys(f[0] for f in rows):
                combo_groups(params_path, STATE.placeholders[queryclass], name)
        except ValueError as exc:
            sys.exit(f"benchmark: {exc}")
        unusable = ([] if sel.known_graphs is None else
                    [name for name in dict.fromkeys(f[0] for f in rows) if name not in sel.known_graphs])
        want = len(STATE.placeholders[queryclass]) + 1
        misshapen = [(i, len(f)) for i, f in enumerate(rows, 1) if len(f) != want]
        if unusable:
            print(yellow(f"! {params_path.name} names graphs not in {STATE.db_dir}{os.sep}: "
                          f"{', '.join(unusable)}"))
        for i, n in misshapen:
            print(yellow(f"! {params_path.name} row {i} carries {n} "
                          f"field{'s' if n != 1 else ''}, expected {want} "
                          f"(graph, {', '.join(STATE.placeholders[queryclass])})"))
        if unusable or misshapen:
            print(dim("  (those rows will not run)"))
            print()

    orphans = [(name, locks, pgid, work)
               for name, locks, find in (("Neo4j", "may lock", orphaned_servers),
                                         ("Virtuoso", "locks", orphaned_virtuoso_servers),
                                         ("QLever", "reads", orphaned_qlever_servers))
               for pgid, work in find()]
    for name, locks, pgid, work in orphans:
        print(yellow(f"! a {name} server left by an earlier run is still running (process group {pgid}"
                     + (f", {work}" if work else "") + f"): it holds memory, and {locks} its database. "
                     f"Stop it with: kill -TERM -{pgid}"))
    if orphans:
        sys.exit("benchmark: stop the servers above first")
    sized_virtuoso = "virtuoso" in STATE.selected_engines and not STATE.virtuoso_docker
    if NEO4J_ENGINE in STATE.selected_engines or sized_virtuoso or QLEVER_ENGINE in STATE.selected_engines:
        try:
            available_mb = available_memory_mb()
        except MemoryProbeError as exc:
            sys.exit(f"benchmark: cannot size the servers: {exc}")
        if NEO4J_ENGINE in STATE.selected_engines:
            try:
                STATE.neo4j_memory = memory_recommendation(available_mb)
                STATE.neo4j_gds_memory = gds_memory(STATE.neo4j_memory)
            except (Neo4jError, ValueError) as exc:
                sys.exit(f"benchmark: cannot size the Neo4j server: {exc}")
        if sized_virtuoso:
            STATE.virtuoso_memory = memory_for(available_mb)
        if QLEVER_ENGINE in STATE.selected_engines:
            STATE.qlever_memory = qlever_memory_for(available_mb)
    choose_eviction(sel.evict)
    n_mismatches = 0
    # (query, engine) pairs whose row count differs between the two orientations of an instance
    n_asymmetric = 0
    started = time.time()
    if not sel.scratch_results:
        ensure_results_worktree(run_dir.parent)
    try:
        run_dir.mkdir(parents=True)
    except FileExistsError:
        sys.exit(f"benchmark: {run_dir} already exists -- another run started in "
                 "the same second; its scratch files and CSVs would be overwritten")
    STATE.scratch_dir.mkdir(parents=True, exist_ok=True)
    if sel.config is not None:
        text = sel.config.read_text()
        text = f"# graphs: {' '.join(sel.graphs)}\n" + text
        (run_dir / "config.toml").write_text(text)
    env_log = STATE.env_log = run_dir / "environment.log"
    engines = [e for e in ALL_ENGINES if e in STATE.selected_engines]
    dirty = write_environment_log(
        env_log,
        [("started", time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(started))),
         ("command", shlex.join(sys.argv)),
         ("cwd", str(Path.cwd())),
         *([("config", str(sel.config.resolve()))] if sel.config is not None else []),
         ("timeout", f"{STATE.timeouts.default_s * 1000:.0f} ms"),
         *[(f"timeout {name}", f"{s * 1000:.0f} ms") for name, s in STATE.timeouts.overrides()],
         ("--repeat", str(STATE.repeat)),
         ("cache eviction", STATE.eviction_note),
         ("db dir", str(STATE.db_dir.resolve())),
         ("queries dir", str(QUERIESDIR.resolve())),
         ("run dir", str(run_dir.resolve())),
         ("--no-commit", "on" if sel.no_commit else "off"),
         ("--results-dir", str(run_dir.parent) if sel.scratch_results else "off"),
         *sel.run_fields,
         ("graphs", ", ".join(graphs) or "(none)"),
         ("classes", ", ".join(classes) or "(none)"),
         ("engines", ", ".join(engines) or "(none)")],
        python=PYTHON, repo=HERE, db_dir=STATE.db_dir, graphs=graphs if sel.known_graphs is not None else [],
        databases=sel.known_graphs is not None,
        pip_path=run_dir / "pip.log", neo4j_settings=neo4j_settings(), virtuoso_settings=virtuoso_settings(),
        qlever_settings=qlever_settings(),
        storage=sel.storage)
    if dirty:
        print(yellow(bold(f"⚠ Not known to be reproducible: {format_dirty(dirty)}.")))
        for line in dirty_file_lines(dirty):
            print(dim(line))
        print()
    # graph -> its databases.csv fields, counted after its last engine block
    db_counts: dict[str, list[str]] = {}

    def count(dbname: str, diameter: bool = True) -> None:
        if dbname not in db_counts and (STATE.db_dir / f"{dbname}.sqlite").exists():
            db_counts[dbname] = database_sizes(dbname, diameter)

    def write_csvs(final: bool = False, stopping: bool = False) -> None:
        """Rewrites the CSVs; once the run ends, counting the graphs not counted yet,
        without their diameter if the run is stopping (interrupted or crashed)."""
        write_result_csvs(run_dir)
        if final:
            for dbname in graphs:
                count(dbname, diameter=not stopping)
        write_databases_csv(run_dir, [(g, db_counts[g]) for g in graphs if g in db_counts])
        hooks.write(run_dir)

    handle_stop_signals()
    try:
        with open(run_dir / "errors.log", "w") as errlog:
            STATE.errlog = errlog
            hooks.start(run_dir)
            for dbname in graphs:
                stopping = False
                try:
                    if not hooks.before_graph(dbname):
                        continue
                    if sel.count_before_engines:
                        count(dbname)
                    class_groups = {queryclass: combo_groups(class_params[queryclass],
                                                             STATE.placeholders[queryclass], dbname)
                                    for queryclass in classes}
                    class_combos = {queryclass: sorted(groups) for queryclass, groups in class_groups.items()}
                    STATE.swaps = {queryclass: combo_swaps(class_params[queryclass], STATE.placeholders[queryclass],
                                                           dbname)
                                   for queryclass in classes if STATE.placeholders[queryclass]}
                    check_maxdepth(dbname, class_combos)
                    sections: Sections = {}
                    active = [e for e in engines if engine_has_queries(e, specs, class_combos)]
                    for i, engine in enumerate(active):
                        try:
                            hooks.before_engine(dbname, engine)
                            run_engine_block(dbname, engine, specs, class_combos, class_groups, sections)
                        finally:
                            hooks.after_engine(dbname, engine, active[i + 1:])
                    for engine in engines:
                        record_not_run(dbname, engine, class_combos, class_groups, sections)
                    print()
                    for queryclass, combos in class_combos.items():
                        for combo in combos:
                            if print_section(dbname, queryclass, combo, sections.get((queryclass, combo), [])):
                                n_mismatches += 1
                    n_asymmetric += check_orientations(dbname, sections)
                except BaseException:
                    stopping = True
                    raise
                finally:
                    try:
                        count(dbname, diameter=not stopping)
                    finally:
                        hooks.after_graph(dbname)
                        write_csvs()
    except KeyboardInterrupt:
        shutil.rmtree(STATE.scratch_dir, ignore_errors=True)
        append_interrupted(env_log, started, len(query_outcomes()), "interrupted (Ctrl-C, SIGTERM, SIGHUP or SIGUSR2)")
        write_csvs(final=True, stopping=True)
        print(yellow(bold(f"\n⚠ Interrupted after {len(query_outcomes())} experiments; "
                           "their timings are recorded.")))
        finish_interrupted(run_dir, can_commit=not sel.scratch_results and not sel.no_commit)
        sys.exit(130)
    except Exception as exc:
        shutil.rmtree(STATE.scratch_dir, ignore_errors=True)
        append_interrupted(env_log, started, len(query_outcomes()), f"{type(exc).__name__}: {exc}")
        write_csvs(final=True, stopping=True)
        # No question asked: a crash is a bug to look at, not a decision, so
        # the directory stays put, uncommitted, with what it had recorded.
        marked = mark_run_dir(run_dir, CRASHED_SUFFIX)
        print(yellow(bold(f"\n⚠ Crashed after {len(query_outcomes())} experiments; their timings "
                           f"are in {marked}{os.sep}")))
        raise
    finally:
        shutil.rmtree(STATE.scratch_dir, ignore_errors=True)

    write_csvs(final=True)

    if STATE.mismatch_log_blocks:
        with open(run_dir / "mismatches.log", "w") as f:
            f.write("\n".join(STATE.mismatch_log_blocks))

    if n_mismatches:
        verb, noun = ("has", "section") if n_mismatches == 1 else ("have", "sections")
        print(red(bold(f"⚠ {n_mismatches} {noun} {verb} mismatched output across engines "
                        f"(see {run_dir / 'mismatches.log'}).")))
    else:
        print(green(bold("✓ All comparable outputs matched across engines.")))
    if n_asymmetric:
        print(red(bold(f"⚠ {n_asymmetric} query and engine pair(s) produced different row counts on the two "
                        f"orientations of an instance (see {run_dir / 'mismatches.log'}).")))

    # Whether the engines agreed and whether they all ran are different facts:
    # a run where an engine never produced a number would otherwise read like
    # a clean pass.
    outcomes = query_outcomes()
    no_output = {v: outcomes.count(v) for v in NO_OUTPUT_VALUES}
    n_missing = sum(no_output.values())
    if n_missing:
        detail = ", ".join(f"{n} {v}" for v, n in no_output.items() if n)
        print(yellow(bold(f"⚠ {len(outcomes) - n_missing} of {len(outcomes)} experiments produced "
                           f"output ({detail}).")))
    else:
        print(green(bold(f"✓ All {len(outcomes)} experiments produced output.")))
    if dirty:
        print(yellow(bold(f"⚠ Not known to be reproducible: {format_dirty(dirty)}.")))
    append_completion(env_log, started, len(outcomes), n_mismatches, no_output)
    print_run_dir(run_dir)
    if sel.scratch_results:
        print(dim("(not committed: --results-dir is a throwaway run)"))
    elif not sel.no_commit and commit_run_dir(run_dir):
        push_run_dir(run_dir)
