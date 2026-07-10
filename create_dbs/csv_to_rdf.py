#!/usr/bin/env python3
"""
Convert CSV data to RDF graph in N-Triples (NT) format.

This script reads a CSV file and converts it to an RDF graph,
outputting the triples in N-Triples format.
"""

BASE_IRI = "http://example.org/"
COLOUR_CLASS = BASE_IRI + "Colour"
UNITIG_CLASS = BASE_IRI + "Unitig"
RDF_TYPE = "http://www.w3.org/1999/02/22-rdf-syntax-ns#type"

DESCRIPTION_PRED_IRI = BASE_IRI + "description"
OFFSET_PRED_IRI = BASE_IRI + "offset"
SEQUENCE_PRED_IRI = BASE_IRI + "sequence"
SOMETHING_PRED_IRI = BASE_IRI + "something"
HAS_COLOUR_PRED_IRI = BASE_IRI + "hasColour"
SUCCESSOR_PRED_IRI = BASE_IRI + "successor"

import csv
from typing import Dict, Iterator, List, Optional


def process_node_data2(filename: str, colour_offset_map: Dict[int, str]) -> Iterator[str]:
    with open(filename, 'r') as f:
        reader = csv.DictReader(f)
        buffer: List[Dict[str, str]] = []

        for row in reader:
            buffer.append(row)
            if len(buffer) == 4:
                id_val: Optional[str] = None
                desc_val: str = ""
                offset_val: str = ""

                for r in buffer:
                    key: str = r['key'].strip('"')
                    value: str = r['value'].strip('"')
                    if key == 'id':
                        id_val = value
                    elif key == 'description':
                        desc_val = value
                    elif key == 'offset':
                        offset_val = value

                if id_val is not None:
                    subject: str = BASE_IRI + id_val
                    colour_offset_map[int(offset_val)] = subject
                    yield f'<{subject}> <{RDF_TYPE}> <{COLOUR_CLASS}> .'
                    yield f'<{subject}> <{DESCRIPTION_PRED_IRI}> "{desc_val}" .'
                    yield f'<{subject}> <{OFFSET_PRED_IRI}> "{offset_val}" .'

                buffer = []


def append_iterator_to_file(iterator: Iterator[str], filename: str) -> None:
    with open(filename, 'a') as f:
        for line in iterator:
            f.write(line + '\n')


def make_blank_node(node_id: str) -> str:
    return f'_:node_{node_id}'


def process_node_data1(filename: str, colour_offset_map: Dict[int, str]) -> Iterator[str]:
    with open(filename, 'r') as f:
        reader = csv.DictReader(f)
        
        for line_num, row in enumerate(reader, start=2):
            try:
                name: str = row['name'].strip('"')
                key_str: str = row['key'].strip('"')
                value: str = row['value'].strip('"')
                
                key = int(key_str)
            except ValueError as e:
                raise ValueError(f"{filename}:{line_num}: {e}") from e
            except KeyError as e:
                raise KeyError(f"{filename}:{line_num}: missing column {e}") from e
            
            subject = make_blank_node(name)
            
            if key == -1:
                yield f'{subject} <{RDF_TYPE}> <{UNITIG_CLASS}> .'
                yield f'{subject} <{SEQUENCE_PRED_IRI}> "{value}" .'
            elif key == -2:
                yield f'{subject} <{SOMETHING_PRED_IRI}> "{value}" .'
            else:
                colour_offset = -key - 10
                if colour_offset in colour_offset_map:
                    colour_node = colour_offset_map[colour_offset]
                    yield f'{subject} <{HAS_COLOUR_PRED_IRI}> <{colour_node}> .'
                else:
                    raise KeyError(f"{filename}:{line_num}: Colour offset {colour_offset} not found in colour_offset_map")


def process_edges1(filename: str) -> Iterator[str]:
    with open(filename, 'r') as f:
        reader = csv.DictReader(f)
        
        for line_num, row in enumerate(reader, start=2):
            try:
                source: str = row['source'].strip('"')
                target: str = row['target'].strip('"')
            except KeyError as e:
                raise KeyError(f"{filename}:{line_num}: missing column {e}") from e
            
            source_node = make_blank_node(source)
            target_node = make_blank_node(target)
            yield f'{source_node} <{SUCCESSOR_PRED_IRI}> {target_node} .'


def main() -> None:
    colour_offset_map: Dict[int, str] = {}
    append_iterator_to_file(
        process_node_data2('data/node_data2.csv', colour_offset_map),
        '/tmp/output.nt'
    )
    append_iterator_to_file(
        process_node_data1('data/node_data1.csv', colour_offset_map),
        '/tmp/output.nt'
    )
    append_iterator_to_file(
        process_edges1('data/edges1.csv'),
        '/tmp/output.nt'
    )


if __name__ == '__main__':
    main()


