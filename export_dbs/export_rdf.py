#!/usr/bin/env python3
"""
Creates RDF De Bruijn graph by querying SQLite representation of such graph.

Format 1 (shapes schema, where sh: is any prefix used for shape names (not in the data), and : is the base prefix)
On the right, the name of the function that writes the triple, and which table is used.

When the edges are not annotated, the Unitig node also plays the role of an unitig port.
It only takes a :UnitigPort property, its :unitig property points to itself, and has no sign.

sh:Unitig {
  a :Unitig ;                         # iter_sequence_rdftype_triples (table sequences)
  :sequence str ;                     # iter_sequence_rdftype_triples (table sequences)
  :colour {                           # iter_colour_triples (table colors)
    :colour sh:Colour ;               # iter_colour_triples (table colors)
    :abundance int                    # iter_colour_triples (table colors)
  } *
}

sh:UnitigPort {
  a :UnitigPort ;                     # iter_successor_triples (table edges)
  :unitig @sh:Unitig ;                # iter_successor_triples (table edges)
  (
    :portSign xsd:bool                # iter_successor_triples (table edges) added when the port is created if the port is not the unitig itself
    |
    a :Unitig                         # iter_sequence_rdftype_triples (added with the unitig if the port is the unitig itself)
  ) ;
  :successor @sh:UnitigPort *         # TODO info available in the edges table
}

sh:Colour {
  a :Colour                           # iter_colour_triples (list of colours retrieved form vizitig)
}




"""
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path
from sqlite3 import Cursor

BASE_IRI = "http://example.org/"
COLOUR_CLASS = BASE_IRI + "Colour"
UNITIG_CLASS = BASE_IRI + "Unitig"
UNITIG_PORT_CLASS = BASE_IRI + "UnitigPort"
RDF_TYPE = "http://www.w3.org/1999/02/22-rdf-syntax-ns#type"

UNITIG_NODE_PREFIX = BASE_IRI + "unitig_"
UNITIG_PORT_NODE_PREFIX = BASE_IRI + "unitig_port_"

DESCRIPTION_PRED_IRI = BASE_IRI + "description"
OFFSET_PRED_IRI = BASE_IRI + "offset"
SEQUENCE_PRED_IRI = BASE_IRI + "sequence"
UNITIG_PRED_IRI = BASE_IRI + "unitig"
PORT_SIGN_PRED_IRI = BASE_IRI + "portSign"
HAS_COLOUR_PRED_IRI = BASE_IRI + "colour"
SUCCESSOR_PRED_IRI = BASE_IRI + "successor"
ABUNDANCE_PRED_IRI = BASE_IRI + "abundance"
TOTALDEGREE_PRED_IRI = BASE_IRI + "total_degree"
DEGREE_PRED_IRI = BASE_IRI + "degree"
EDGE_SOURCE_PRED_IRI = BASE_IRI + "edgeSource"
EDGE_TARGET_PRED_IRI = BASE_IRI + "edgeTarget"
LEFTSIGN_PRED_IRI = BASE_IRI + "leftsign"
RIGHTSIGN_PRED_IRI = BASE_IRI + "rightsign"
XSD_BYTE = "http://www.w3.org/2001/XMLSchema#byte"
TRUE_RDF = '"true"^<http://www.w3.org/2001/XMLSchema#boolean>'
FALSE_RDF = '"false"^<http://www.w3.org/2001/XMLSchema#boolean>'

import csv
from typing import Dict, Iterator, List, Optional, Tuple, Set


