#!/bin/bash

# Run every query on every dataset.

# This script can be run (many times) after init-virtuoso.sh has been run (once).

# The script is expected to be run in a folder with the following structure ($ scripts/exec-queries.sh)
# ├── data
# │   └── virtuoso                Folders with virtuoso databases, one per dataset. Also yield the names of the virtuoso docker containers
# ├── queries                     The sparql queries, one per file, with extension .sparql. Bound to /queries in the virtuoso docker container.
# ├── results                     Write the results. Bound to /results in the virtuoso docker container
# └── scripts                     Scripts, including the current script
#    ├── init-virtuoso.sh
#    └── exec-queries.sh


# Script structure
#######################################################

# Exit on error
set -e

# Configuration
DOCKER_WAIT_TIME=0

# Function to execute all queries on a given container
execute_queries() {
    local container_name="$1"
    local timestamp="$2"
    local passwd="${container_name#virtuoso-}-pass"

    # Execute each query file
    for query_file in queries/*.sparql; do
        # Skip if no files found
        [ -e "$query_file" ] || continue
        
        local query_name
        query_name=$(basename "$query_file" .sparql)
        local result_filename="${timestamp}-${container_name}-${query_name}"
        
        echo "Executing query $query_name on $container_name..."
        
        # Execute the query and write results to the results folder
        docker exec "$container_name" sh -c "isql -U dba -P $passwd exec=\"$(cat $query_file)\"" > "results/$result_filename"
        
        echo "Results written to results/$result_filename"
    done
}

# Main script
# Generate timestamp (without seconds) for all result files
timestamp=$(date +%Y%m%d-%H%M)

# Iterate over all dataset folders in data/virtuoso
for dataset_dir in data/virtuoso/*/; do
    # Skip if no folders found
    [ -d "$dataset_dir" ] || continue
    
    # Extract dataset name (remove trailing slash)
    dataset_name=$(basename "$dataset_dir")
    container_name="virtuoso-$dataset_name"
    
    echo "Processing dataset: $dataset_name (container: $container_name)"
    
    # Start the container
    docker start "$container_name"
    
    # Wait for Virtuoso to initialize
    echo "Waiting for Virtuoso to initialize in $container_name..."
    sleep $DOCKER_WAIT_TIME
    
    # Execute all queries
    execute_queries "$container_name" "$timestamp"
    
    # Stop the container only if DOCKER_WAIT_TIME is not 0
    if [ "$DOCKER_WAIT_TIME" -ne 0 ]; then
        docker stop "$container_name"
        sleep 2
    fi
    
done

echo "All queries executed successfully."
