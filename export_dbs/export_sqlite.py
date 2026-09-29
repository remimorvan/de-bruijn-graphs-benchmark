"""
Builds <db_name>.sqlite from the vizitig graph: copies `nodes`/`edges`, then
derives `sequences`, `color_names`, `colors`, `colors_by_line`, `annotations`,
`graph_info`, and the `degrees_total`/`degrees_color` views. See CLAUDE.md's "Relational
schema" section for the column list.
"""
from pathlib import Path
import sqlite3
import sys
from vizitig.info import get_graph  # type: ignore[import-untyped]
from vizitig.env_var import VIZITIG_DIR  # type: ignore[import-untyped]

if len(sys.argv) != 3:
    raise SyntaxError(f"Usage: python3 {sys.argv[0]} <database_name> <color_sequence_path>")

db_name = sys.argv[1]
color_sequence_path = Path(sys.argv[2])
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

# Every other metadata type -- Exon, Gene, Transcript, CDS, ... -- is stored in
# node_data exactly like a color, under its own key; only Color goes to
# `colors`/`colors_by_line`. `annotations` carries the rest, one
# (node, "Type(id)") row per annotated node.
annotation_types = [t for t in graph.metadata.types_list if t != "Color"]

annotations = [
    (graph.schema.nodes.get("key").encode(meta), f"{meta.type}({meta.id})")
    for annotation_type in annotation_types
    for meta in graph.metadata.get_all_by_type(annotation_type)
]


