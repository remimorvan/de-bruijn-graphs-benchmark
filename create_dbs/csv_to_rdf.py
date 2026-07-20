#!/usr/bin/env python3
"""
Convert CSV data to RDF graph in N-Triples (NT) format.

This script reads a CSV file and converts it to an RDF graph,
outputting the triples in N-Triples format.
"""
import sqlite3
import sys
from pathlib import Path
from sqlite3 import Cursor

BASE_IRI = "http://example.org/"
COLOUR_CLASS = BASE_IRI + "Colour"
UNITIG_CLASS = BASE_IRI + "Unitig"
RDF_TYPE = "http://www.w3.org/1999/02/22-rdf-syntax-ns#type"

DESCRIPTION_PRED_IRI = BASE_IRI + "description"
OFFSET_PRED_IRI = BASE_IRI + "offset"
SEQUENCE_PRED_IRI = BASE_IRI + "sequence"
HAS_COLOUR_PRED_IRI = BASE_IRI + "colour"
SUCCESSOR_PRED_IRI = BASE_IRI + "successor"

import csv
from typing import Dict, Iterator, List, Optional, Tuple


def iter_successor_triples (cur: Cursor) -> Iterator[str]:
    """Constructs the successor triples using the edges table"""
    for row in cur.execute("SELECT source, target FROM edges"):
        yield f'<{make_blank_node(row[0])}> <{SUCCESSOR_PRED_IRI}> <{make_blank_node(row[1])}>'


def iter_sequence_rdftype_triples (cur: Cursor) -> Iterator[str]:
    """Constructs the sequence triples from the sequences table, and also adds the rdf:type triplse for unitigs"""
    for row in cur.execute("SELECT name, value FROM sequences"):
        subject = make_blank_node(row[0])
        yield f'<{subject}> <{SEQUENCE_PRED_IRI}> "{row[1]}">'
        yield f'<{subject}> <{RDF_TYPE}> <{UNITIG_CLASS}>'


def retrieve_colours (path_to_colours_map_csv: Path) -> List[str]:
    """Retrieves the colour names from the colours map file produced when generating the sqlite database"""
    l = []
    with open(path_to_colours_map_csv) as csv_file:
        reader = csv.DictReader(csv_file)
        for row in reader:
            l.append(row['name'])
    return l

def iter_colour_triples (cur: Cursor, colours: List[str]) -> Iterator[str]:
    """Constructs the colour triples and the colour nodes with their rdf:type"""
    colour_nodes = [f'{BASE_IRI}/{c}' for c in colours]
    for cn in colour_nodes:
        yield f'<{cn}> <{RDF_TYPE}> <{COLOUR_CLASS}>'

    colours_string = ", ".join(f'"{c}"' for c in colours)
    query = f"SELECT name, {colours_string} FROM colors"

    for row in cur.execute(query):
        subject = make_blank_node(row[0])
        for i, c in enumerate(colours):
            if row[i+1] > 0:
                yield f'<{subject}> <{HAS_COLOUR_PRED_IRI}> <{colour_nodes[i]}>'


def make_blank_node(node_id: str) -> str:
    """Generates the RDF blank node corresponding to a node name (i.e. int from table nodes)"""
    return f'_:node_{node_id}'


def export_format_1 (path_to_db: Path, output_nt_path: Path, colours_names: List[str]) -> None:
    """Creates an .NT file (in current directory) with RDF encoding of the unitig graph.
    The encoding follows this schema:

    sh:Unitig {
        a :Unitig ;
        :sequence str ;
        :colour @sh:Colour * ;
        :successor @sh:Unitig *
    }
    sh:Colour {
        a :Colour
    }

    where all local IRIs are w.r.t. the base defined in this file

    :param path_to_db: Path to the sqlite database (Rémy's format)
    :param output_nt_path: Path to the output NT file
    :param colours_names: Names of the colour nodes (to be extracted from vizitig)
    """
    with sqlite3.connect(Path(path_to_db)) as db_connector:
        cur = db_connector.cursor()
        with open(output_nt_path, 'w') as f:
            for line in iter_sequence_rdftype_triples(cur):
                f.write(line + '\n')
            for line in iter_successor_triples(cur):
                f.write(line + '\n')
            for line in iter_colour_triples(cur, colours_names):
                f.write(line + '\n')



def main() -> None:
    if len(sys.argv) != 2:
        raise SyntaxError(f"Usage: python3 {sys.argv[0]} <database_name>. Writes .nt file in current directory.")
    db_name = sys.argv[1]

    from vizitig.env_var import VIZITIG_DIR
    from vizitig.info import get_graph

    # Retrieve the colours' names. Copied from create_sqlite.py; factorisation possible
    graph = get_graph(db_name)
    colours_names = [c.id for c in graph.metadata.get_all_by_type("Color")]
    print(colours_names)

    path_to_db: Path = VIZITIG_DIR / "data" / f"{db_name}_sqlite.db"
    if not path_to_db.exists():
        raise ValueError(f"Database {db_name} does not exist. Run create_sqlite first.")

    output_nt_path = Path(f"{db_name}.nt")

    export_format_1(path_to_db, output_nt_path, colours_names)





if __name__ == '__main__':
    main()


