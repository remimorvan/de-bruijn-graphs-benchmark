"""
Builds <db_name>_<format>.nt files from the sqlite database of the <db_name> dataset.
<format> refers to one of the rdf formats for representing De Bruijn graphs (given as parameter).
"""
import sqlite3

# TODO : should go in docs/engines.md
# TODO : annotations not yet exported
# TODO : les noeuds sans séquence ne seront pas exportés, mais je ne pense pas que ce soit un problème
"""
Creates RDF De Bruijn graph by querying SQLite representation of such graph.

Simple format (shapes schema, where sh: is any prefix used for shape names (not in the data), and : is the base prefix)
On the right, the name of the function that writes the triple, and which table is used.

When the edges are not annotated, the Unitig node also plays the role of an unitig port.
It only takes a :UnitigPort property, its :unitig property points to itself, and has no sign.

sh:Unitig {
  a :Unitig ;                         # iter_sequence_rdftype_triples (table sequences)
  :sequence STR ;                     # iter_sequence_rdftype_triples (table sequences)
  :annotation str * ;                 # iter_annotations (table annotations)
  :colour {                           # iter_colour_triples (table colors_by_line)
    :colour sh:Colour ;               # iter_colour_triples (table colors_by_line)
    :abundance int ;                  # iter_colour_triples (table colors_by_line)
    :degree int                       # iter_colour_degree_triples (table degrees_color)
  } *
  :totalDegree int                    # iter_total_degree_triples (table degrees_total)
}

sh:UnitigPort {
  a :UnitigPort ;                     # iter_successor_triples (table edges)
  :unitig @sh:Unitig ;                # iter_successor_triples (table edges)
  (
    :portSign xsd:bool                # iter_successor_triples (table edges) added when the port is created if the port is not the unitig itself
    |
    a :Unitig                         # iter_sequence_rdftype_triples, added with the unitig if the port is the unitig itself
  ) ;
  :successor @sh:UnitigPort *         # iter_successor_triples (table edges)
}

sh:Colour {
  a :Colour                           # iter_colours (table color_names)
  :name xsd:str                       # iter_colours (table color_names)
}
"""

import argparse
from pathlib import Path
from sqlite3 import Cursor
from typing import Iterator, List, Tuple, Set


BASE_IRI = "http://bioseqdbbench/"
COLOUR_CLASS = BASE_IRI + "Colour"
UNITIG_CLASS = BASE_IRI + "Unitig"
UNITIG_PORT_CLASS = BASE_IRI + "UnitigPort"
RDF_TYPE = "http://www.w3.org/1999/02/22-rdf-syntax-ns#type"

UNITIG_NODE_PREFIX = BASE_IRI + "unitig_"
UNITIG_PORT_NODE_PREFIX = BASE_IRI + "unitig_port_"
COLOUR_NODE_PREFIX = BASE_IRI + "colour_"

DESCRIPTION_PRED_IRI = BASE_IRI + "description"
OFFSET_PRED_IRI = BASE_IRI + "offset"
SEQUENCE_PRED_IRI = BASE_IRI + "sequence"
UNITIG_PRED_IRI = BASE_IRI + "unitig"
PORT_SIGN_PRED_IRI = BASE_IRI + "portSign"
COLOUR_PRED_IRI = BASE_IRI + "colour"
ANNOTATION_PRED_IRI = BASE_IRI + "annotation"
SUCCESSOR_PRED_IRI = BASE_IRI + "successor"
ABUNDANCE_PRED_IRI = BASE_IRI + "abundance"
TOTALDEGREE_PRED_IRI = BASE_IRI + "totalDegree"
DEGREE_PRED_IRI = BASE_IRI + "degree"
EDGE_SOURCE_PRED_IRI = BASE_IRI + "edgeSource"
EDGE_TARGET_PRED_IRI = BASE_IRI + "edgeTarget"
COLOUR_NAME_PRED_IRI = BASE_IRI + "name"
XSD_BYTE = "http://www.w3.org/2001/XMLSchema#byte"
TRUE_RDF = '"true"^^<http://www.w3.org/2001/XMLSchema#boolean>'
FALSE_RDF = '"false"^^<http://www.w3.org/2001/XMLSchema#boolean>'


def iter_colours (cur: Cursor, created_ports: Tuple[Set[str], Set[str]]) -> Iterator[str]:
    """Constructs the colour nodes and their names from table color_names"""
    for row in cur.execute("SELECT idx, name FROM color_names"):
        colour_node = make_colour_node(row[0])
        yield (f'<{colour_node}> '
               f'<{RDF_TYPE}> '
               f'<{COLOUR_CLASS}> .')
        yield (f'<{colour_node}> '
               f'<{COLOUR_NAME_PRED_IRI}> '
               f'"{row[1]}" .')


