"""
Builds <db_name>_<format>.nt files from the sqlite database of the <db_name> dataset.
<format> refers to one of the rdf formats for representing De Bruijn graphs (given as parameter).
"""
import sqlite3


import argparse
from sqlite3 import Cursor
from typing import Iterator, List, Tuple, Set

import sys
from pathlib import Path
sys.path.append(str(Path(__file__).parent.parent))
from utils.rdf_to_from_raw_data import *

"""
Creates RDF De Bruijn graph by querying SQLite representation of such graph.

Shapes schema, where sh: is any prefix used for shape names (not in the data), and : is the base prefix)
On the right, the name of the function that writes the triple, and which table is used.

When the edges are not annotated, the Unitig node also plays the role of an unitig port.
It only takes a :UnitigPort property, its :unitig property points to itself, and has no sign.

PREFIX : <http://dbgbench/>
PREFIX sh: <http://dbgbench/schema>
PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>

sh:Unitig {
  a :Unitig ;                         # iter_sequence_rdftype_triples (table nodes)
  :sequence xsd:string ;              # iter_sequence_rdftype_triples (table nodes)
  :annotation @sh:Annotation * ;      # iter_annotation_triples (table annotations)               
  :colour {                           # iter_colour_triples (table colors)
    :colour @sh:Colour ;              # iter_colour_triples (table colors)
    :colourAbundance xsd:int ;        # iter_colour_triples (table colors)
  } *
}

sh:UnitigPort {
  a :UnitigPort ;                     # iter_successor_triples (table edges)
  :unitig @sh:Unitig ;                # iter_successor_triples (table edges)
  (
    :portSign xsd:boolean             # iter_successor_triples (table edges) added when the port is created if the port is not the unitig itself
    |
    a :Unitig                         # iter_sequence_rdftype_triples, added with the unitig if the port is the unitig itself
  ) ;
  :successor @sh:UnitigPort *         # iter_successor_triples (table edges)
}

sh:Colour {
  a :Colour ;                         # iter_colours (table color_names)
  :colourName xsd:string              # iter_colours (table color_names)
}

sh:Annotation {                       
  a :Annotation ;                     # iter_annotations (table annotation_names) 
  :annotationType xsd:string ;        # iter_annotations (table annotation_names) 
  :annotationName xsd:string ;        # iter_annotations (table annotation_names) 
  :annotationFullname xsd:string ;    # iter_annotations (table annotation_names) 
}

sh:GraphInfo {
  a :GraphInfo ;                      # iter_graph_info (table graph_info)
  :graphName xsd:string ;             # iter_graph_info (table graph_info)
  :k xsd:int                          # iter_graph_info (table graph_info)            
}

"""

def literal (value: str) -> str:
    """The N-Triples literal of the string `value`."""
    escaped = value.replace('\\', '\\\\').replace('"', '\\"').replace('\n', '\\n').replace('\r', '\\r')
    return f'"{escaped}"'


def iter_graph_info (cur: Cursor, nb_digits_for_nodes: int, created_ports: Tuple[Set[str], Set[str]]) -> Iterator[str]:
    for row in cur.execute("SELECT name, k FROM graph_info"):
        yield f'<{GRAPH_INFO_IRI}> <{GRAPHINFO_NAME_PRED_IRI}> {literal(row[0])} .'
        yield f'<{GRAPH_INFO_IRI}> <{GRAPHINFO_K_PRED_IRI}> {row[1]} .'


def iter_colours (cur: Cursor, nb_digits_for_nodes: int, created_ports: Tuple[Set[str], Set[str]]) -> Iterator[str]:
    """Constructs the colour nodes and their names from table color_names"""
    for row in cur.execute("SELECT id, name FROM color_names"):
        colour_node = make_colour_node(row[0])
        yield (f'<{colour_node}> '
               f'<{RDF_TYPE}> '
               f'<{COLOUR_CLASS}> .')
        yield (f'<{colour_node}> '
               f'<{COLOUR_NAME_PRED_IRI}> '
               f'{literal(row[1])} .')


