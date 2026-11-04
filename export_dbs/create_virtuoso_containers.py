#!/usr/bin/env python3
"""Creates and loads Virtuoso Docker containers for datasets.

This script creates Docker containers for each RDF dataset, loads the data,
and stops them (ready to be started later during benchmark execution).

Usage as a script:
    python create_virtuoso_containers.py [--rdf-dir PATH] [--db-dir PATH] [--results-dir PATH]

Usage as a module:
    from create_virtuoso_containers import create_and_load_container
    create_and_load_container("graph_name")
"""

import argparse
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Tuple

# Default paths relative to the code directory
CODE_DIR = Path(__file__).resolve().parent.parent
DBA_PASSWORD = "passwd"
DOCKER_WAIT_TIME = 15
STOP_WAIT_TIME = 10
DOCKER_IMAGE = "openlink/virtuoso-opensource-7:latest"

# Default directories (can be overridden via command line)
VIRTUOSO_DATABASES_DIR = CODE_DIR / "dbs" / "virtuoso_dbs"
VIRTUOSO_RESULTS_DIR = CODE_DIR / "virtuoso_results"
RDF_NT_DIR = CODE_DIR / "dbs" / "rdf_nt"
VIRTUOSO_QUERIES_DIR = CODE_DIR / "virtuoso_queries"

# Base URI for RDF graphs
BASE_URI = "http://bioseqdbbench/"


def error_output(exc: subprocess.SubprocessError) -> str:
    """The failed command's stderr, after the exception's message for a timeout or when there is no stderr."""
    stderr = getattr(exc, "stderr", None)
    if isinstance(stderr, bytes):
        stderr = stderr.decode(errors="replace")
    stderr = stderr.strip() if stderr else ""
    if not stderr:
        return str(exc)
    return f"{exc}: {stderr}" if isinstance(exc, subprocess.TimeoutExpired) else stderr


def isql_output(completed: subprocess.CompletedProcess[str], lines: int = 20) -> str:
    """The end of isql's output, stdout included: isql reports its errors there."""
    return "\n".join((completed.stderr + completed.stdout).strip().splitlines()[-lines:])


def stop_container(container_name: str) -> None:
    """Stops the container if it can, so that a failure stays the one reported."""
    try:
        subprocess.run(["docker", "stop", container_name], capture_output=True, timeout=5)
    except (subprocess.SubprocessError, OSError):
        pass


class VirtuosoError(Exception):
    """Raised when container creation or data loading fails."""


def create_and_load_container(db_name: str, rdf_nt_file: Path | None = None, 
                               rdf_nt_dir: Path | None = None, 
                               db_dir: Path | None = None,
                               results_dir: Path | None = None,
                               queries_dir: Path | None = None) -> Tuple[str, bool]:
    """Creates a Virtuoso Docker container for a dataset and loads RDF data.
    
    This function:
    1. Creates the database directory in dbs/virtuoso_dbs/
    2. Creates a Docker container with appropriate mounts
    3. Starts the container
    4. Copies the .nt file to /tmp/data.nt in the container
    5. Imports the data using TTL loader
    6. Runs CHECKPOINT to persist the data
    7. Stops the container
    
    Args:
        db_name: The name of the database/graph (without extension)
        rdf_nt_file: Path to the .nt file. If None, uses rdf_nt_dir/{db_name}.nt
        rdf_nt_dir: Directory containing .nt files (default: RDF_NT_DIR)
        db_dir: Directory for database storage (default: VIRTUOSO_DATABASES_DIR)
        results_dir: Directory for results (default: VIRTUOSO_RESULTS_DIR)
        queries_dir: Directory for queries (default: VIRTUOSO_QUERIES_DIR)
        
    Returns:
        The container name (virtuoso_{db_name}) and whether created (true) or already existing (false)
        
    Raises:
        VirtuosoError: If any step fails
    """
    # Use provided directories or defaults
    effective_rdf_dir = rdf_nt_dir if rdf_nt_dir is not None else RDF_NT_DIR
    effective_db_dir = db_dir if db_dir is not None else VIRTUOSO_DATABASES_DIR
    effective_results_dir = results_dir if results_dir is not None else VIRTUOSO_RESULTS_DIR
    effective_queries_dir = queries_dir if queries_dir is not None else VIRTUOSO_QUERIES_DIR
    
    container_name = f"virtuoso_{db_name}"
    
    # Determine the RDF file path
    # Try both <db_name>.nt (for full pipeline)
    if rdf_nt_file is None:
        rdf_nt_file = effective_rdf_dir / f"{db_name}.nt"

    if not rdf_nt_file.exists():
        raise VirtuosoError(f"RDF file not found: {rdf_nt_file}. Expected {db_name}.nt")
    
    # Create database directory
    db_folder = effective_db_dir / db_name
    db_folder.mkdir(parents=True, exist_ok=True)
    
    # Ensure queries and results directories exist
    effective_queries_dir.mkdir(parents=True, exist_ok=True)
    effective_results_dir.mkdir(parents=True, exist_ok=True)
    
    # Check if container already exists
    try:
        result = subprocess.run(
            ["docker", "inspect", container_name],
            capture_output=True,
            timeout=5
        )
        if result.returncode == 0:
            print(f"Container {container_name} already exists. Skipping.")
            return container_name, False
    except (subprocess.SubprocessError, OSError):
        pass
    
    print(f"Creating container {container_name} for dataset {db_name}...")

    # Create the Docker container
    try:
        docker_command = (f"docker create --name {container_name} "
                          f"--env DBA_PASSWORD={DBA_PASSWORD} "
                          f"--publish 1111:1111 "
                          f"--publish 8890:8890 "
                          f"-v {db_folder}:/database "
                          f"-v {effective_queries_dir}:/queries "
                          f"-v {effective_results_dir}:/results "
                          f"{DOCKER_IMAGE}")
        print(docker_command)
        subprocess.run(docker_command, shell=True, check=True, timeout=30, capture_output=True)