def iter_successor_triples (cur: Cursor, colours_names, created_ports: Tuple[Set[str], Set[str]]) -> Iterator[str]:
    """Constructs the successor triples and the ports using the edges table"""

    colours_names = None

    def create_port_triples(unitig_id, created_ports_set, port_sign) -> List[str]:
        result = list()
        if unitig_id not in created_ports_set:
            unitig_iri = make_unitig_node(unitig_id)
            port_iri = make_port_node(unitig_id, port_sign)
            result.append(f'<{port_iri}> <{RDF_TYPE}> <{UNITIG_PORT_CLASS}> .')
            #yield f'<{port_iri}> <{RDF_TYPE}> <{UNITIG_PORT_CLASS}> .'
            created_ports_set.add(unitig_id)
            result.append(f'<{port_iri}> <{UNITIG_PRED_IRI}> <{unitig_iri}> .')
            #yield f'<{port_iri}> <{UNITIG_PRED_IRI}> <{unitig_iri}> .'
            if port_sign is not None:
                result.append(f'<{port_iri}> <{PORT_SIGN_PRED_IRI}> {TRUE_RDF if port_sign else FALSE_RDF} .')
                #yield f'<{port_iri}> <{PORT_SIGN_PRED_IRI}> {TRUE_RDF if port_sign else FALSE_RDF} .'
        return result

    for row in cur.execute("SELECT source, target, leftsign, rightsign FROM edges"):
        src_unitig_id = row[0]
        tgt_unitig_id = row[1]
        src_port_sign = row[2] == 1 if row[2] is not None else None
        tgt_port_sign = row[3] == 1 if row[3] is not None else None

        # yield the port triples
        for triple in create_port_triples(src_unitig_id, created_ports[0 if src_port_sign else 1], src_port_sign):
            yield triple
        for triple in create_port_triples(tgt_unitig_id, created_ports[0 if tgt_port_sign else 1], tgt_port_sign):
            yield triple
        #iterate_port_triples(src_unitig_id, created_ports[0 if src_port_sign else 1], src_port_sign)
        #iterate_port_triples(tgt_unitig_id, created_ports[0 if src_port_sign else 1], tgt_port_sign)

        # yield the edge itself
        yield (f'<{make_port_node(src_unitig_id, src_port_sign)}> '
               f'<{SUCCESSOR_PRED_IRI}> '
               f'<{make_port_node(tgt_unitig_id, tgt_port_sign)}> .')


def iter_sequence_rdftype_triples (cur: Cursor, colours_names=None, created_ports=None) -> Iterator[str]:
    """Constructs the sequence triples from the sequences table, and also adds the rdf:type triples for unitigs"""
    for row in cur.execute("SELECT name, value FROM sequences"):
        subject = make_unitig_node(row[0])
        yield f'<{subject}> <{SEQUENCE_PRED_IRI}> "{row[1]}" .'
        yield f'<{subject}> <{RDF_TYPE}> <{UNITIG_CLASS}> .'


def iter_colour_triples (cur: Cursor, colours_names: List[str], created_ports=None) -> Iterator[str]:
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


def iter_degree_triples (cur: Cursor, colours_names: List[str], created_ports=None) -> Iterator[str]:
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


def iter_sign_triples (cur: Cursor, colours_names=None, created_ports=None) -> Iterator[str]:
    """Reifies each annotated edge (leftsign/rightsign both non-NULL) as a
    blank node linking to its endpoints and strand-orientation signs --
    ex:successor alone can't carry edge-attached data. Values are encoded
    the same way as the SQL leftsign/rightsign columns (1 for '+', -1 for
    '-'). Edges with no strand annotation (graph built without
    `vizitig create --edge-annotation`) emit nothing, mirroring the SQL
    side's NULL/NULL."""
    query = ("SELECT id, source, target, leftsign, rightsign FROM edges "
              "WHERE leftsign IS NOT NULL")
    for edge_id, source, target, leftsign, rightsign in cur.execute(query):
        edge_node = make_edge_reif_blank_node(edge_id)
        yield f'{edge_node} <{EDGE_SOURCE_PRED_IRI}> <{make_unitig_node(source)}> .'
        yield f'{edge_node} <{EDGE_TARGET_PRED_IRI}> <{make_unitig_node(target)}> .'
        yield f'{edge_node} <{LEFTSIGN_PRED_IRI}> "{leftsign}"^^<{XSD_BYTE}> .'
        yield f'{edge_node} <{RIGHTSIGN_PRED_IRI}> "{rightsign}"^^<{XSD_BYTE}> .'


