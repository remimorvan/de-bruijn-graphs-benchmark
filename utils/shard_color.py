"""Colours a vizitig graph with one colour per file of a folder -- the graph
`vizitig color GRAPH --folder FOLDER` would produce -- by colouring s copies
of the graph in parallel, each with a share of the files, then merging them.
With --manifest, the files and colour names come from a manifest instead,
as with `vizitig color GRAPH --csv_file MANIFEST`.

Usage (from code/, with the vizitig venv active):
    python -m utils.shard_color GRAPH (FOLDER | --manifest MANIFEST)
        --shards s --workdir DIR [--vizitig-dir SRC] [--out NAME]

MANIFEST has one line per colour: a file's path, a tab, the colour's name.

GRAPH is read from SRC (default: $VIZITIG_DIR, else ~/.vizitig) and left
untouched; the coloured graph is written to SRC as NAME (default:
GRAPH_colored). DIR holds the shards, their logs, and timings.json.

vizitig keys a colour by its metadata offset (key = -(offset + 10)), and
offsets are assigned in insertion order, so every shard numbers its colours
from the same offsets: the merge registers the other shards' colours in
shard 0's graph, then copies their node_data1 rows with the keys remapped.
The merge writes without journal or fsync, and rebuilds node_data1's
(key, value) index after the row copy.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

VIZITIG = Path(sys.executable).parent / "vizitig"


def vizitig_env(vizitig_dir: Path) -> dict[str, str]:
    return {**os.environ, "VIZITIG_DIR": str(vizitig_dir)}


COLOUR_WORK_MEM = 2 << 30


def colour_env(vizitig_dir: Path, shards: int) -> dict[str, str]:
    env = vizitig_env(vizitig_dir)
    env.setdefault("VIZITIG_WORK_MEM", str(COLOUR_WORK_MEM))
    env.setdefault("VIZITIG_PROC_NUMBER", str(max(1, (os.cpu_count() or 1) // shards)))
    return env


def copy_graph(src: Path, dst: Path, graph: str) -> None:
    """dst: a fresh vizitig dir holding a copy of src's `graph` (db + kmer index)."""
    (dst / "data").mkdir(parents=True)
    (dst / "log").mkdir()
    shutil.copy2(src / "data" / f"{graph}.db", dst / "data" / f"{graph}.db")
    shutil.copytree(src / "index" / graph, dst / "index" / graph)


def installed(vizitig_dir: Path, graph: str) -> tuple[Path, Path]:
    """The two paths a graph occupies in a vizitig dir: db and kmer index."""
    return vizitig_dir / "data" / f"{graph}.db", vizitig_dir / "index" / graph


def graph_size(vizitig_dir: Path, graph: str) -> int:
    db, index = installed(vizitig_dir, graph)
    return db.stat().st_size + sum(
        f.stat().st_size for f in index.rglob("*") if f.is_file()
    )


def require_free(target: Path, need: int, what: str) -> None:
    """Refuses to go on unless the filesystem holding `target` has `need`
    bytes free. `target` need not exist yet."""
    anchor = next(p for p in (target, *target.parents) if p.exists())
    free = shutil.disk_usage(anchor).free
    if need > free:
        sys.exit(
            f"{target} has {free / 1e9:.1f} GB free; {what} needs "
            f"{need / 1e9:.1f} GB"
        )


def half_ram_kib() -> int:
    """Half the physical memory, in KiB."""
    return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") // 2048


def require_space(src: Path, work: Path, graph: str, shards: int) -> None:
    """Refuses to start unless `work` can hold a copy of `graph` per shard.
    A floor: colouring grows each copy."""
    require_free(
        work,
        shards * graph_size(src, graph),
        f"{shards} shards of {graph}",
    )


def colour_offsets(
    vizitig_dir: Path, graph: str, register: Sequence[str] = ()
) -> dict[str, int]:
    """{colour id: offset} of `graph`, after adding the colours `register`.
    Run in a subprocess: vizitig binds VIZITIG_DIR at import time."""
    out = subprocess.run(
        [sys.executable, "-m", "utils.shard_color", "_offsets", graph],
        input=json.dumps(list(register)),
        capture_output=True,
        text=True,
        env=vizitig_env(vizitig_dir),
        check=True,
    )
    return json.loads(out.stdout.strip().splitlines()[-1])