#        subprocess.run(
#            [
#                "docker", "create", "--name", container_name,
#                "--env", f"DBA_PASSWORD={DBA_PASSWORD}",
#                "--publish", "1111:1111",
#                "--publish", "8890:8890",
#                "-v", f"{db_folder}:/database",
#                "-v", f"{effective_queries_dir}:/queries",
#                "-v", f"{effective_results_dir}:/results",
#                DOCKER_IMAGE
#            ],
#            timeout=30,
#            check=True
#        )
        print(f"  Container {container_name} created.")
    except subprocess.SubprocessError as exc:
        raise VirtuosoError(f"Failed to create container {container_name}: {error_output(exc)}")
    
    # Start the container
    try:
        subprocess.run(
            ["docker", "start", container_name],
            capture_output=True,
            timeout=10,
            check=True
        )
        print(f"  Container {container_name} started.")
    except subprocess.SubprocessError as exc:
        raise VirtuosoError(f"Failed to start container {container_name}: {error_output(exc)}")
    
    # Wait for Virtuoso to initialize
    print(f"  Waiting for Virtuoso to initialize...")
    time.sleep(DOCKER_WAIT_TIME)
    
    # Copy the RDF file to the container
    try:
        subprocess.run(
            ["docker", "cp", str(rdf_nt_file), f"{container_name}:/tmp/data.nt"],
            capture_output=True,
            timeout=300,
            check=True
        )
        print(f"  RDF file copied to container.")
    except subprocess.SubprocessError as exc:
        stop_container(container_name)
        raise VirtuosoError(f"Failed to copy RDF file to container {container_name}: {error_output(exc)}")
    
    # Import the data using TTL loader
    graph_name = f"{BASE_URI}{container_name}-graph"
    import_query = f"DB.DBA.TTLP_MT (file_to_string_output ('/tmp/data.nt'), '{BASE_URI}', '{graph_name}');"
    
    # Write import query to temp file to avoid shell escaping issues
    import_query_file = effective_queries_dir / f"import_{uuid.uuid4().hex}.sparql"
    try:
        import_query_file.write_text(import_query)
        container_import_path = f"/queries/{import_query_file.name}"
        
        try:
            print(f"  Importing data...")
            imported = subprocess.run(
                [
                    "docker", "exec", container_name,
                    "sh", "-c",
                    f"isql -U dba -P {DBA_PASSWORD} < {container_import_path}"
                ],
                capture_output=True,
                text=True,
                timeout=1200
            )
            if imported.returncode != 0:
                stop_container(container_name)
                raise VirtuosoError(
                    f"Failed to import data into container {container_name}: {isql_output(imported)}"
                )
            print(f"  Data imported successfully.")
        finally:
            import_query_file.unlink(missing_ok=True)
    except subprocess.SubprocessError as exc:
        stop_container(container_name)
        raise VirtuosoError(f"Error importing data: {exc}")
    
    # Run CHECKPOINT to ensure data is persisted to disk
    checkpoint_query = "CHECKPOINT;"
    checkpoint_file = effective_queries_dir / f"checkpoint_{uuid.uuid4().hex}.sparql"
    try:
        checkpoint_file.write_text(checkpoint_query)
        container_checkpoint_path = f"/queries/{checkpoint_file.name}"
        
        try:
            print(f"  Running CHECKPOINT...")
            checkpointed = subprocess.run(
                [
                    "docker", "exec", container_name,
                    "sh", "-c",
                    f"isql -U dba -P {DBA_PASSWORD} < {container_checkpoint_path}"
                ],
                capture_output=True,
                text=True,
                timeout=60
            )
            if checkpointed.returncode != 0:
                stop_container(container_name)
                raise VirtuosoError(
                    f"CHECKPOINT failed in container {container_name}: {isql_output(checkpointed)}"
                )
            print(f"  CHECKPOINT completed.")
        finally:
            checkpoint_file.unlink(missing_ok=True)
    except subprocess.SubprocessError as exc:
        stop_container(container_name)
        raise VirtuosoError(f"Error running CHECKPOINT: {exc}")
    
    # Stop the container (it will be started when needed for queries)
    try:
        print(f"  Stopping container...")
        subprocess.run(
            ["docker", "stop", container_name],
            capture_output=True,
            timeout=STOP_WAIT_TIME
        )
        print(f"  Container {container_name} stopped and ready for use.")
    except subprocess.SubprocessError:
        pass  # Ignore stop failures, container might already be stopped
    
    return container_name, True