def iter_colour_triples_format_3 (cur: Cursor, colours_names: List[str], created_ports=None) -> Iterator[str]:

    def query(col):
        return (f'SELECT edges.source, edges.target FROM edges '
                f'JOIN colors c1 ON c1.name = edges.source AND c1."{col}" >= 1 '
                f'JOIN colors c2 ON c2.name = edges.target AND c2."{col}" >= 1')

    for col in colours_names:
        colour_pred = make_colour_node(col)
        q = query(col)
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


def make_port_node(node_id: str, sign: bool) -> str:
    """Generates the RDF node corresponding to a port.
    If the sign is None, then the port is the unitig itself."""
    if sign is None:
        return make_unitig_node(node_id)
    else:
        return f'{UNITIG_PORT_NODE_PREFIX}{node_id}_{"pos" if sign else "neg"}'


def make_colour_reif_blank_node(node_id: str, colour_idx: int) -> str:
    return f'_:colour_{node_id}_{colour_idx}'


def make_edge_reif_blank_node(edge_id: str) -> str:
    return f'_:edge_{edge_id}'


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


def _export_format (path_to_db: Path, output_nt_path: Path,
                    colours_names: List[str],
                    iterators: List) -> None:
    created_ports = (set(), set())
    with sqlite3.connect(Path(path_to_db)) as db_connector:
        cur = db_connector.cursor()
        with open(output_nt_path, 'w') as f:
            for iterator in iterators:
                for triple in iterator(cur=cur, colours_names=colours_names, created_ports=created_ports):
                    f.write(triple + '\n')


def export_format_1 (path_to_db: Path, output_nt_path: Path, colours_names: List[str]) -> None:
    """Writes format 1 (successor edges + reified colour/abundance +
    reified leftsign/rightsign, no degrees) to output_nt_path. Schema
    details: howto/ExportRdfEtRequetes.md."""
    created_ports = (set(), set())
    _export_format(path_to_db, output_nt_path,
                   colours_names,
                   [iter_sequence_rdftype_triples, iter_successor_triples,
                    iter_colour_triples])


def export_format_2 (path_to_db: Path, output_nt_path: Path, colours_names: List[str]) -> None:
    """Format 1 plus total_degree per node and per-colour degree. Schema
    details: howto/ExportRdfEtRequetes.md."""
    _export_format(path_to_db, output_nt_path, colours_names,
                   [iter_successor_triples, iter_sequence_rdftype_triples,
                    iter_colour_triples, iter_degree_triples])


def export_format_3 (path_to_db: Path, output_nt_path: Path, colours_names: List[str]) -> None:
    """Format 2 plus, per colour, direct edges between successors that both
    have that colour (needed for coloured reachability). Schema details:
    howto/ExportRdfEtRequetes.md."""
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

    path_to_db: Path = VIZITIG_DIR / "data" / f"{db_name}.sqlite"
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


def main_bedug():
    db_name = 'test-sans-annot_k5_f1'

    #from vizitig.env_var import VIZITIG_DIR

    path_to_db: Path = f"/home/io/.vizitig/data/{db_name}.sqlite"

    colours_names = ['test-sans-annot']

    with sqlite3.connect(Path(path_to_db)) as db_connector:
        cur = db_connector.cursor()
        for triple in iter_successor_triples(cur, colours_names, (set(), set())):
            print(triple)

    # Format 1
    output_nt_path = Path(f"{db_name}_1.nt")   # _1 pour le format 1
    export_format_1(path_to_db, output_nt_path, colours_names)


if __name__ == '__main__':
    main()


