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
import shutil
from vizitig.info import get_graph
from vizitig.env_var import VIZITIG_DIR
from queries.utils import replace_with_natural_join

if len(sys.argv) != 2:
    raise SyntaxError(f"Usage: python3 {sys.argv[0]} <database_name>")

db_name = sys.argv[1]
path_to_vz_db: Path = VIZITIG_DIR/"data"/f"{db_name}.db"
path_to_db: Path = VIZITIG_DIR/"data"/f"{db_name}_sqlite.db"
graph = get_graph(db_name)
colors_name = [c.id for c in graph.metadata.get_all_by_type("Color")]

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

def get_key_color(name: str) -> int:
    return graph.schema.nodes.get("key").encode(
        graph.metadata.get_metadata("Color", name)
    )

colors = [(get_key_color(name), name) for name in colors_name]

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

# Create table `colors`
with sqlite3.connect(Path(path_to_db)) as db_connector:
    cur = db_connector.cursor()

    for (k, n) in colors:
        db_connector.commit()

        cur.execute(
            f"""
            CREATE TABLE "color_{n}" AS
                SELECT name, CAST(value AS int) AS "{n}"
                FROM node_data
                WHERE key = ?""",
            (k,),
        )
        cur.execute(
            f"""
            INSERT INTO "color_{n}"
            SELECT name, CAST(0 AS int)
            FROM (SELECT name FROM nodes EXCEPT SELECT name FROM "color_{n}")"""
        )

    db_connector.commit()

    cur.execute(
        replace_with_natural_join(
            "colors",
            [f"color_{n}" for (_, n) in colors],
        )
    )

    for (_, n) in colors:
        cur.execute(f"""DROP TABLE "color_{n}\"""")

    db_connector.commit()

# Create table `sequences`
with sqlite3.connect(Path(path_to_db)) as db_connector:
    cur = db_connector.cursor()

    cur.execute("""
        CREATE TABLE "sequences" AS
            SELECT name, value
            FROM node_data
            WHERE key = -1"""
    )

    db_connector.commit()

# Create table `degrees`
with sqlite3.connect(Path(path_to_db)) as db_connector:
    cur = db_connector.cursor()

    cur.execute(
        """
        CREATE TABLE degree_total AS
        SELECT edges.source AS name, CAST(COUNT(edges.target) AS INT)as total
        FROM edges
        GROUP BY edges.source;"""
    )
    cur.execute(
        """
        INSERT INTO degree_total
        SELECT name, 0 FROM
        (SELECT name FROM nodes EXCEPT SELECT name FROM degree_total);"""
    )

    for (k, n) in colors:
        cur.execute(
            f"""
            CREATE TABLE "degree_{n}" AS
            SELECT edges.source AS name, CAST(COUNT(edges.target) AS INT) AS "{n}"
            FROM edges JOIN node_data
            ON edges.target = node_data.name
            WHERE node_data.key = ?
            GROUP BY edges.source;""",
            (k,),
        )
        cur.execute(
            f"""
            INSERT INTO "degree_{n}"
            SELECT name, 0 FROM
            (SELECT name FROM nodes EXCEPT SELECT name FROM "degree_{n}")"""
        )
    db_connector.commit()

    cur.execute(
        replace_with_natural_join(
            "degrees",
            ["degree_total"] + [f"degree_{n}" for (_, n) in colors],
        )
    )

    cur.execute("""DROP TABLE degree_total;""")
    for (_, n) in colors:
        cur.execute(f"""DROP TABLE "degree_{n}\"""")
    db_connector.commit()