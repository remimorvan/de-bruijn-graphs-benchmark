#!/usr/bin/env python3
"""
Creates RDF De Bruijn graph by querying SQLite representation of such graph
"""
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path
from sqlite3 import Cursor

BASE_IRI = "http://example.org/"
COLOUR_CLASS = BASE_IRI + "Colour"
UNITIG_CLASS = BASE_IRI + "Unitig"
RDF_TYPE = "http://www.w3.org/1999/02/22-rdf-syntax-ns#type"

UNITIG_NODE_PREFIX = BASE_IRI + "unitig_"

DESCRIPTION_PRED_IRI = BASE_IRI + "description"
OFFSET_PRED_IRI = BASE_IRI + "offset"
SEQUENCE_PRED_IRI = BASE_IRI + "sequence"
HAS_COLOUR_PRED_IRI = BASE_IRI + "colour"
SUCCESSOR_PRED_IRI = BASE_IRI + "successor"
ABUNDANCE_PRED_IRI = BASE_IRI + "abundance"
TOTALDEGREE_PRED_IRI = BASE_IRI + "total_degree"
DEGREE_PRED_IRI = BASE_IRI + "degree"


import csv
from typing import Dict, Iterator, List, Optional, Tuple


def iter_successor_triples (cur: Cursor, colours_names=None) -> Iterator[str]:
    """Constructs the successor triples using the edges table"""
    for row in cur.execute("SELECT source, target FROM edges"):
        yield f'<{make_unitig_node(row[0])}> <{SUCCESSOR_PRED_IRI}> <{make_unitig_node(row[1])}> .'


def iter_sequence_rdftype_triples (cur: Cursor, colours_names=None) -> Iterator[str]:
    """Constructs the sequence triples from the sequences table, and also adds the rdf:type triples for unitigs"""
    for row in cur.execute("SELECT name, value FROM sequences"):
        subject = make_unitig_node(row[0])
        yield f'<{subject}> <{SEQUENCE_PRED_IRI}> "{row[1]}" .'
        yield f'<{subject}> <{RDF_TYPE}> <{UNITIG_CLASS}> .'


def iter_colour_triples (cur: Cursor, colours_names: List[str]) -> Iterator[str]:
    """Constructs the colour triples and the colour nodes with their rdf:type"""
    colour_nodes = [make_colour_node(c) for c in colours_names]
    for cn in colour_nodes:
        yield f'<{cn}> <{RDF_TYPE}> <{COLOUR_CLASS}> .'

    colours_string = ", ".join(f'"{c}"' for c in colours_names)
    query = f"SELECT name, {colours_string} FROM colors"

    for row in cur.execute(query):
        node_id = row[0]
        subject = make_unitig_node(node_id)
        for i, c in enumerate(colours_names):
            colour_reif = make_colour_reif_blank_node(node_id, i)
            yield f'<{subject}> <{HAS_COLOUR_PRED_IRI}> {colour_reif} .'
            yield f'{colour_reif} <{HAS_COLOUR_PRED_IRI}> <{colour_nodes[i]}> .'
            yield f'{colour_reif} <{ABUNDANCE_PRED_IRI}> {row[i+1]} .'


def iter_degree_triples (cur: Cursor, colours_names: List[str]) -> Iterator[str]:
    """Constructs the degree triples"""
    colours_string = ", ".join(f'"{c}"' for c in colours_names)
    query = f"SELECT name, {colours_string}, total FROM degrees"

    for row in cur.execute(query):
        node_id = row[0]
        subject = make_unitig_node(node_id)
        yield f'<{subject}> <{TOTALDEGREE_PRED_IRI}> {row[-1]} .'
        for i, c in enumerate(colours_names):
            colour_reif = make_colour_reif_blank_node(node_id, i)
            yield f'{colour_reif} <{DEGREE_PRED_IRI}> {row[i+1]} .'


def iter_colour_triples_format_3 (cur: Cursor, colours_names: List[str]) -> Iterator[str]:

    def query(col):
        return (f'SELECT edges.source, edges.target FROM edges '
                f'JOIN colors c1 ON c1.name = edges.source AND c1."{col}" >= 1 '
                f'JOIN colors c2 ON c2.name = edges.target AND c2."{col}" >= 1')

    for col in colours_names:
        colour_pred = make_colour_node(col)
        q = query(col)
        #print(q, "\n-----------------------------------------------\n")
        for row in cur.execute(q):
            src_node = make_unitig_node(row[0])
            tgt_node = make_unitig_node(row[1])
            yield f'<{src_node}> <{colour_pred}> <{tgt_node}> .'


def make_unitig_node(node_id: str) -> str:
    """Generates the RDF node corresponding to a node name (i.e. int from table nodes)"""

    # Blank node variant
    # return f'_:node_{node_id}'

    # IRI variant
    return f'{UNITIG_NODE_PREFIX}{node_id}'


def make_colour_reif_blank_node(node_id: str, colour_idx: int) -> str:
    return f'_:colour_{node_id}_{colour_idx}'


