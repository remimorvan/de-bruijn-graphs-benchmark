import argparse
from contextlib import contextmanager
from typing import Iterator
import csv
import hashlib
import json
import os
import shutil
import signal
import sys
import tempfile
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from utils.tigergraph import (FORMAT_VERSION, IMAGE, ROOT, TigerGraphError, TigerGraphServer, gsql_files,
                             query_sources, remove_export)
from utils.tigergraph_query import request


def prepare_input(csv_dir: Path, target: Path, names: tuple[str, ...]) -> dict[str, int]:
    target.mkdir()
    counts = {}
    csv.field_size_limit(sys.maxsize)
    for name in names:
        count = 0
        with (csv_dir / f"{name}.csv").open(newline="") as source, \
             (target / f"{name}.jsonl").open("w") as out:
            reader = csv.reader(source)
            header = next(reader)
            for row in reader:
                if len(row) != len(header):
                    raise TigerGraphError(f"malformed {name}.csv row {count + 2}")
                out.write(json.dumps({f"c{i}": value for i, value in enumerate(row)}, ensure_ascii=False) + "\n")
                count += 1
        counts[name] = count
    return counts


def restore_escaped_strings(csv_dir: Path, server: TigerGraphServer) -> None:
    mapping = {"nodes": ("Unitigs", (None, "sequence")),
               "annotation_names": ("Annotations", (None, "kind", "name", "fullname")),
               "color_names": ("Colours", (None, "name"))}
    for name, (vertex_type, attributes) in mapping.items():
        pending = {}
        with (csv_dir / f"{name}.csv").open(newline="") as stream:
            reader = csv.reader(stream)
            next(reader)
            for row in reader:
                updates = {attribute: {"value": value} for attribute, value in zip(attributes, row)
                           if attribute is not None and any(c in '\\"' or ord(c) < 32 for c in value)}
                if updates:
                    pending[row[0]] = updates
                if len(pending) >= 1000:
                    upsert_strings(server, vertex_type, pending)
                    pending = {}
        if pending:
            upsert_strings(server, vertex_type, pending)


def upsert_strings(server: TigerGraphServer, vertex_type: str, values: dict) -> None:
    payload = json.dumps({"vertices": {vertex_type: values}}).encode()
    req = urllib.request.Request(server.uri + "/graph/DBG", data=payload,
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=120) as response:
        reply = json.load(response)
    if reply.get("error") is not False or reply.get("results", [{}])[0].get("accepted_vertices") != len(values):
        raise TigerGraphError(f"TigerGraph string restoration failed: {reply}")


@contextmanager
def oom_as_memory_error(server: TigerGraphServer) -> Iterator[None]:
    """Turns a failure after which the container counts an OOM kill into one that says so,
    which full mode's failure_status records as OOM."""
    try:
        yield
    except Exception as exc:
        if server.oom_killed():
            raise TigerGraphError(f"out of memory: the OOM killer killed a process of the export's container ({exc})") from exc
        raise


def export(graph: str, db_dir: Path) -> Path:
    csv_dir = db_dir / f"{graph}_csv"
    destination = db_dir / f"{graph}.tigergraph"
    if destination.exists():
        raise TigerGraphError(f"export already exists: {destination}")
    required = ("nodes", "states", "state_unitigs", "signed_edges", "annotation_names",
                "annotations", "color_names", "colors", "graph_info")
    fingerprints = {}
    for name in required:
        csv_source = csv_dir / f"{name}.csv"
        with csv_source.open("rb") as stream:
            fingerprints[name] = hashlib.file_digest(stream, "sha256").hexdigest()
    work = Path(tempfile.mkdtemp(prefix=f".{graph}.tigergraph.", dir=db_dir))
    try:
        print("preparing the CSVs", flush=True)
        counts = prepare_input(csv_dir, work / "input", required)
        print("starting the container", flush=True)
        server = TigerGraphServer(work, initialise=True, csv_dir=work / "input")
        with server, oom_as_memory_error(server):
            print("loading the CSVs", flush=True)
            loaded = server.gsql((ROOT / "export_dbs/templates/csv_to_tigergraph.gsql").read_text())
            print(loaded, flush=True)
            if "LOAD SUCCESSFUL" not in loaded:
                raise TigerGraphError("TigerGraph did not confirm successful loading")
            print("restoring escaped strings", flush=True)
            restore_escaped_strings(csv_dir, server)
            print("checking the counts", flush=True)
            source = (ROOT / "export_dbs/templates/verify_tigergraph.gsql").read_text()
            reply = request(server.gsql_uri, "dbgbench_counts", {}, 120, source)
            if reply.get("error") is not False or reply.get("results") != [counts]:
                raise TigerGraphError(f"TigerGraph load count mismatch: expected {counts}, got {reply}")
            print("installing the queries", flush=True)
            source = "\n".join(path.read_text() for path in gsql_files())
            print(server.gsql("USE GRAPH DBG\n" + source + "\nINSTALL QUERY ALL\n", timeout=1200), flush=True)
            version = server.exec("/home/tigergraph/tigergraph/app/cmd/gadmin", "version")
            manifest = {"format": FORMAT_VERSION, "image": IMAGE, "queries": query_sources(), "csv_sha256": fingerprints,
                        "version": version, "graph": graph, "counts": counts}
        shutil.rmtree(work / "input")
        (work / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
        work.rename(destination)
        return destination
    finally:
        if work.exists():
            try:
                remove_export(work)
            except TigerGraphError as exc:
                print(f"TigerGraph export: could not remove {work}: {exc}", file=sys.stderr)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("graph")
    args = parser.parse_args()
    if not args.graph or any(c not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-"
                             for c in args.graph) or args.graph in (".", ".."):
        parser.error("invalid graph name")
    for signum in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(signum, lambda *_: sys.exit(130))
    db_dir = Path(os.environ.get("DBG_DBS_DIR", ROOT / "dbs")).resolve()
    try:
        print(export(args.graph, db_dir))
    except (TigerGraphError, OSError) as exc:
        sys.exit(f"TigerGraph export: {exc}")


if __name__ == "__main__":
    main()
