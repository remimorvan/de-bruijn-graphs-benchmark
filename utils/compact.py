"""Compacts a SQLite file in place: packed pages, 16 KiB by default.

Usage: python utils/compact.py <file> [--page-size N]
Needs about twice the file's size in free disk space while it runs (a
rollback journal next to it, a copy in TMPDIR).
"""

import argparse
import sqlite3
from contextlib import closing
from pathlib import Path

DEFAULT_PAGE_SIZE = 16384


def compact_sqlite(path: Path | str, page_size: int = DEFAULT_PAGE_SIZE) -> None:
    """Rewrites the SQLite file at `path` in place, packed, with `page_size`-byte pages."""
    if page_size < 512 or page_size > 65536 or page_size & (page_size - 1):
        raise ValueError(f"page size must be a power of two in [512, 65536], not {page_size}")
    with closing(sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=rw", uri=True)) as conn:
        if conn.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal":
            raise ValueError(f"{path} is in WAL mode, where the page size cannot change")
        conn.execute(f"PRAGMA page_size = {page_size}")
        conn.execute("VACUUM")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Compacts a SQLite file in place.")
    parser.add_argument("path", type=Path)
    parser.add_argument("--page-size", type=int, default=DEFAULT_PAGE_SIZE)
    args = parser.parse_args()
    compact_sqlite(args.path, args.page_size)
