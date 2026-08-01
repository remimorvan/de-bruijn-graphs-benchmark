"""
Copies `nodes` and `edges` out of the vizitig graph and creates the auxiliary
tables `sequences`, `colors` and `degrees`.
- `edges` has attributes `id`, `source`, `target` and `sign`.
    `sign` is the strand orientation ('--', '-+', '+-', '++'), taken from
    vizitig's `edge_data1`; it is NULL for graphs built without
    `vizitig create --edge-annotation`.
- `colors` has attributes `name` `color1` `color2` ...
    Each line consists of a node name (id) and its abundance
  (either 0, if absent, or a natural number) for each color.
- `sequences` has attributes `name` and `sequence`...
    Each line consists of a node name (id) and its sequence.
- `degrees` has attributes `name`, `total`, `color1`, `color2`, ...
    Each line gives, for a node, its total number of adjacent vertices
    and the number of adjacent vertices of a given color.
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


# Create the SQLite database
# (this way the original Vizitig database is left unchanged)
with sqlite3.connect(Path(path_to_db)) as db_connector:
    cur = db_connector.cursor()
    cur.execute(f"ATTACH '{path_to_vz_db.absolute()}' AS 'vz'")
    cur.execute("CREATE TABLE nodes (name INT PRIMARY KEY)")
    cur.execute("INSERT INTO nodes SELECT * FROM nodes1")
    cur.execute("CREATE TABLE edges (id INT PRIMARY KEY, source INT, target INT, sign TEXT)")
    # `sign` is the strand orientation ('--', '-+', '+-', '++') that vizitig
    # records when the graph is built with `vizitig create --edge-annotation`.
    # It lives in edge_data1, JSON-encoded, so both the key and the value are
    # stored *with* their double quotes ('"sign"', '"++"'); TRIM strips them.
    # LEFT JOIN, so a graph built without --edge-annotation still exports every
    # edge (with sign NULL) instead of silently dropping them all.
    cur.execute("""
        INSERT INTO edges
            SELECT edges1.id, edges1.source, edges1.target,
                   TRIM(edge_data1.value, '"')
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
        SELECT source, target, sign
        FROM edges;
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