# Create the SQLite database
# (this way the original Vizitig database is left unchanged)
with sqlite3.connect(Path(path_to_db)) as db_connector:
    cur = db_connector.cursor()
    cur.execute("ATTACH DATABASE ? AS vz", (str(path_to_vz_db.absolute()),))
    cur.execute("CREATE TABLE nodes (node INTEGER NOT NULL PRIMARY KEY)")
    cur.execute("INSERT INTO nodes SELECT name FROM nodes1")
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
    cur.execute("""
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
    cur.execute("CREATE TABLE node_data (name INT, key INT, value)")
    cur.execute("INSERT INTO node_data SELECT * FROM node_data1")
    db_connector.commit()

# Create tables `color_names`, `colors_by_line`, `colors` and `sequences`
with sqlite3.connect(Path(path_to_db)) as db_connector:
    cur = db_connector.cursor()
    # Colors are numbered from 1, in vizitig's metadata order.
    cur.execute("CREATE TABLE color_names (idx INTEGER NOT NULL PRIMARY KEY, name TEXT NOT NULL UNIQUE)")
    cur.executemany("INSERT INTO color_names VALUES (?, ?)",
                    [(i, n) for i, (_, n) in enumerate(colors, start=1)])
    cur.execute("CREATE TEMP TABLE color_keys (key INT PRIMARY KEY, idx INT)")
    cur.executemany("INSERT INTO color_keys VALUES (?, ?)",
                    [(k, i) for i, (k, _) in enumerate(colors, start=1)])
    # (node, colorid, abundance) for every nonzero abundance, as in node_data.
    cur.execute("""
        CREATE TABLE colors_by_line (
            node INTEGER NOT NULL REFERENCES nodes(node),
            colorid INTEGER NOT NULL REFERENCES color_names(idx),
            abundance INTEGER NOT NULL CHECK (abundance <> 0),
            PRIMARY KEY (node, colorid)
        ) WITHOUT ROWID""")
    cur.execute("""
        INSERT INTO colors_by_line
            SELECT node_data.name, color_keys.idx, CAST(node_data.value AS INTEGER)
            FROM node_data
                JOIN color_keys ON color_keys.key = node_data.key
            ORDER BY node_data.name, color_keys.idx
    """)
    # colors_array[i] (JSON, 0-based: '$[i-1]') is the abundance of color i, 0 if absent.
    cur.execute("""
        CREATE TABLE colors (
            node INTEGER NOT NULL PRIMARY KEY REFERENCES nodes(node),
            colors_array TEXT NOT NULL
        )""")
    cur.execute("""
        INSERT INTO colors
            SELECT nodes.node,
                   (SELECT json_group_array(COALESCE(colors_by_line.abundance, 0)
                                            ORDER BY color_names.idx)
                    FROM color_names
                        LEFT JOIN colors_by_line
                            ON colors_by_line.node = nodes.node
                            AND colors_by_line.colorid = color_names.idx)
            FROM nodes
    """)
    cur.execute("""
        CREATE TABLE sequences (
            node INTEGER NOT NULL PRIMARY KEY REFERENCES nodes(node),
            sequence TEXT NOT NULL
        )""")
    cur.execute("""
        INSERT INTO sequences
            SELECT name, value
            FROM node_data
            WHERE key = -1"""
    )
    # A graph annotated with `vizitig annotate` has one node_data row per
    # (node, annotation), keyed by the annotation's encoded key; the join
    # replaces that key by the annotation's label. The key table is dropped
    # again: `annotations` is the exported form, keys are vizitig-internal.
    cur.execute("CREATE TABLE annotation_keys (key INT PRIMARY KEY, annotation TEXT)")
    cur.executemany("INSERT INTO annotation_keys VALUES (?, ?)", annotations)
    cur.execute("""
        CREATE TABLE annotations (
            node INTEGER NOT NULL REFERENCES nodes(node),
            annotation TEXT NOT NULL,
            PRIMARY KEY (node, annotation)
        ) WITHOUT ROWID""")
    cur.execute("""
        INSERT INTO annotations
            SELECT node_data.name, annotation_keys.annotation
            FROM node_data
                JOIN annotation_keys ON annotation_keys.key = node_data.key
    """)
    cur.execute("DROP TABLE annotation_keys;")
    cur.execute("DROP TABLE node_data;")
    # The graph's name and k-mer size, as recorded by vizitig; a single row.
    cur.execute("""
        CREATE TABLE graph_info (
            name TEXT NOT NULL PRIMARY KEY,
            k INTEGER NOT NULL
        )""")
    cur.execute("INSERT INTO graph_info VALUES (?, ?)",
                (graph.metadata.name, graph.metadata.k))

    db_connector.commit()

# Create views `degrees_total` and `degrees_color`
with sqlite3.connect(Path(path_to_db)) as db_connector:
    cur = db_connector.cursor()
    cur.executescript((Path(__file__).parent/"templates"/"degrees_views.sql").read_text())
    db_connector.commit()

# Property-graph stage disabled: not yet ported to the current schema.
# # Create tables that will be used by Cypher to create the property graph. These tables are temporary.
# with sqlite3.connect(Path(path_to_db)) as db_connector:
#     cur = db_connector.cursor()
#     cur.execute(f"""
#         CREATE TABLE pg_unitigs AS
#         SELECT colors.*, sequences.value AS sequence
#         FROM colors NATURAL JOIN sequences;
#     """)
#     cur.execute(f"""
#         CREATE TABLE pg_to AS
#         SELECT source, target, leftsign, rightsign
#         FROM edges;
#     """)
#     # The Annotations node table: the labels themselves, one row each. The
#     # node-to-annotation relation needs no staging table -- `annotations` is
#     # already (FROM, TO)-shaped, and Cypher COPYs annotations.csv directly.
#     cur.execute(f"""
#         CREATE TABLE pg_annotations AS
#         SELECT DISTINCT annotation AS name
#         FROM annotations;
#     """)
#     db_connector.commit()
#
# # Create list of colors used to create node table by Cypher. Written with its
# # own leading ", " (rather than the template supplying one) so a graph with
# # no colors produces an empty file, and the DDL doesn't get a dangling ",".
# # Written to a caller-supplied path (a per-invocation temp file, not a fixed
# # name in vizitig's shared data dir) so two exports running at once can't
# # clobber each other's copy.
# with open(color_sequence_path, mode = "w") as f:
#     color_ddl = ", ".join([f"`{n}` FLOAT" for (_, n) in colors])
#     f.write((", " + color_ddl) if color_ddl else "")
