import argparse
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from utils.duckpgq_runtime import DUCKDB_VERSION, EXTENSION_VERSION, binary_hash, connect


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("database", nargs="?", default=":memory:")
    parser.add_argument("--version", action="store_true")
    parser.add_argument("--settings", action="store_true")
    args = parser.parse_args()
    with connect(args.database) as connection:
        if args.version:
            print(f"DuckDB {DUCKDB_VERSION}; DuckPGQ {EXTENSION_VERSION}; Python {sys.version.split()[0]}")
        elif args.settings:
            values = {key: connection.execute(f"SELECT current_setting('{key}')").fetchone()[0]
                      for key in ("memory_limit", "threads", "temp_directory", "allow_unsigned_extensions")}
            values.update(database=args.database, read_only=args.database != ":memory:",
                          duckdb=DUCKDB_VERSION, duckpgq=EXTENSION_VERSION,
                          extension_sha256=binary_hash(), python=sys.version.split()[0])
            print(json.dumps(values, sort_keys=True))
        else:
            result = connection.execute(sys.stdin.read())
            writer = csv.writer(sys.stdout, lineterminator="\n")
            while rows := result.fetchmany(8192):
                writer.writerows(rows)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"{type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(1)
