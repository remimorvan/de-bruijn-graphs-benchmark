"""
Builds <db_name>.sqlite from the vizitig graph: copies `nodes` (with their
sequences) and `edges`, then derives `color_names`, `colors`,
`annotation_names`, `annotations` and `graph_info`. See docs/engines.md for
the column list.
"""
from pathlib import Path
import sqlite3
import sys
import time
from vizitig.info import get_graph  # type: ignore[import-untyped]
from vizitig.env_var import VIZITIG_DIR  # type: ignore[import-untyped]

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from utils.compact import compact_sqlite

if len(sys.argv) != 2:
    raise SyntaxError(f"Usage: python3 {sys.argv[0]} <database_name>")

STARTED = time.perf_counter()
db_name = sys.argv[1]
path_to_vz_db: Path = VIZITIG_DIR/"data"/f"{db_name}.db"
path_to_db: Path = VIZITIG_DIR/"data"/f"{db_name}.sqlite"

graph = get_graph(db_name)

# Compute the mapping between color names and their key (id).
colors_name = [c.id for c in graph.metadata.get_all_by_type("Color")]

def get_key_color(name: str) -> int:
    return graph.schema.nodes.get("key").encode(
        graph.metadata.get_metadata("Color", name)
    )

colors = [(get_key_color(name), name) for name in colors_name]


def connect(vz: bool = True) -> tuple[sqlite3.Connection, sqlite3.Cursor]:
    """A connection to the export, with the vizitig graph attached read-only as `vz`."""
    conn = sqlite3.connect(Path(path_to_db).absolute().as_uri(), uri=True)
    cur = conn.cursor()
    if vz:
        cur.execute("ATTACH DATABASE ? AS vz", (f"{path_to_vz_db.absolute().as_uri()}?mode=ro",))
    return conn, cur


def timed(cur: sqlite3.Cursor, step: str, sql: str) -> None:
    """Runs `sql`, then prints the step's time, for the export log."""
    start = time.perf_counter()
    cur.execute(sql)
    print(f"{step}: {time.perf_counter() - start:.1f} s", flush=True)


# Every other metadata type -- Exon, Gene, Transcript, CDS, ... -- is stored in
# node_data exactly like a color, under its own key; only Color goes to
# `colors`. `annotation_names` lists the rest, and
# `annotations` holds one row per (node, annotation) pair.
annotation_types = [t for t in graph.metadata.types_list if t != "Color"]

# (fullname, type, name, key), in fullname order.
annotations = sorted(
    (f"{meta.type}({meta.id})", meta.type, str(meta.id), graph.schema.nodes.get("key").encode(meta))
    for annotation_type in annotation_types
    for meta in graph.metadata.get_all_by_type(annotation_type)
)


# Create the SQLite database
# (this way the original Vizitig database is left unchanged)
print(f"metadata: {time.perf_counter() - STARTED:.1f} s", flush=True)
db_connector, cur = connect()
with db_connector:
    cur.execute("""
        CREATE TABLE nodes (
            node INTEGER NOT NULL PRIMARY KEY,
            sequence TEXT NOT NULL
        )""")
    # A node's sequence is its node_data1 row with key -1. LEFT JOIN, so a
    # node without one fails the NOT NULL constraint instead of being dropped.
    timed(cur, "nodes", """
        INSERT INTO nodes
            SELECT nodes1.name, node_data1.value
            FROM nodes1
                LEFT JOIN node_data1
                    ON node_data1.name = nodes1.name AND node_data1.key = -1
    """)
    # Covers the node-only reads and the sequence lengths, without the sequences.
    timed(cur, "index nodes_length", "CREATE INDEX nodes_length ON nodes (node, length(sequence))")
    cur.execute("""
        CREATE TABLE edges (
            source INTEGER NOT NULL REFERENCES nodes(node),
            target INTEGER NOT NULL REFERENCES nodes(node),
            leftsign INTEGER NOT NULL CHECK (leftsign IN (-1, 1)),
            rightsign INTEGER NOT NULL CHECK (rightsign IN (-1, 1)),
            PRIMARY KEY (source, target)
        ) WITHOUT ROWID""")
    # `leftsign`/`rightsign` encode the strand orientation ('--', '-+', '+-',
    # '++') that vizitig records when the graph is built with `vizitig create
    # --edge-annotation`: each is 1 for '+' and -1 for '-'. The raw pair lives
    # in edge_data1, JSON-encoded, so both the key and the value are stored
    # *with* their double quotes ('"sign"', '"++"'); TRIM strips them, and
    # substr(...,1,1)/substr(...,2,1) split the two-character pair.
    # LEFT JOIN, so a graph built without --edge-annotation fails the NOT NULL
    # constraints instead of silently dropping every edge.
    timed(cur, "edges", """
        INSERT INTO edges
            SELECT edges1.source, edges1.target,
                   CASE substr(TRIM(edge_data1.value, '"'), 1, 1)
                        WHEN '+' THEN 1 WHEN '-' THEN -1 END,
                   CASE substr(TRIM(edge_data1.value, '"'), 2, 1)
                        WHEN '+' THEN 1 WHEN '-' THEN -1 END
            FROM edges1
                LEFT JOIN edge_data1
                    ON edge_data1.id = edges1.id AND edge_data1.key = '"sign"'
    """)
    # Predecessors: the primary key only finds edges by `source`.
    timed(cur, "index edges_target", "CREATE INDEX edges_target ON edges (target)")
    db_connector.commit()
