"""
In an SQLite database storing a DBG,
create auxiliary tables `color_mapping`, `colors` and `degrees`.
- `color_mapping` has attributes name (string) and key (integer).
    Gives the correspondance between the color name and the key representing it.
- `colors` has attributes `name` `color1` `color2` ...
    Each line consists of a node name (id) and its abundance
  (either -1 or an natural number) for each color.
- `degrees` has attributes `name`, `total`, `color1`, `color2`, ...
    Each line gives, for a node, its total number of adjacent vertices
    and the number of adjacent vertices of a given color.
"""
from pathlib import Path
import sqlite3
from vizitig.info import get_graph
from vizitig.env_var import VIZITIG_DIR
from queries.utils import replace_with_natural_join

path_to_db = f"{VIZITIG_DIR}/data/cic_k31_f1.db"
graph = get_graph("cic_k31_f1")
colors_name = [c.id for c in graph.metadata.get_all_by_type("Color")]


def get_key_color(name: str) -> int:
    return graph.schema.nodes.get("key").encode(
        graph.metadata.get_metadata("Color", name)
    )


colors = [(get_key_color(name), name) for name in colors_name]

# Create table `color_mapping`
with sqlite3.connect(Path(path_to_db)) as db_connector:
    cur = db_connector.cursor()
    cur.execute("""DROP TABLE IF EXISTS color_mapping""")
    cur.execute(
        """CREATE TABLE color_mapping (key INTEGER PRIMARY KEY, name STRING)"""
    )
    cur.executemany(
        """INSERT INTO color_mapping VALUES(?, ?)""",
        colors,
    )
    db_connector.commit()

# Create table `colors`
with sqlite3.connect(Path(path_to_db)) as db_connector:
    cur = db_connector.cursor()

    # Table/column names cannot be bound as parameters, so each one is
    # built with an f-string (and quoted) while the actual value (the
    # color key) is still passed through a placeholder.
    for (k, n) in colors:
        cur.execute(f"""DROP TABLE IF EXISTS "color_{n}\"""")
        db_connector.commit()

        cur.execute(
            f"""
            CREATE TABLE "color_{n}" AS
                SELECT name, CAST(value AS int) AS "{n}"
                FROM node_data1
                WHERE key = ?""",
            (k,),
        )
        cur.execute(
            f"""
            INSERT INTO "color_{n}"
            SELECT name, CAST(0 AS int)
            FROM (SELECT name FROM nodes1 EXCEPT SELECT name FROM "color_{n}")"""
        )

    cur.execute("DROP TABLE IF EXISTS colors")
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

# Create table `degrees`
with sqlite3.connect(Path(path_to_db)) as db_connector:
    cur = db_connector.cursor()

    cur.execute(f"""DROP TABLE IF EXISTS degree_total""")
    db_connector.commit()

    cur.execute(
        """
        CREATE TABLE degree_total AS
        SELECT edges1.source AS name, CAST(COUNT(edges1.target) AS INT)as total
        FROM edges1
        GROUP BY edges1.source;"""
    )
    cur.execute(
        """
        INSERT INTO degree_total
        SELECT name, 0 FROM
        (SELECT name FROM nodes1 EXCEPT SELECT name FROM degree_total);"""
    )

    for (k, n) in colors:
        cur.execute(f"""DROP TABLE IF EXISTS "degree_{n}\"""")
        cur.execute(
            f"""
            CREATE TABLE "degree_{n}" AS
            SELECT edges1.source AS name, CAST(COUNT(edges1.target) AS INT) AS "{n}"
            FROM edges1 JOIN node_data1
            ON edges1.target = node_data1.name
            WHERE node_data1.key = ?
            GROUP BY edges1.source;""",
            (k,),
        )
        cur.execute(
            f"""
            INSERT INTO "degree_{n}"
            SELECT name, 0 FROM
            (SELECT name FROM nodes1 EXCEPT SELECT name FROM "degree_{n}")"""
        )
    cur.execute(f"""DROP TABLE IF EXISTS degrees""")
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