"""QLever SPARQL query execution.

This module provides the query execution interface for QLever using the
`qlever query` command-line tool. QLever does not accept queries via stdin
redirection, so queries are passed as command-line arguments using shell
expansion.

Note: QLever commands must be run from the database directory.
"""

import subprocess
import sys
from pathlib import Path


def query(query_file: Path, timeout_s: float = 60) -> subprocess.CompletedProcess[str]:
    """Execute a SPARQL query file using `qlever query` with CSV output.
    
    Since QLever does not accept queries via stdin redirection, we use shell
    command substitution to pass the query file contents as an argument:
        qlever query --accept text/csv "$(cat <query_file>)"
    
    Args:
        query_file: Path to a file containing the SPARQL query
        timeout_s: Timeout in seconds for query execution
        
    Returns:
        CompletedProcess with returncode, stdout (query results), stderr
    """
    # Use shell expansion to read query from file and pass as argument
    # --accept text/csv ensures CSV output format
    cmd = ['qlever', 'query', '--accept', 'text/csv', '"$(cat {query_file})"']

    try:
        return subprocess.run(
            cmd,
            shell=True,
            capture_output=True,
            text=True,
            timeout=timeout_s
        )
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(
            cmd, 1, "", f"Error: no answer within {timeout_s} s"
        )
    except OSError as exc:
        return subprocess.CompletedProcess(
            cmd, 1, "", f"Error: could not execute query: {exc}"
        )


def main() -> None:
    """CLI entry point for QLever query execution.
    
    Usage: python utils/qlever_query.py QUERY_FILE [--timeout SECONDS]
    
    Reads the query from QUERY_FILE, executes it with `qlever query`,
    and outputs the results to stdout.
    """
    import argparse
    
    parser = argparse.ArgumentParser(description="Execute a SPARQL query file on QLever.")
    parser.add_argument("query_file", type=Path, help="Path to file containing SPARQL query")
    parser.add_argument("--timeout", type=float, default=60, help="Query timeout in seconds")
    args = parser.parse_args()
    
    if not args.query_file.exists():
        sys.exit(f"Error: {args.query_file} not found")
    
    result = query(args.query_file, timeout_s=args.timeout)
    
    # Write stdout and stderr
    sys.stdout.write(result.stdout)
    sys.stderr.write(result.stderr)
    sys.exit(result.returncode)


if __name__ == "__main__":
    main()