def _offsets_main(graph: str) -> None:
    from vizitig.info import get_graph  # type: ignore[import-untyped]
    from vizitig.types import Color  # type: ignore[import-untyped]

    G = get_graph(graph)
    register = json.loads(sys.stdin.read())
    if register:
        G.metadata.add_iterative_metadatas(
            [Color(id=c, description="") for c in register]
        )
    print(json.dumps({c.id: c.offset for c in G.metadata.get_all_by_type("Color")}))


def key(offset: int) -> int:
    return -(offset + 10)


def run(args: argparse.Namespace) -> dict[str, Any]:
    src = Path(args.vizitig_dir).expanduser().resolve()
    work = Path(args.workdir).resolve()
    out_name = args.out or f"{args.graph}_colored"
    if args.shards < 1:
        sys.exit(f"--shards must be at least 1, got {args.shards}")
    for missing in installed(src, args.graph):
        if not missing.exists():
            sys.exit(f"{missing} does not exist")
    for existing in installed(src, out_name):
        if existing.exists():
            sys.exit(f"{existing} already exists")
    require_space(src, work, args.graph, args.shards)
    work.mkdir(parents=True)
    t: dict[str, Any] = {}

    # shard i colours files[i::s]: under its own name, via symlinks, or under
    # its manifest name, via its own manifest
    t0 = time.time()
    if args.manifest:
        files = [
            (Path(path).resolve(), name)
            for path, name in (
                line.rstrip("\n").split("\t") for line in open(args.manifest) if line.strip()
            )
        ]
    else:
        files = [
            (p, p.name)
            for p in sorted(Path(args.folder).resolve().iterdir())
            if p.is_file()
        ]
    seen: set[str] = set()
    for _, name in files:
        if name in seen:
            sys.exit(f"colour {name!r} is given twice")
        seen.add(name)
    shards = [work / f"shard_{i}" for i in range(args.shards)]
    for i, shard in enumerate(shards):
        copy_graph(src, shard / "vizitig", args.graph)
        if args.manifest:
            (shard / "manifest.tsv").write_text(
                "".join(f"{f}\t{name}\t\n" for f, name in files[i :: args.shards])
            )
        else:
            (shard / "files").mkdir()
            for f, name in files[i :: args.shards]:
                (shard / "files" / name).symlink_to(f)
    t["prepare_s"] = time.time() - t0

    t0 = time.time()
    procs = []
    for shard in shards:
        log = open(shard / "color.log", "w")
        procs.append(
            (
                shard,
                log,
                time.time(),
                subprocess.Popen(
                    [
                        str(VIZITIG),
                        "color",
                        args.graph,
                        *(
                            ["--csv_file", str(shard / "manifest.tsv")]
                            if args.manifest
                            else ["--folder", str(shard / "files")]
                        ),
                    ],
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    env=colour_env(shard / "vizitig", args.shards),
                ),
            )
        )
    t["shard_colour_s"] = [0.0] * len(procs)
    running = set(range(len(procs)))
    while running:
        for i in sorted(running):
            shard, log, start, p = procs[i]
            if p.poll() is None:
                continue
            running.discard(i)
            if p.returncode != 0:
                for *_, other in procs:
                    if other.poll() is None:
                        other.terminate()
                for _, other_log, _, other in procs:
                    try:
                        other.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        other.kill()
                        other.wait()
                    other_log.close()
                sys.exit(f"colouring failed, see {shard / 'color.log'}")
            log.close()
            t["shard_colour_s"][i] = time.time() - start
        if running:
            time.sleep(1)
    t["colour_s"] = time.time() - t0

    # merged graph = shard 0's result, plus every other shard's colours
    t0 = time.time()
    merged = work / "merged"
    require_free(
        work,
        sum(graph_size(s / "vizitig", args.graph) for s in shards[1:])
        - (args.shards - 1) * graph_size(src, args.graph),
        f"the merge of {args.shards} coloured shard(s)",
    )
    shard_offsets = [colour_offsets(s / "vizitig", args.graph) for s in shards]
    for i, (s, offs) in enumerate(zip(shards, shard_offsets)):
        if len(offs) != len(files[i :: args.shards]):
            sys.exit(f"{s}: {len(offs)} colours for {len(files[i :: args.shards])} files")
    distinct = {c for offs in shard_offsets for c in offs}
    if len(distinct) != len(files):
        sys.exit(f"{len(distinct)} colour names for {len(files)} files: two colours have the same name")
    os.rename(shards[0] / "vizitig", merged)
    others = [c for offs in shard_offsets[1:] for c in offs]
    merged_offsets = colour_offsets(merged, args.graph, register=others)
    t["register_s"] = time.time() - t0

    t0 = time.time()
    # no journal, no fsync: a merge cut short stays in the workdir, never installed; SQLite's sort spills go there too
    db = sqlite3.connect(merged / "data" / f"{args.graph}.db")
    db.execute("PRAGMA temp_store_directory = '{}'".format(str(work).replace("'", "''")))
    db.execute("PRAGMA journal_mode = OFF")
    db.execute("PRAGMA synchronous = OFF")
    db.execute(f"PRAGMA cache_size = -{half_ram_kib()}")
    # node_data1's explicit indexes, recreated after the row copy
    indexes = db.execute("""
        SELECT name, sql FROM sqlite_master
        WHERE type = 'index' AND tbl_name = 'node_data1' AND sql IS NOT NULL""").fetchall()
    for name, _ in indexes:
        db.execute(f'DROP INDEX "{name}"')
    db.execute("CREATE TEMP TABLE keymap (old INTEGER PRIMARY KEY, new INTEGER)")
    for s, offs in zip(shards[1:], shard_offsets[1:]):
        db.execute("DELETE FROM keymap")
        db.executemany(
            "INSERT INTO keymap VALUES (?, ?)",
            [(key(o), key(merged_offsets[c])) for c, o in offs.items()],
        )
        db.execute(
            "ATTACH ? AS shard", (str(s / "vizitig" / "data" / f"{args.graph}.db"),)
        )
        db.execute("""
            INSERT INTO node_data1 (name, key, value)
            SELECT n.name, keymap.new, n.value
            FROM shard.node_data1 AS n JOIN keymap ON keymap.old = n.key
            ORDER BY n.name, keymap.new""")
        db.commit()
        db.execute("DETACH shard")
    t["copy_rows_s"] = time.time() - t0

    t0 = time.time()
    db.execute("PRAGMA threads = 8")
    for _, sql in indexes:
        db.execute(sql)
    db.commit()
    db.close()
    t["index_s"] = time.time() - t0

    t0 = time.time()
    if out_name != args.graph:
        subprocess.run(
            [str(VIZITIG), "rename", args.graph, out_name],
            env=vizitig_env(merged),
            check=True,
            capture_output=True,
        )
    for existing in installed(src, out_name):
        if existing.exists():
            sys.exit(f"{existing} appeared while the run was in progress")
    if os.stat(merged).st_dev != os.stat(src).st_dev:
        require_free(src, graph_size(merged, out_name), f"the coloured graph {out_name}")
    (src / "index").mkdir(exist_ok=True)
    shutil.move(merged / "index" / out_name, src / "index" / out_name)
    shutil.move(merged / "data" / f"{out_name}.db", src / "data" / f"{out_name}.db")
    t["finalize_s"] = time.time() - t0

    t["total_s"] = sum(
        v for k, v in t.items() if k.endswith("_s") and k != "shard_colour_s"
    )
    t.update(shards=args.shards, files=len(files), colours=len(merged_offsets))
    (work / "timings.json").write_text(json.dumps(t, indent=2))
    return t


def main() -> None:
    if len(sys.argv) > 1 and sys.argv[1] == "_offsets":
        return _offsets_main(sys.argv[2])
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("graph")
    p.add_argument(
        "folder",
        nargs="?",
        help="one colour per file, named as `vizitig color --folder` names it",
    )
    p.add_argument("--manifest", help="one colour per line: file path, tab, colour name")
    p.add_argument("--shards", type=int, required=True)
    p.add_argument("--workdir", required=True, help="must not exist")
    p.add_argument("--vizitig-dir", default=os.environ.get("VIZITIG_DIR", "~/.vizitig"))
    p.add_argument("--out", help="name of the coloured graph (default: GRAPH_colored)")
    args = p.parse_args()
    if (args.folder is None) == (args.manifest is None):
        p.error("give either FOLDER or --manifest")
    print(json.dumps(run(args), indent=2))


if __name__ == "__main__":
    main()
