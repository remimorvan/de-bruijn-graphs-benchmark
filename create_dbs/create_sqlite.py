"""
Creates auxiliary tables `color_mapping`, `sequences`, `colors` and `degrees`.
- `color_mapping` has attributes name (string) and key (integer).
    Gives the correspondance between the color name and the key representing it.
- `colors` has attributes `name` `color1` `color2` ...
    Each line consists of a node name (id) and its abundance
  (either -1 or an natural number) for each color.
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

if len(sys.argv) != 2:
    raise SyntaxError(f"Usage: python3 {sys.argv[0]} <database_name>")

db_name = sys.argv[1]
path_to_vz_db: Path = VIZITIG_DIR/"data"/f"{db_name}.db"
path_to_db: Path = VIZITIG_DIR/"data"/f"{db_name}_sqlite.db"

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
    cur.execute("CREATE TABLE edges (id INT PRIMARY KEY, source INT, target INT)")
    cur.execute("INSERT INTO edges SELECT * FROM edges1")
    cur.execute("CREATE TABLE node_data (name INT, key INT, value)")
    cur.execute("INSERT INTO node_data SELECT * FROM node_data1")
    db_connector.commit()

# Create table `color_mapping`
with sqlite3.connect(Path(path_to_db)) as db_connector:
    cur = db_connector.cursor()
    cur.execute(
        """CREATE TABLE color_mapping (key INTEGER PRIMARY KEY, name STRING)"""
    )
    cur.executemany(
        """INSERT INTO color_mapping VALUES(?, ?)""",
        colors
    )
    db_connector.commit()

# Create tables `colors` and `sequences`
with sqlite3.connect(Path(path_to_db)) as db_connector:
    cur = db_connector.cursor()
    cur.execute(f"""
        CREATE TABLE colors AS
            SELECT name,
            {",\n".join([
                f"CAST(MAX(CASE WHEN key=\"{k}\" THEN value ELSE 0 END) AS FLOAT) AS \"{n}\""
                for (k, n) in colors
            ])}
            FROM node_data
            GROUP BY name
    """)
    cur.execute("""
        CREATE TABLE sequences AS
            SELECT name, value
            FROM node_data
            WHERE key = -1"""
    )

    db_connector.commit()

#Create table `degrees`
with sqlite3.connect(Path(path_to_db)) as db_connector:
    cur = db_connector.cursor()
    cur.execute(f"""
        CREATE TABLE degrees AS
        SELECT nodes.name,
            CAST(COUNT(edges.target) AS FLOAT) AS total,
            {",\n".join([
                f"CAST(SUM(CASE WHEN colors.\"{n}\" > 0 THEN 1 ELSE 0 END) AS FLOAT) AS \"{n}\""
                for (_, n) in colors
            ])}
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
        SELECT source, target
        FROM edges;
    """)
    db_connector.commit()

# Create list of colors used to create node table by Cypher.
with open(VIZITIG_DIR/"data"/".color_sequences.txt", mode = "w") as f:
    f.write(" FLOAT, ".join([f"`{n}`" for (_, n) in colors]) + " FLOAT")