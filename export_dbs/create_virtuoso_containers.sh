#!/bin/bash

# Initialises one virtuoso container per dataset (see Container properties below).
# Imports the data into the dataset.
# Requirement: docker and the openlink/virtuoso-opensource-7:latest image are installed

# Container properties:
# - the container name is virtuoso_<rdf_nt_file_name>
# - the /database volume is bound to the local folder in dbs/virtuso_dbs
# - two other local folders are bound to the container mounts /queries and /results

# The script is expected to be run in a folder with the following structure ($ scripts/init-virtuoso.sh)
# ├── dbs
# │   ├── rdf_nt                          Files containing the datasets (.nt format). One container created for each such file
# │   └── virtuoso_dbs                    /database mounts of the containers, one per rdf dataset
# ├── queries                             Folder bound to /queries in every container, where the queries are read
# ├── virtuoso_results                    Folder bound to /results in every container, where the query results are written
# └── export_dbs                          Scripts, including the current script
#    └── create_virtuoso_containers.sh
 
QUERIES_DIR=queries
VIRTUOSO_DATABASES_DIR=dbs/virtuoso_dbs
VIRTUOSO_RESULTS_DIR=virtuoso_results
RDF_NT_DIR=dbs/rdf_nt
PASSWD=passwd    # The dba password for the virtuoso containers
 
# Script structure
#######################################################

# Exit on error and trace execution
set -e

# Configuration variables
DOCKER_WAIT_TIME=15
BASE_URI="http://bioseqdbbench/"

created_databases=()

# Function to test the import
test_import() {
    local container_name="$1"
    local graph_name="$2"
    local file_name="$3"

    # Test the import with a SPARQL query 
    local test_query="sparql select * where {graph <$graph_name> {?s ?p ?o}} limit 10;"
    echo "Testing import in $container_name..."
    # Execute test query and capture output
    local test_output=$(docker exec "$container_name" sh -c "isql -U dba -P $PASSWD exec=\"$test_query\"" 2>&1)

    # Verify that the query returned results (check for non-empty output containing results)
    # Extract the first line containing "Rows"
    local rows_line=$(grep -m1 "Rows" <<< "$test_output")

    # Check if the line was found
    if [[ -z "${rows_line:-}" ]]; then
        echo "Error: Could not execute the test query '$test_query'" >&2
        return 1
    fi

    # Extract the number immediately before "Rows"
    local x=$(printf '%s\n' "$rows_line" | grep -oE '[0-9]+[[:space:]]*Rows' | head -n1 | grep -oE '^[0-9]+')

    # Fallback if extraction fails (e.g., malformed line)
    if [[ -z "$x" ]]; then
        echo "Error: Could not extract row count from: $rows_line" >&2
        return 1
    fi

    # Check that x is NOT zero
    if (( x == 0 )); then
        echo "✗ Import may have failed for $file_name - no results returned for the test query $test_query"
        return 1
    else
        echo "✓ Import successful for $file_name - data verified"
        return 0
    fi
}

# Iterate over all .nt files in the data/rdf folder
for rdf_file in $RDF_NT_DIR/*.nt; do
    # Skip if no files found (glob didn't match)
    [ -e "$rdf_file" ] || continue
    
    # Extract file name without extension
    file_name="$(basename "$rdf_file" .nt)"

    # Create the database folder for this dataset
    db_folder="$VIRTUOSO_DATABASES_DIR/$file_name"
    if [ -d $db_folder ]; then
        echo "Virtuoso database $file_name exists. Skipping."
        continue
    fi
    mkdir -p "$db_folder"
    
    # Set container properties
    container_name="virtuoso_$file_name"

    echo "Creating container $container_name for dataset $file_name..."
    
    # Create the docker container with the specified mounts
    docker create --name "$container_name" \
        --env DBA_PASSWORD="$PASSWD" \
        --publish 1111:1111 \
        --publish 8890:8890 \
        -v "$(pwd)/$db_folder":/database \
        -v "$(pwd)/$QUERIES_DIR":/queries:ro \
        -v "$(pwd)/$VIRTUOSO_RESULTS_DIR":/results \
        openlink/virtuoso-opensource-7:latest
    
    # Start the container
    docker start "$container_name"
    
    # Wait for Virtuoso to initialize
    echo "Waiting for Virtuoso to initialize..."
    sleep $DOCKER_WAIT_TIME
    
    # Copy the RDF file to the container
    docker cp "$rdf_file" "$container_name":/tmp/data.nt
    
    # Import the data using Turtle loader
    graph_name="${BASE_URI}${container_name}-graph"
    import_query="DB.DBA.TTLP_MT (file_to_string_output ('/tmp/data.nt'), '$BASE_URI', '$graph_name');"
    echo "Importing data into $container_name..."
    docker exec "$container_name" sh -c "isql -U dba -P $PASSWD exec=\"$import_query\""

    # Call the function to test the import
    if test_import "$container_name" "$graph_name" "$file_name"; then
        echo "Container $container_name ready and verified. Access on port 1111"
        created_databases+=($file_name)
    fi
    
    # Stop the container to free port 1111 for the next dataset
    docker stop "$container_name"
    sleep 2
done

echo "These datasets were initialized successfully : ${created_databases[@]}"