db_connector.close()

# Create tables `color_names` and `colors`
db_connector, cur = connect()
with db_connector:
    # Colors are numbered from 1, in vizitig's metadata order.
    cur.execute("CREATE TABLE color_names (id INTEGER NOT NULL PRIMARY KEY, name TEXT NOT NULL UNIQUE)")
    cur.executemany("INSERT INTO color_names VALUES (?, ?)",
                    [(i, n) for i, (_, n) in enumerate(colors, start=1)])
    cur.execute("CREATE TEMP TABLE color_keys (key INT PRIMARY KEY, id INT)")
    cur.executemany("INSERT INTO color_keys VALUES (?, ?)",
                    [(k, i) for i, (k, _) in enumerate(colors, start=1)])
    # (node, colorid, abundance) for every nonzero abundance, as in node_data1.
    cur.execute("""
        CREATE TABLE colors (
            node INTEGER NOT NULL REFERENCES nodes(node),
            colorid INTEGER NOT NULL REFERENCES color_names(id),
            abundance INTEGER NOT NULL CHECK (abundance <> 0),
            PRIMARY KEY (node, colorid)
        ) WITHOUT ROWID""")
    timed(cur, "colors", """
        INSERT INTO colors
            SELECT node_data1.name, color_keys.id, CAST(node_data1.value AS INTEGER)
            FROM vz.node_data1
                JOIN color_keys ON color_keys.key = node_data1.key
            ORDER BY node_data1.name, color_keys.id
    """)
    # A graph annotated with `vizitig annotate` has one node_data1 row per
    # (node, annotation), keyed by the annotation's encoded key; the join
    # replaces that key by the annotation's id. The key table is dropped
    # again: `annotations` is the exported form, keys are vizitig-internal.
    # Annotations are numbered from 1, in `fullname` order.
    cur.execute("""
        CREATE TABLE annotation_names (
            id INTEGER NOT NULL PRIMARY KEY,
            type TEXT NOT NULL,
            name TEXT NOT NULL,
            fullname TEXT NOT NULL UNIQUE
        )""")
    cur.executemany("INSERT INTO annotation_names VALUES (?, ?, ?, ?)",
                    [(i, t, n, f) for i, (f, t, n, _) in enumerate(annotations, start=1)])
    cur.execute("CREATE TABLE annotation_keys (key INT PRIMARY KEY, id INT)")
    cur.executemany("INSERT INTO annotation_keys VALUES (?, ?)",
                    [(k, i) for i, (_, _, _, k) in enumerate(annotations, start=1)])
    cur.execute("""
        CREATE TABLE annotations (
            node INTEGER NOT NULL REFERENCES nodes(node),
            annotationid INTEGER NOT NULL REFERENCES annotation_names(id),
            PRIMARY KEY (node, annotationid)
        ) WITHOUT ROWID""")
    timed(cur, "annotations", """
        INSERT INTO annotations
            SELECT node_data1.name, annotation_keys.id
            FROM vz.node_data1
                JOIN annotation_keys ON annotation_keys.key = node_data1.key
            ORDER BY node_data1.name, annotation_keys.id
    """)
    cur.execute("DROP TABLE annotation_keys;")
    # The graph's name and k-mer size, as recorded by vizitig; a single row.
    cur.execute("""
        CREATE TABLE graph_info (
            name TEXT NOT NULL PRIMARY KEY,
            k INTEGER NOT NULL
        )""")
    cur.execute("INSERT INTO graph_info VALUES (?, ?)",
                (graph.metadata.name, graph.metadata.k))

    db_connector.commit()
db_connector.close()

# Planner statistics, so that lookups by node can use `nodes_length` and joins on
# `edges.target` `edges_target`.
db_connector, cur = connect(vz=False)
with db_connector:
    timed(cur, "analyze", "ANALYZE")
    db_connector.commit()
db_connector.close()

# Packs the file, with 16 KiB pages like the signed data graph. A failure only warns.
start = time.perf_counter()
try:
    compact_sqlite(path_to_db)
except (sqlite3.Error, OSError, ValueError) as e:
    print(f"Warning: {path_to_db} is kept uncompacted: {e}", file=sys.stderr)
print(f"compact: {time.perf_counter() - start:.1f} s", flush=True)
print(f"total: {time.perf_counter() - STARTED:.1f} s", flush=True)
