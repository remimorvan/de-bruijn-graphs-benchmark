"""
Adds a table `color_mapping` to the database giving the correspondance
between the color name and its key (integer) representing it.
"""

from vizitig.info import get_graph
from vizitig.env_var import VIZITIG_DIR

import sqlite3
from pathlib import Path

path_to_db = f"{VIZITIG_DIR}/data/cic_k31_f1.db"
graph = get_graph("cic_k31_f1")
colors_name = [c.id for c in graph.metadata.get_all_by_type("Color")]

def get_key_color(name: str) -> int:
    return graph.schema.nodes.get("key").encode(
        graph.metadata.get_metadata("Color", name))

colors = [(get_key_color(name), name) for name in colors_name]

with sqlite3.connect(Path(path_to_db)) as db_connector:
	cur = db_connector.cursor()
	cur.execute(f"""
		DROP TABLE IF EXISTS color_mapping""")
	cur.execute(f"""
		CREATE TABLE color_mapping (key INTEGER PRIMARY KEY, name STRING)""")
	cur.executemany(
		f"""INSERT INTO color_mapping VALUES(?, ?)""",
		colors
	)
	db_connector.commit()