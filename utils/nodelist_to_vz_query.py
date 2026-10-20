"""Converts a node list, as the bicoloured_bubbles query outputs it, into a
vizitig frontend query: [0, 4, 86] -> NodeId(0) OR NodeId(4) OR NodeId(86).

Usage: python utils/nodelist_to_vz_query.py '[0, 4, 86]'
Reads stdin if no argument is given.
"""

import re
import sys


def nodelist_to_vz_query(nodelist: str) -> str:
    """The vizitig query matching the nodes whose ids appear in `nodelist`."""
    return " OR ".join(f"NodeId({node})" for node in re.findall(r"\d+", nodelist))


if __name__ == "__main__":
    print(nodelist_to_vz_query(" ".join(sys.argv[1:]) if len(sys.argv) > 1 else sys.stdin.read()))
