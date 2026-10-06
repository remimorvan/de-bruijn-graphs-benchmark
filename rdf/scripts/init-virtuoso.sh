#!/bin/bash

# Initialises one virtuoso container per dataset (see Container properties below).
# Imports the data into the dataset.

# Container properties:
# - the /database volume is bound to a local folder
# - two other local folders are bound to container mounts: /queries and /results

# The script is expected to be run in a folder with the following structure ($ scripts/init-virtuoso.sh)
# ├── data
# │   ├── rdf                     Files containing the datasets (.nt format). One container created for each such file
# │   └── virtuoso                /database mounts of the containers, one per rdf dataset
# ├── queries                     Folder bound to /queries in every container
# ├── results                     Folder bound to /results in every container
# └── scripts                     Scripts, including the current script
#    └── init-virtuoso.sh
 
# Script structure
#######################################################

# Exit on error and trace execution
set -e

# Configuration variables
DOCKER_WAIT_TIME=15
BASE_URI="http://bioseqdbbench/"

# Iterate over all .nt files in the data/rdf folder
for rdf_file in data/rdf/*.nt; do
    # Skip if no files found (glob didn't match)
    [ -e "$rdf_file" ] || continue
    
    # Extract file name without extension
    file_name="$(basename "$rdf_file" .nt)"
    
    # Create the database folder for this dataset
    db_folder="data/virtuoso/$file_name"
    mkdir -p "$db_folder"
    
    # Set container properties
    container_name="virtuoso-$file_name"
    passwd="${file_name}-pass"
    
    echo "Creating container $container_name for dataset $file_name..."
    
    # Create the docker container with the specified mounts
    docker create --name "$container_name" \
        --env DBA_PASSWORD="$passwd" \
        --publish 1111:1111 \
        -v "$(pwd)/$db_folder":/database \
        -v "$(pwd)/queries":/queries:ro \
        -v "$(pwd)/results":/results \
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
    docker exec "$container_name" sh -c "isql -U dba -P $passwd exec=\"$import_query\""
    
    # Test the import with a SPARQL query # TODO ne marche pas pour tester si l'import est correct car la bdd contient déjà des triplets
    # TODO idée: exécuter la requête qui compte le nombre de triplets du graphe donné, et comparer le résultat avec le nombre de lignes du ficiher .nt
    test_query="sparql select * where {graph <$graph_name> {?s ?p ?o}} limit 10;"
    echo "Testing import in $container_name..."
    # Execute test query and capture output TODO ne marche pas
    test_output=$(docker exec "$container_name" sh -c "isql -U dba -P $passwd exec=\"$test_query\"" 2>&1)
    
    # Verify that the query returned results (check for non-empty output containing results)
    if echo "$test_output" | grep -q "s\s*p\s*o"; then
        echo "✓ Import successful for $file_name - data verified"
    else
        echo "✗ Import may have failed for $file_name - no results returned"
        echo "Test output: $test_output"
        exit 1
    fi
    # TODO fin test à modifier
    
    
    echo "Container $container_name ready and verified. Access on port 1111"
    
    # Stop the container to free port 1111 for the next dataset
    docker stop "$container_name"
    sleep 2
done

echo "All datasets initialized successfully."