def iter_successor_triples (cur: Cursor, created_ports: Tuple[Set[str], Set[str]]) -> Iterator[str]:
    """Constructs the successor triples and the ports using the edges table"""

    colours_names = None

    def create_port_triples(unitig_id, created_ports_set, port_sign) -> List[str]:
        result = list()
        if unitig_id not in created_ports_set:
            unitig_iri = make_unitig_node(unitig_id)
            port_iri = make_port_node(unitig_id, port_sign)
            result.append(f'<{port_iri}> <{RDF_TYPE}> <{UNITIG_PORT_CLASS}> .')
            created_ports_set.add(unitig_id)
            result.append(f'<{port_iri}> <{UNITIG_PRED_IRI}> <{unitig_iri}> .')
            if port_sign is not None:
                result.append(f'<{port_iri}> <{PORT_SIGN_PRED_IRI}> {TRUE_RDF if port_sign else FALSE_RDF} .')
        return result

    for row in cur.execute("SELECT source, target, leftsign, rightsign FROM edges"):
        src_unitig_id = row[0]
        tgt_unitig_id = row[1]
        src_port_sign = row[2] == 1 if row[2] is not None else None
        tgt_port_sign = row[3] == 1 if row[3] is not None else None

        # yield the port triples (whenever not yet created)
        for triple in create_port_triples(src_unitig_id, created_ports[0 if src_port_sign else 1], src_port_sign):
            yield triple
        for triple in create_port_triples(tgt_unitig_id, created_ports[0 if tgt_port_sign else 1], tgt_port_sign):
            yield triple

        # yield the edge itself
        yield (f'<{make_port_node(src_unitig_id, src_port_sign)}> '
               f'<{SUCCESSOR_PRED_IRI}> '
               f'<{make_port_node(tgt_unitig_id, tgt_port_sign)}> .')


def iter_sequence_rdftype_triples (cur: Cursor, created_ports=None) -> Iterator[str]:
    """Constructs the sequence triples from the sequences table, and also adds the rdf:type triples for unitigs"""
    for row in cur.execute("SELECT node, sequence FROM sequences"):
        subject = make_unitig_node(row[0])
        yield f'<{subject}> <{SEQUENCE_PRED_IRI}> "{row[1]}" .'
        yield f'<{subject}> <{RDF_TYPE}> <{UNITIG_CLASS}> .'


def iter_colour_triples (cur: Cursor, created_ports=None) -> Iterator[str]:
    """Constructs the colour and abundance triples of unitigs from table colors_by_line"""

    for row in cur.execute("SELECT node, colorid, abundance FROM colors_by_line"):
        colour_reif_node = make_colour_reif_blank_node(row[0], row[1])
        yield f'<{make_unitig_node(row[0])}> <{COLOUR_PRED_IRI}> <{colour_reif_node}> .'
        yield f'{colour_reif_node} <{COLOUR_PRED_IRI}> <{make_colour_node(row[1])}> .'
        yield f'{colour_reif_node} <{ABUNDANCE_PRED_IRI}> {row[2]} .'


def iter_colour_degree_triples (cur: Cursor, created_ports=None) -> Iterator[str]:
    """Iterates over the colour degree triples from table degrees_color"""
    for row in cur.execute("SELECT node, colorid, degree FROM degrees_color"):
        yield f'<{make_colour_reif_blank_node(row[0], row[1])}> <{DEGREE_PRED_IRI}> {row[2]} .'


def iter_total_degree_triples (cur: Cursor, created_ports=None) -> Iterator[str]:
    """Iterates over the total degree triples from table degrees_total"""
    for row in cur.execute("SELECT node, total FROM degrees_total"):
        yield f'<{make_unitig_node(row[0])}> <{TOTALDEGREE_PRED_IRI}> {row[1]} .'


def iter_annotations (cur: Cursor, created_ports=None) -> Iterator[str]:
    """Iterates over the unitig annotations from table annotations"""
    for row in cur.execute("SELECT node, annotation FROM annotations"):
        yield f'<{make_unitig_node(row[0])}> <{ANNOTATION_PRED_IRI}> "{row[1]}" .'


#def iter_sign_triples (cur: Cursor, colours_names=None, created_ports=None) -> Iterator[str]:
#    """Reifies each annotated edge (leftsign/rightsign both non-NULL) as a
#    blank node linking to its endpoints and strand-orientation signs --
#    ex:successor alone can't carry edge-attached data. Values are encoded
#    the same way as the SQL leftsign/rightsign columns (1 for '+', -1 for
#    '-'). Edges with no strand annotation (graph built without
#    `vizitig create --edge-annotation`) emit nothing, mirroring the SQL
#    side's NULL/NULL."""
#    query = ("SELECT id, source, target, leftsign, rightsign FROM edges "
#              "WHERE leftsign IS NOT NULL")
#    for edge_id, source, target, leftsign, rightsign in cur.execute(query):
#        edge_node = make_edge_reif_blank_node(edge_id)
#        yield f'{edge_node} <{EDGE_SOURCE_PRED_IRI}> <{make_unitig_node(source)}> .'
#        yield f'{edge_node} <{EDGE_TARGET_PRED_IRI}> <{make_unitig_node(target)}> .'
#        yield f'{edge_node} <{LEFTSIGN_PRED_IRI}> "{leftsign}"^^<{XSD_BYTE}> .'
#        yield f'{edge_node} <{RIGHTSIGN_PRED_IRI}> "{rightsign}"^^<{XSD_BYTE}> .'
#def make_edge_reif_blank_node(edge_id: str) -> str:
#    return f'_:edge_{edge_id}'