def iter_successor_triples (cur: Cursor, nb_digits_for_nodes: int, created_ports: Tuple[Set[str], Set[str]]) -> Iterator[str]:
    """Constructs the successor triples and the ports using the edges table"""

    def create_port_triples(unitig_id, created_ports_set, port_sign) -> List[str]:
        result = list()
        if unitig_id not in created_ports_set:
            unitig_iri = make_unitig_node(unitig_id, nb_digits_for_nodes)
            port_iri = make_port_node(unitig_id, nb_digits_for_nodes, port_sign)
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
        yield (f'<{make_port_node(src_unitig_id, nb_digits_for_nodes, src_port_sign)}> '
               f'<{SUCCESSOR_PRED_IRI}> '
               f'<{make_port_node(tgt_unitig_id, nb_digits_for_nodes, tgt_port_sign)}> .')
#        yield (f'<{make_port_node(tgt_unitig_id, not tgt_port_sign)}> '
#               f'<{SUCCESSOR_PRED_IRI}> '
#               f'<{make_port_node(src_unitig_id, not src_port_sign)}> .')


def iter_sequence_rdftype_triples (cur: Cursor, nb_digits_for_nodes: int, created_ports=None) -> Iterator[str]:
    """Constructs the sequence triples from the sequences table, and also adds the rdf:type triples for unitigs"""
    for row in cur.execute("SELECT node, sequence FROM nodes"):
        subject = make_unitig_node(row[0], nb_digits_for_nodes)
        yield f'<{subject}> <{SEQUENCE_PRED_IRI}> {literal(row[1])} .'
        yield f'<{subject}> <{RDF_TYPE}> <{UNITIG_CLASS}> .'


def iter_colour_triples (cur: Cursor, nb_digits_for_nodes: int, created_ports=None) -> Iterator[str]:
    """Constructs the colour and abundance triples of unitigs from table colors_by_line"""

    for row in cur.execute("SELECT node, colorid, abundance FROM colors"):
        colour_reif_node = make_colour_reif_blank_node(row[0], row[1])
        yield f'<{make_unitig_node(row[0], nb_digits_for_nodes)}> <{COLOUR_PRED_IRI}> <{colour_reif_node}> .'
        yield f'<{colour_reif_node}> <{COLOUR_PRED_IRI}> <{make_colour_node(row[1])}> .'
        yield f'<{colour_reif_node}> <{COLOUR_ABUNDANCE_PRED_IRI}> {row[2]} .'


def iter_annotations (cur: Cursor, nb_digits_for_nodes: int, created_ports=None) -> Iterator[str]:
    """Iterates over the unitig annotations from table annotations"""
    for row in cur.execute("SELECT id, type, name, fullname FROM annotation_names"):
        annotation_node = make_annotation_node(row[0])
        yield f'<{annotation_node}> <{RDF_TYPE}> <{ANNOTATION_CLASS}> .'
        yield f'<{annotation_node}> <{ANNOTATION_TYPE_PRED_IRI}> {literal(row[1])} .'
        yield f'<{annotation_node}> <{ANNOTATION_NAME_PRED_IRI}> {literal(row[2])} .'
        yield f'<{annotation_node}> <{ANNOTATION_FULLNAME_PRED_IRI}> {literal(row[3])} .'


def iter_annotation_triples (cur: Cursor, nb_digits_for_nodes: int, created_ports=None) -> Iterator[str]:
    """Iterates over the unitig annotations from table annotations"""
    for row in cur.execute("SELECT node, annotationid FROM annotations"):
        yield f'<{make_unitig_node(row[0], nb_digits_for_nodes)}> <{ANNOTATION_PRED_IRI}> <{make_annotation_node(row[1])}> .'

def iter_annotation_triples_string_annotations (cur: Cursor, nb_digits_for_nodes: int, created_ports=None) -> Iterator[str]:
    """Iterates over the unitig annotations from tables annotations and annotation_names.
    Creates annotation triples with a string value for the annotations (and not an annotation node)."""
    for row in cur.execute("SELECT node, fullname "
                           "FROM annotations JOIN annotation_names "
                           "WHERE annotations.annotationid = annotation_names.id"):
        yield f'<{make_unitig_node(row[0], nb_digits_for_nodes)}> <{ANNOTATION_PRED_IRI}> {literal(row[1])} .'