def make_colour_node(colour_name: str) -> str:
    return f'{BASE_IRI}{colour_name}'

def retrieve_colours (path_to_colours_map_csv: Path) -> List[str]:
    """Retrieves the colour names from the colours map file produced when generating the sqlite database"""
    l = []
    with open(path_to_colours_map_csv) as csv_file:
        reader = csv.DictReader(csv_file)
        for row in reader:
            l.append(row['name'])
    return l


def _export_format (path_to_db: Path, output_nt_path: Path, colours_names: List[str],
                    iterators: List) -> None:
    with sqlite3.connect(Path(path_to_db)) as db_connector:
        cur = db_connector.cursor()
        with open(output_nt_path, 'w') as f:
            for iterator in iterators:
                for triple in iterator(cur=cur, colours_names=colours_names):
                    f.write(triple + '\n')


def export_format_1 (path_to_db: Path, output_nt_path: Path, colours_names: List[str]) -> None:
    """Creates an .NT file (in current directory) with RDF encoding of the unitig graph.
    The encoding follows this schema:

    sh:Unitig {
        a :Unitig ;
        :sequence str ;
        :colour {
            :colour sh:Colour ;
            :abundance int
        } * ;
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
    _export_format(path_to_db, output_nt_path, colours_names,
                   [iter_successor_triples, iter_sequence_rdftype_triples, iter_colour_triples])


def export_format_2 (path_to_db: Path, output_nt_path: Path, colours_names: List[str]) -> None:
    """Creates an .NT file (in current directory) with RDF encoding of the unitig graph.
    The encoding follows this schema:

    sh:Unitig {
        a :Unitig ;
        :sequence str ;
        :colour {
            :colour sh:Colour ;
            :abundance int ;
            :degree int
        } * ;
        :successor @sh:Unitig * ;
        :total_degree int
    }
    sh:Colour {
        a :Colour
    }

    where all local IRIs are w.r.t. the base defined in this file

    :param path_to_db: Path to the sqlite database (Rémy's format)
    :param output_nt_path: Path to the output NT file
    :param colours_names: Names of the colour nodes (to be extracted from vizitig)
    """
    _export_format(path_to_db, output_nt_path, colours_names,
                   [iter_successor_triples, iter_sequence_rdftype_triples,
                    iter_colour_triples, iter_degree_triples])


def export_format_3 (path_to_db: Path, output_nt_path: Path, colours_names: List[str]) -> None:
    """Creates an .NT file (in current directory) with RDF encoding of the unitig graph.
    The encoding follows this schema (reification for colour and abundance, and degree for colours):

    sh:Unitig {
        a :Unitig ;
        :sequence str ;
        :colour {
            :colour sh:Colour ;
            :abundance int ;
            :degree int
        } * ;
        :successor @sh:Unitig * ;
        :<col1> @sh:Unitig * ;                   // successors that have <col1> when I have <col1>
        ...                                      //
        :<coln> @sh:Unitig * ;                   // successors that have <coln> when I have <coln>
        :total_degree int
    }
    sh:Colour {
        a :Colour
    }

    where all local IRIs are w.r.t. the base defined in this file

    :param path_to_db: Path to the sqlite database (Rémy's format)
    :param output_nt_path: Path to the output NT file
    :param colours_names: Names of the colour nodes (to be extracted from vizitig)
    """
    _export_format(path_to_db, output_nt_path, colours_names,
                   [iter_successor_triples, iter_sequence_rdftype_triples,
                    iter_colour_triples, iter_degree_triples, iter_colour_triples_format_3])


def retrieve_colours_names (db_name: str) -> List[str]:
    from vizitig.info import get_graph
    graph = get_graph(db_name)
    return [c.id for c in graph.metadata.get_all_by_type("Color")]


def main() -> None:
    if len(sys.argv) != 2:
        raise SyntaxError(f"Usage: python3 {sys.argv[0]} <database_name>. Writes .nt file in current directory.")
    db_name = sys.argv[1]

    from vizitig.env_var import VIZITIG_DIR

    path_to_db: Path = VIZITIG_DIR / "data" / f"{db_name}_sqlite.db"
    if not path_to_db.exists():
        raise ValueError(f"Database {db_name} does not exist. Run create_sqlite first.")

    colours_names = retrieve_colours_names(db_name)

    # Format 1
    output_nt_path = Path(f"{db_name}_1.nt")   # _1 pour le format 1
    export_format_1(path_to_db, output_nt_path, colours_names)

    # Format 2
    output_nt_path = Path(f"{db_name}_2.nt")   # _2 pour le format 2
    export_format_2(path_to_db, output_nt_path, colours_names)

    # Format 3
    output_nt_path = Path(f"{db_name}_3.nt")   # _2 pour le format 2
    export_format_3(path_to_db, output_nt_path, colours_names)



if __name__ == '__main__':
    #for i in range(5):
    #    print(make_colour_reif_blank_node(0))
    #exit(0)
    main()


