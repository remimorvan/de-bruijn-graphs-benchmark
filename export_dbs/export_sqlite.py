"""
Builds <db_name>.sqlite from the vizitig graph: copies `nodes`/`edges`, then
derives `sequences`, `colors`, `annotations`, and `degrees`. See CLAUDE.md's
"Relational schema" section for the column list.
"""
from pathlib import Path
import sqlite3
import sys
from vizitig.info import get_graph
from vizitig.env_var import VIZITIG_DIR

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
# node_data exactly like a color, under its own key; only Color gets a column
# in `colors`. `annotations` carries the rest, one (node, "Type(id)") row per
# annotated node.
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
    cur.execute(f"ATTACH '{path_to_vz_db.absolute()}' AS 'vz'")
    cur.execute("CREATE TABLE nodes (name INT PRIMARY KEY)")
    cur.execute("INSERT INTO nodes SELECT * FROM nodes1")
    cur.execute("CREATE TABLE edges (id INT PRIMARY KEY, source INT, target INT, leftsign INT, rightsign INT)")
    # `leftsign`/`rightsign` encode the strand orientation ('--', '-+', '+-',
    # '++') that vizitig records when the graph is built with `vizitig create
    # --edge-annotation`: each is 1 for '+' and -1 for '-'. The raw pair lives
    # in edge_data1, JSON-encoded, so both the key and the value are stored
    # *with* their double quotes ('"sign"', '"++"'); TRIM strips them, and
    # substr(...,1,1)/substr(...,2,1) split the two-character pair.
    # LEFT JOIN, so a graph built without --edge-annotation still exports every
    # edge (with leftsign/rightsign NULL) instead of silently dropping them all.
    cur.execute("""
        INSERT INTO edges
            SELECT edges1.id, edges1.source, edges1.target,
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

# Create tables `colors` and `sequences`
with sqlite3.connect(Path(path_to_db)) as db_connector:
    cur = db_connector.cursor()
    # A graph with no colors at all (e.g. built with `vizitig build` rather
    # than `vizitig create`) has an empty `colors` list; the extra columns
    # are then omitted entirely rather than left as a dangling ",".
    color_columns = ",\n".join([
        f"CAST(MAX(CASE WHEN key=\"{k}\" THEN value ELSE 0 END) AS FLOAT) AS \"{n}\""
        for (k, n) in colors
    ])
    cur.execute(f"""
        CREATE TABLE colors AS
            SELECT name{"," + color_columns if color_columns else ""}
            FROM node_data
            GROUP BY name
    """)
    cur.execute("""
        CREATE TABLE sequences AS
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
        CREATE TABLE annotations AS
            SELECT node_data.name AS name,
                   annotation_keys.annotation AS annotation
            FROM node_data
                JOIN annotation_keys ON annotation_keys.key = node_data.key
    """)
    cur.execute("DROP TABLE annotation_keys;")
    cur.execute("DROP TABLE node_data;")

    db_connector.commit()

#Create table `degrees`
with sqlite3.connect(Path(path_to_db)) as db_connector:
    cur = db_connector.cursor()
    degree_columns = ",\n".join([
        f"CAST(SUM(CASE WHEN colors.\"{n}\" > 0 THEN 1 ELSE 0 END) AS FLOAT) AS \"{n}\""
        for (_, n) in colors
    ])
    cur.execute(f"""
        CREATE TABLE degrees AS
        SELECT nodes.name,
            CAST(COUNT(edges.target) AS FLOAT) AS total
            {"," + degree_columns if degree_columns else ""}
        FROM nodes
            LEFT JOIN edges ON edges.source = nodes.name
            LEFT JOIN colors ON edges.target = colors.name
        GROUP BY nodes.name;
    """)
    db_connector.commit()

# Create tables that will be used by Cypher to create the property graph. These tables are temporary.
with sqlite3.connect(Path(path_to_db)) as db_connector:
    cur = db_connector.cursor()
    cur.execute(f"""
        CREATE TABLE pg_unitigs AS
        SELECT colors.*, sequences.value AS sequence
        FROM colors NATURAL JOIN sequences;
    """)
    cur.execute(f"""
        CREATE TABLE pg_to AS
        SELECT source, target, leftsign, rightsign
        FROM edges;
    """)
    # The Annotations node table: the labels themselves, one row each. The
    # node-to-annotation relation needs no staging table -- `annotations` is
    # already (FROM, TO)-shaped, and Cypher COPYs annotations.csv directly.
    cur.execute(f"""
        CREATE TABLE pg_annotations AS
        SELECT DISTINCT annotation AS name
        FROM annotations;
    """)
    db_connector.commit()

# Create list of colors used to create node table by Cypher. Written with its
# own leading ", " (rather than the template supplying one) so a graph with
# no colors produces an empty file, and the DDL doesn't get a dangling ",".
# Written to a caller-supplied path (a per-invocation temp file, not a fixed
# name in vizitig's shared data dir) so two exports running at once can't
# clobber each other's copy.
with open(color_sequence_path, mode = "w") as f:
    color_ddl = ", ".join([f"`{n}` FLOAT" for (_, n) in colors])
    f.write((", " + color_ddl) if color_ddl else "")