# TODO not updated yet
def iter_colour_triples_with_colour_edges (cur: Cursor, colours_names: List[str], created_ports=None) -> Iterator[str]:

    raise ValueError("Not implemented")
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


def make_colour_node(colour_idx: int) -> str:
    return f'{COLOUR_NODE_PREFIX}{colour_idx}'


#def retrieve_colours (path_to_colours_map_csv: Path) -> List[str]:
#    """Retrieves the colour names from the colours map file produced when generating the sqlite database"""
#    l = []
#    with open(path_to_colours_map_csv) as csv_file:
#        reader = csv.DictReader(csv_file)
#        for row in reader:
#            l.append(row['name'])
#    return l


def _export (cur: Cursor, output_nt_path: Path,
             iterators: List) -> None:
    """Exports sqlite db to .nt using a list of triple-creating iterators."""
    created_ports = (set(), set())
    with open(output_nt_path, 'w') as f:
        for iterator in iterators:
            for triple in iterator(cur=cur, created_ports=created_ports):
                f.write(triple + '\n')


def export_no_colour_edges (cur: Cursor, output_nt_path: Path) -> None:
    _export(cur, output_nt_path,
            [iter_colours, iter_successor_triples, iter_sequence_rdftype_triples,
                    iter_colour_triples, iter_colour_degree_triples, iter_total_degree_triples, iter_annotations])


def export_with_colour_edges (cur: Cursor, output_nt_path: Path) -> None:
    raise ValueError("Not implemented")
    _export(cur, output_nt_path,
            [iter_sequence_rdftype_triples, iter_successor_triples,
                    iter_colour_triples, iter_colour_degree_triples, iter_colour_triples_with_colour_edges])


def process_db (db_name: str, path_to_db: Path, output_dir: Path,
                simple_format: bool, colour_edges_format: bool) -> None:
    """Writes an .nt to the given output directory."""
    if not simple_format and not colour_edges_format:
        return
    with sqlite3.connect(Path(path_to_db)) as db_connector:
        cur = db_connector.cursor()

        if simple_format:
            output_nt_path : Path = output_dir / f"{db_name}_simple.nt"
            export_no_colour_edges(cur, output_nt_path)

        if colour_edges_format:
            output_nt_path : Path = output_dir / f"{db_name}_with_colour_edges.nt"
            export_with_colour_edges(cur, output_nt_path)


def main() -> None:
    parser = argparse.ArgumentParser(description="Export RDF from an sqlite database.")
    parser.add_argument("--vizitig-db-name", type=str,
                        help="The name of a vizitig database to be used as source."
                             "If not present, considers an empty list of colours "
                             "and the database given by --db-path (useful for testing).")
    parser.add_argument("--db-path", type=str,
                        help="The sqlite database file used as source when --vizitig-db-name is not present.")
    parser.add_argument("--nt-output-dir", type=str, required=True,
                        help="The directory where result .nt files are written. Directory must exist.")

    parser.add_argument("--export-simple", action="store_true", help="Export the simple format.")
    parser.add_argument("--export-with-colour-edges", action="store_true", help="Export the format with colour edges.")
    args = parser.parse_args()

    output_dir = Path(args.nt_output_dir)
    if not output_dir.exists():
        raise ValueError(f"The output directory {output_dir} must exist.")

    vizitig_db_name = args.vizitig_db_name
    db_path = args.db_path
    if vizitig_db_name and db_path or not vizitig_db_name and not db_path:
        raise ValueError(f"Exactly one of the arguments --vizitig-db-name or --db-path must be present.")

    export_simple = args.export_simple
    export_with_colours = args.export_with_colour_edges

    if vizitig_db_name is None:
        db_path = Path(db_path)
    else:
        from vizitig.env_var import VIZITIG_DIR
        db_path = VIZITIG_DIR / "data" / f"{vizitig_db_name}.sqlite"
    if not db_path.exists():
        raise ValueError(f"Database file {db_path} does not exist.")

    process_db(db_path.stem, db_path, output_dir, export_simple, export_with_colours)


if __name__ == '__main__':
    main()