def create_all_containers(rdf_dir: Path | None = None, db_dir: Path | None = None,
                         results_dir: Path | None = None, queries_dir: Path | None = None) -> Tuple[list[str],list[str]]:
    """Creates containers for all .nt files in the RDF directory.
    
    Args:
        rdf_dir: Directory containing .nt files
        db_dir: Directory for database storage
        results_dir: Directory for results
        queries_dir: Directory for queries
        
    Returns:
        List of created container names / List of already existing container names
    """
    effective_rdf_dir = rdf_dir if rdf_dir is not None else RDF_NT_DIR
    
    if not effective_rdf_dir.exists():
        raise VirtuosoError(f"RDF directory not found: {effective_rdf_dir}")
    
    created = []
    existing = []
    for rdf_file in sorted(effective_rdf_dir.glob("*.nt")):
        db_name = rdf_file.stem
        print(f"\nProcessing {db_name}...")
        try:
            container_name, was_created = create_and_load_container(
                db_name,
                rdf_nt_file=rdf_file,
                rdf_nt_dir=None,  # Use the provided rdf_file directly
                db_dir=db_dir,
                results_dir=results_dir,
                queries_dir=queries_dir
            )
            if was_created:
                created.append(container_name)
            else:
                existing.append(container_name)
        except VirtuosoError as e:
            print(f"  Error: {e}")
    
    return created, existing


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Create Virtuoso Docker containers and load RDF data."
    )
    parser.add_argument("db_name", type=str, nargs="?", default=None,
                       help="Name of the database/graph to create (optional). If not provided, creates containers for all .nt files.")
    parser.add_argument("--rdf-dir", type=Path, default=None,
                       help=f"Directory with .nt files (default: {RDF_NT_DIR})")
    parser.add_argument("--db-dir", type=Path, default=None,
                       help=f"Database directory (default: {VIRTUOSO_DATABASES_DIR})")
    parser.add_argument("--results-dir", type=Path, default=None,
                       help=f"Results directory (default: {VIRTUOSO_RESULTS_DIR})")
    parser.add_argument("--queries-dir", type=Path, default=None,
                       help=f"Queries directory (default: {VIRTUOSO_QUERIES_DIR})")
    args = parser.parse_args()
    
    try:
        if args.db_name:
            # Create a single container
            container_name, created = create_and_load_container(
                args.db_name,
                rdf_nt_file=None,  # Will look in rdf_dir
                rdf_nt_dir=args.rdf_dir,
                db_dir=args.db_dir,
                results_dir=args.results_dir,
                queries_dir=args.queries_dir
            )
            if created:
                print(f"\nSuccessfully created container: {container_name}")
            else:
                print(f"\nContainer {container_name} already exists. Not created.")
        else:
            # Create all containers
            created_names, existing = create_all_containers(
                rdf_dir=args.rdf_dir,
                db_dir=args.db_dir,
                results_dir=args.results_dir,
                queries_dir=args.queries_dir
            )
            if created_names:
                print(f"\nSuccessfully created containers: {', '.join(created_names)}")
            if existing:
                print(f"\nContainers non created because already existing: {', '.join(existing)}")
            if not created_names and not existing:
                print("No containers were created.")
    except VirtuosoError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
