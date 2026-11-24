#!/usr/bin/env python3
"""
Loads the RDF export of a DBG (export_rdf.py, from dbs/<db_name>.sqlite) into
the Virtuoso database dbs/<db_name>.virtuoso/.
Takes as input the name of the DBG. Needs install/virtuoso.sh to have run.
"""

import re
import shutil
import signal
import sys
import tempfile
from pathlib import Path
from types import FrameType
from typing import NoReturn

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from export_rdf import process_db
from utils.resource_cap import MemoryProbeError, available_memory_mb
from utils.rdf_to_from_raw_data import BASE_IRI
from utils.run_state import db_dir
from utils.virtuoso_server import EXPORT_BUFFER_SHARE, VirtuosoError, VirtuosoServer, memory_for

# the named graph the triples go into; the queries, with no FROM, read every graph
GRAPH_IRI = BASE_IRI + "graph"

def export(dbname: str, dbs: Path, from_nt: str = None) -> Path:
    """Builds dbs/<dbname>.virtuoso/ in a work directory of dbs/, then moves it into place."""
    sqlite_file = dbs / f"{dbname}.sqlite"
    if not sqlite_file.exists():
        raise VirtuosoError(f"missing {sqlite_file}")
    work = Path(tempfile.mkdtemp(prefix=f".{dbname}.virtuoso.", dir=dbs))
    try:
        if not from_nt:
            process_db(dbname, sqlite_file, work)
        else:
            (work / f"{dbname}.nt").symlink_to(Path(from_nt).resolve())
        data = work / "db"
        data.mkdir()
        server = VirtuosoServer(data, memory=memory_for(available_memory_mb(), EXPORT_BUFFER_SHARE),
                                dirs_allowed=(work,),
                                work_parent=work)
        with server:
            loaded = server.query(f"ld_dir('{work.resolve()}', '{dbname}.nt', '{GRAPH_IRI}');\n"
                                  "rdf_loader_run();\ncheckpoint;\n", timeout_s=None)
            if loaded.returncode != 0:
                raise VirtuosoError(f"loading failed:\n{loaded.stdout}{loaded.stderr}")
            failed = server.query("select ll_file, ll_error from DB.DBA.LOAD_LIST where ll_error is not null;")
            if failed.returncode != 0 or failed.stdout.strip():
                raise VirtuosoError(f"loading failed:\n{failed.stdout}{failed.stderr}")
        dest = dbs / f"{dbname}.virtuoso"
        if dest.exists():
            shutil.rmtree(dest)
        data.rename(dest)
        return dest
    finally:
        shutil.rmtree(work, ignore_errors=True)


def stop(signum: int, frame: FrameType | None) -> NoReturn:
    for ignored in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(ignored, signal.SIG_IGN)
    sys.exit(128 + signum)


def main() -> None:
    if len(sys.argv) < 2:
        sys.exit(f"Usage: {sys.argv[0]} <db_name> [--path-to-nt <path>]")
    dbname = sys.argv[1]
    if not re.fullmatch(r"[A-Za-z0-9._-]+", dbname):
        sys.exit(f"{sys.argv[0]}: invalid graph name '{dbname}' (letters, digits, '.', '_', '-' only)")

    path_to_nt = None
    if len(sys.argv) == 4 and sys.argv[2] == "--path-to-nt":
        path_to_nt = Path(sys.argv[3])
        if not path_to_nt.exists():
            sys.exit(f"{sys.argv[0]}: .nt file not found: {path_to_nt}")
        if not path_to_nt.is_file():
            sys.exit(f"{sys.argv[0]}: {path_to_nt} is not a file")
    elif len(sys.argv) > 2:
        sys.exit(f"Usage: {sys.argv[0]} <db_name> [--path-to-nt <path>]")

    for signum in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(signum, stop)
    try:
        export(dbname, db_dir(), path_to_nt)
    except (VirtuosoError, MemoryProbeError) as exc:
        sys.exit(f"{sys.argv[0]}: {exc}")


if __name__ == "__main__":
    main()
