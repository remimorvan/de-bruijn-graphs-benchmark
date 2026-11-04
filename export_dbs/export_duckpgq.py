import argparse
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from utils.duckpgq_runtime import connect


def export(source: Path, target: Path) -> None:
    if target.exists():
        raise FileExistsError(f"refusing to replace existing export: {target}")
    if not source.is_file():
        raise FileNotFoundError(source)
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=f".{target.name}.", dir=target.parent) as work:
        temporary = Path(work) / target.name
        shutil.copyfile(source, temporary)
        with connect(str(temporary), read_only=False) as connection:
            row = connection.execute("SELECT count(*), min(k) FROM graph_info").fetchone()
            if row is None or row[0] != 1 or row[1] < 1:
                raise ValueError("expected exactly one positive graph_info.k")
            invalid = connection.execute("SELECT count(*) FROM nodes WHERE length(sequence) < (SELECT k FROM graph_info)").fetchone()
            if invalid is None or invalid[0]:
                raise ValueError("unitig length smaller than k: unsupported weighted graph")
            connection.execute(Path(__file__).with_name("templates").joinpath("duckdb_to_duckpgq.sql").read_text())
        os.link(temporary, target)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("graph")
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9._-]+", args.graph):
        parser.error("invalid graph name")
    directory = Path(os.environ.get("DBG_DBS_DIR", Path(__file__).resolve().parent.parent / "dbs"))
    export(directory / f"{args.graph}.duckdb", directory / f"{args.graph}.duckpgq")


if __name__ == "__main__":
    main()
