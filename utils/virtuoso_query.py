import os
import subprocess
import time
from pathlib import Path
from typing import List

import query_specs
from utils.query_specs import QuerySpec
from utils.run_state import DBS_DIR

DOCKER_DBA_PASSWD='passwd'
DOCKER_START_WAIT_TIME=7     # seconds

def discover_virtuoso_dbs() -> list[str]:
    """The names of all virtuoso dbs."""
    virtuoso_dbs_dir = DBS_DIR / "virtuoso_dbs"
    dirs = sorted(virtuoso_dbs_dir.glob("*"))
    db_names = list(map(lambda d: os.path.basename(d), dirs))
    return db_names

if __name__ == '__main__':
    dbs = discover_virtuoso_dbs()
    containers = list(map(lambda db_name: f"virtuoso_{db_name}", dbs))
    all_queries = query_specs.discover_queries()
    virtuoso_queries : List[QuerySpec] = list(filter(lambda x: x.qtype == "virtuoso.sparql", all_queries))
    virtuoso_queries_name_to_docker_path = {}
    for query in virtuoso_queries:
        virtuoso_queries_name_to_docker_path[query.queryname] = Path("/", *query.path.parts[-3:])

    # TODO use Rémi's format later on
    timestamp = time.strftime("%Y-%m-%d-%H-%M")
    for container in containers:
        if "tiny" in container:
            continue
        # Start the docker
        print("Starting docker container ", container)
        subprocess.run(['docker', 'start', container])
        time.sleep(DOCKER_START_WAIT_TIME)  # time for the docker to start
        print("... done")
        # Execute the queries
        for query_name, docker_query_path in virtuoso_queries_name_to_docker_path.items():
            result_filename = f"/results/{timestamp}-{container}-{query_name}"
            isql_command = f'isql -U dba -P {DOCKER_DBA_PASSWD} < {docker_query_path} > {result_filename} 2> {result_filename}.err'
            command = "docker exec " + container + " sh -c \"" +  isql_command +"\""
            print("COMMAND ", command)
            subprocess.run(command, shell=True)  # shell=True obligatoire pour la redirection
        # Stop docker
        subprocess.run(['docker', 'stop', container])
        time.sleep(2)
        print("Stopping docker ", container)
    exit(0)