def _export (cur: Cursor, output_nt_path: Path, nb_digits_for_nodes: int,
             iterators: List) -> None:
    """Exports sqlite db to .nt using a list of triple-creating iterators."""
    created_ports: Tuple[Set[str], Set[str]] = (set(), set())
    with open(output_nt_path, 'w') as f:
        for iterator in iterators:
            for triple in iterator(cur=cur, created_ports=created_ports, nb_digits_for_nodes=nb_digits_for_nodes):
                f.write(triple + '\n')


def export_with_annotation_nodes (cur: Cursor, output_nt_path: Path, nb_digits_for_nodes: int) -> None:
    _export(cur, output_nt_path, nb_digits_for_nodes,
            [iter_graph_info, iter_colours, iter_annotations,
                    iter_successor_triples, iter_sequence_rdftype_triples,
                    iter_colour_triples, iter_annotation_triples])

def export_with_annotation_strings (cur: Cursor, output_nt_path: Path, nb_digits_for_nodes: int) -> None:
    _export(cur, output_nt_path, nb_digits_for_nodes,
            [iter_graph_info, iter_colours,
                    iter_successor_triples, iter_sequence_rdftype_triples,
                    iter_colour_triples, iter_annotation_triples_string_annotations])


def export_with_colour_edges (cur: Cursor, output_nt_path: Path) -> None:
    raise ValueError("Not implemented")
    #_export(cur, output_nt_path,
    #        [iter_graph_info, iter_sequence_rdftype_triples, iter_successor_triples,
    #                iter_colour_triples, iter_colour_degree_triples, iter_colour_triples_with_colour_edges])


def process_db(db_name: str, path_to_db: Path, output_dir: Path, annotation_type: str = "node") -> None:
    """Writes an .nt file to the given output directory."""
    with (sqlite3.connect(Path(path_to_db)) as db_connector):
        cur = db_connector.cursor()
        # Determine the number of nodes
        cur.execute("SELECT COUNT(*) FROM nodes")
        nb_nodes = cur.fetchone()[0]
        nb_digits_for_nodes = len(str(nb_nodes))
        output_nt_path: Path = output_dir / f"{db_name}.nt"
        if annotation_type == "node":
            export_with_annotation_nodes(cur, output_nt_path, nb_digits_for_nodes)
        elif annotation_type == "string":
            export_with_annotation_strings(cur, output_nt_path, nb_digits_for_nodes)
        else:
            raise ValueError(f"Unknown annotation type: {annotation_type}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Export RDF from an sqlite database.")
    parser.add_argument("--vizitig-db-name", type=str,
                        help="The name of a vizitig database to be used as source.")
    parser.add_argument("--db-path", type=str,
                        help="The sqlite database file used as source when --vizitig-db-name is not present.")
    parser.add_argument("--nt-output-dir", type=str, required=True,
                        help="The directory where result .nt files are written. Directory must exist.")
    parser.add_argument("--annotation-type", type=str, choices=["node", "string"],
                        default="node",
                        help="The annotation type to use. Valid values: 'node', 'string'.")

    args = parser.parse_args()


    output_dir = Path(args.nt_output_dir)
    if not output_dir.exists():
        raise ValueError(f"The output directory {output_dir} must exist.")

    vizitig_db_name = args.vizitig_db_name
    db_path = args.db_path
    if vizitig_db_name and db_path or not vizitig_db_name and not db_path:
        raise ValueError(f"Exactly one of the arguments --vizitig-db-name or --db-path must be present.")

    if vizitig_db_name is None:
        db_path = Path(db_path)
    else:
        from vizitig.env_var import VIZITIG_DIR  # type: ignore[import-untyped]
        db_path = VIZITIG_DIR / "data" / f"{vizitig_db_name}.sqlite"
    if not db_path.exists():
        raise ValueError(f"Database file {db_path} does not exist.")

    process_db(db_path.stem, db_path, output_dir, args.annotation_type)


if __name__ == '__main__':
    main()



