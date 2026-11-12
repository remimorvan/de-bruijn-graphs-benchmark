"""
Builds <db_name>_signed.sqlite, the signed graph of <db_name>.sqlite (see
utils/signed_graph.py) with its nodes' data, next to it, or from <sqlite_path>
into <output_path> if given. export_all.sh then moves it into dbs/, where the
.py queries read it (utils/vzgraph.py's SignedSqliteGraph).
"""
import os
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from utils.compact import compact_sqlite
from utils.engines import SIGNED_SQLITE_SUFFIX

from vizitig.env_var import VIZITIG_DIR  # type: ignore[import-untyped]

if len(sys.argv) not in (2, 4):
    raise SyntaxError(f"Usage: python3 {sys.argv[0]} <database_name> [<sqlite_path> <output_path>]")
db_name = sys.argv[1]
data_dir = VIZITIG_DIR / "data"
sqlite_path = Path(sys.argv[2]) if len(sys.argv) == 4 else data_dir / f"{db_name}.sqlite"
output_path = Path(sys.argv[3]) if len(sys.argv) == 4 else data_dir / f"{db_name}{SIGNED_SQLITE_SUFFIX}"
if not sqlite_path.exists():
    raise FileNotFoundError(sqlite_path)
partial_path = output_path.with_name(f"{output_path.name}.partial")
partial_path.unlink(missing_ok=True)

try:
    with sqlite3.connect(partial_path) as db_connector:
        cur = db_connector.cursor()
        cur.execute("ATTACH DATABASE ? AS src", (f"{sqlite_path.resolve().as_uri()}?mode=ro",))
        cur.execute("""
            CREATE TABLE nodes (
                node INTEGER NOT NULL PRIMARY KEY,
                sequence TEXT NOT NULL
            )""")
        cur.execute("INSERT INTO nodes SELECT node, sequence FROM src.nodes")
        cur.execute("CREATE INDEX nodes_length ON nodes (node, length(sequence))")
        # The edge u -> v with signs (l, r) is the edge (u, l) -> (v, r) between
        # states 2 * node + (0 for '+', 1 for '-').
        cur.execute("""
            CREATE TABLE signed_edges (
                source INTEGER NOT NULL,
                target INTEGER NOT NULL,
                PRIMARY KEY (source, target)
            ) WITHOUT ROWID""")
        cur.execute("""
            INSERT INTO signed_edges
                SELECT 2 * source + (leftsign = -1), 2 * target + (rightsign = -1)
                FROM src.edges""")
        cur.execute("CREATE INDEX signed_edges_target ON signed_edges (target, source)")
        cur.execute("""
            CREATE TABLE color_names (
                id INTEGER NOT NULL PRIMARY KEY,
                name TEXT NOT NULL UNIQUE
            )""")
        cur.execute("INSERT INTO color_names SELECT id, name FROM src.color_names")
        cur.execute("""
            CREATE TABLE colors (
                node INTEGER NOT NULL REFERENCES nodes(node),
                colorid INTEGER NOT NULL REFERENCES color_names(id),
                abundance INTEGER NOT NULL CHECK (abundance <> 0),
                PRIMARY KEY (node, colorid)
            ) WITHOUT ROWID""")
        cur.execute("INSERT INTO colors SELECT node, colorid, abundance FROM src.colors")
        cur.execute("""
            CREATE TABLE annotation_names (
                id INTEGER NOT NULL PRIMARY KEY,
                type TEXT NOT NULL,
                name TEXT NOT NULL,
                fullname TEXT NOT NULL UNIQUE
            )""")
        cur.execute("INSERT INTO annotation_names SELECT id, type, name, fullname FROM src.annotation_names")
        cur.execute("""
            CREATE TABLE annotations (
                node INTEGER NOT NULL REFERENCES nodes(node),
                annotationid INTEGER NOT NULL REFERENCES annotation_names(id),
                PRIMARY KEY (node, annotationid)
            ) WITHOUT ROWID""")
        cur.execute("INSERT INTO annotations SELECT node, annotationid FROM src.annotations")
        cur.execute("CREATE INDEX annotations_annotation ON annotations (annotationid, node)")
        cur.execute("""
            CREATE TABLE graph_info (
                name TEXT NOT NULL PRIMARY KEY,
                k INTEGER NOT NULL
            )""")
        cur.execute("INSERT INTO graph_info SELECT name, k FROM src.graph_info")
        db_connector.commit()
        cur.execute("DETACH DATABASE src")
        cur.execute("ANALYZE")
        db_connector.commit()
    db_connector.close()
except BaseException:
    partial_path.unlink(missing_ok=True)
    raise

# 16 KiB pages, like the .sqlite. A failure only warns.
try:
    compact_sqlite(partial_path)
except (sqlite3.Error, OSError, ValueError) as e:
    print(f"Warning: {output_path} is kept uncompacted: {e}", file=sys.stderr)
os.replace(partial_path, output_path)
