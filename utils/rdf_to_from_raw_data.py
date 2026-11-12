BASE_IRI = "http://dbgbench/"
COLOUR_CLASS = BASE_IRI + "Colour"
ANNOTATION_CLASS = BASE_IRI + "Annotation"
UNITIG_CLASS = BASE_IRI + "Unitig"
UNITIG_PORT_CLASS = BASE_IRI + "UnitigPort"
GRAPH_INFO_IRI = BASE_IRI + "GraphInfo"
RDF_TYPE = "http://www.w3.org/1999/02/22-rdf-syntax-ns#type"

UNITIG_NODE_PREFIX = BASE_IRI + "unitig_"
UNITIG_PORT_NODE_PREFIX = BASE_IRI + "unitig_port_"
COLOUR_NODE_PREFIX = BASE_IRI + "colour_"
ANNOTATION_NODE_PREFIX = BASE_IRI + "annotation_"

DESCRIPTION_PRED_IRI = BASE_IRI + "description"
OFFSET_PRED_IRI = BASE_IRI + "offset"
SEQUENCE_PRED_IRI = BASE_IRI + "sequence"
UNITIG_PRED_IRI = BASE_IRI + "unitig"
PORT_SIGN_PRED_IRI = BASE_IRI + "portSign"
COLOUR_PRED_IRI = BASE_IRI + "colour"
ANNOTATION_PRED_IRI = BASE_IRI + "annotation"
ANNOTATION_TYPE_PRED_IRI = BASE_IRI + "annotationType"
ANNOTATION_NAME_PRED_IRI = BASE_IRI + "annotationName"
ANNOTATION_FULLNAME_PRED_IRI = BASE_IRI + "annotationFullname"
SUCCESSOR_PRED_IRI = BASE_IRI + "successor"
ABUNDANCE_PRED_IRI = BASE_IRI + "abundance"
TOTALDEGREE_PRED_IRI = BASE_IRI + "totalDegree"
DEGREE_PRED_IRI = BASE_IRI + "degree"
EDGE_SOURCE_PRED_IRI = BASE_IRI + "edgeSource"
EDGE_TARGET_PRED_IRI = BASE_IRI + "edgeTarget"
COLOUR_NAME_PRED_IRI = BASE_IRI + "name"
GRAPHINFO_K_PRED_IRI = BASE_IRI + "k"
GRAPHINFO_NAME_PRED_IRI = BASE_IRI + "name"
XSD_BYTE = "http://www.w3.org/2001/XMLSchema#byte"
TRUE_RDF = '"true"^^<http://www.w3.org/2001/XMLSchema#boolean>'
FALSE_RDF = '"false"^^<http://www.w3.org/2001/XMLSchema#boolean>'



def make_unitig_node(node_id: str, nb_digits_for_nodes: int) -> str:
    """Generates the RDF node corresponding to a node name (i.e. int from table nodes)"""

    # Blank node variant
    # return f'_:node_{node_id}'

    # IRI variant
    return f'{UNITIG_NODE_PREFIX}{str(node_id).zfill(nb_digits_for_nodes)}'

def unmake_unitig_node(unitig_node_str) -> str:
    """Returns the node id that was used to construct this unitig node"""
    return str(int(unitig_node_str[len(UNITIG_NODE_PREFIX):]))

def make_port_node(node_id: str, nb_digits_for_nodes: int, sign: bool | None) -> str:
    """Generates the RDF node corresponding to a port.
    If the sign is None, then the port is the unitig itself."""
    if sign is None:
        return make_unitig_node(node_id, nb_digits_for_nodes)
    else:
        return f'{UNITIG_PORT_NODE_PREFIX}{str(node_id).zfill(nb_digits_for_nodes)}_{"pos" if sign else "neg"}'

def make_colour_node(colour_idx: int) -> str:
    """A colour node from a colour id"""
    return f'{COLOUR_NODE_PREFIX}{colour_idx}'


def make_colour_reif_blank_node(node_id: str, colour_idx: int) -> str:
    return f'_:colour_{node_id}_{colour_idx}'


def make_annotation_node(annotation_id: int) -> str:
    """An annotation node from an annotation id"""
    return f'{ANNOTATION_NODE_PREFIX}{annotation_id}'


def unmake_colour_node(colour_node_str) -> str:
    """The colour id that was used to create this colour node"""
    return colour_node_str[len(COLOUR_NODE_PREFIX):]