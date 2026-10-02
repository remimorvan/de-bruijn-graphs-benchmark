#!/usr/bin/env python3
"""Runs the Cypher query read on stdin on the Neo4j server at URI, and prints
its result as CSV, header line first, formatted as the Kùzu CLI's csv mode
does. A failed query prints `Error: <code>: <message>` on stderr and exits 1.

Usage: tools/neo4j-venv/bin/python utils/neo4j_query.py URI [--timeout SECONDS]
"""

import argparse
import sys
from typing import Any

import neo4j  # type: ignore[import-not-found]


def text(value: Any) -> str:
    """`value` as the Kùzu CLI prints it, before CSV quoting."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "True" if value else "False"
    if isinstance(value, float):
        return f"{value:f}"
    if isinstance(value, list):
        return "[" + ",".join(text(v) for v in value) + "]"
    return str(value)


def field(value: Any) -> str:
    """`value` as the Kùzu CLI's csv mode prints it."""
    printed = text(value)
    if printed == "" or any(c in printed for c in ',"\n\r'):
        return '"' + printed.replace('"', '""') + '"'
    return printed


def main() -> None:
    parser = argparse.ArgumentParser(description="Runs the Cypher query read on stdin on a Neo4j server.")
    parser.add_argument("uri", help="the server's Bolt URI, e.g. bolt://127.0.0.1:7687")
    parser.add_argument("--timeout", type=float, help="server-side transaction timeout, in seconds")
    args = parser.parse_args()
    query = sys.stdin.read().strip()
    if query.endswith(";"):
        query = query[:-1]
    out = sys.stdout
    try:
        with neo4j.GraphDatabase.driver(args.uri, auth=None) as driver, driver.session() as session:
            result = session.run(neo4j.Query(query, timeout=args.timeout))
            out.write(",".join(result.keys()) + "\n")
            for record in result:
                out.write(",".join(field(v) for v in record.values()) + "\n")
    except neo4j.exceptions.Neo4jError as exc:
        print(f"Error: {exc.code}: {exc.message}", file=sys.stderr)
        sys.exit(1)
    except (neo4j.exceptions.DriverError, OSError) as exc:
        print(f"Error: {type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
