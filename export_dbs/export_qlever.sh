#! /bin/bash
set -euo pipefail

# ---
# Converts an RDF .nt file into a QLever database in dbs/<db_name>.qlever/.
# Takes as input the name of the graph/database.
# The .nt file is expected to be in dbs/<db_name>.nt (from the rdf stage).
# Needs qlever to be installed and in PATH.
# ---

if [ $# -ne 1 ]; then
	echo "Usage: $0 <db_name>" >&2
	exit 1
fi

HERE="$(cd "$(dirname "$0")" && pwd)"
DBNAME="$1"

CODE="$(cd "$HERE/.." && pwd)"
DBDIR="${DBG_DBS_DIR:-$CODE/dbs}"
TEMPLATE="$HERE/templates/Qleverfile.template"

# Check that qlever is available
if ! command -v qlever > /dev/null 2>&1; then
	echo "$0: qlever is not installed; please install it and ensure it's in PATH" >&2
	exit 1
fi

# Check that the RDF input file exists
NT_FILE="$DBDIR/${DBNAME}.nt"
if [ ! -f "$NT_FILE" ]; then
	echo "$0: missing RDF input file $NT_FILE (run the rdf stage first)" >&2
	exit 1
fi

# Create the QLever database directory
QLEVER_DIR="$DBDIR/${DBNAME}.qlever"
mkdir -p "$QLEVER_DIR"

# Copy the .nt file to the QLever directory
# cp "$NT_FILE" "$QLEVER_DIR/${DBNAME}.nt"
ln -s "$NT_FILE" "$QLEVER_DIR/${DBNAME}.nt"

# Generate description from timestamp
DESCRIPTION="QLever database for ${DBNAME} - $(date +%Y-%m-%d-%H-%M-%S)"

# Generate a random access token
ACCESS_TOKEN="$(openssl rand -hex 16)"

# The index build's memory: half the available memory, at least qlever's default 5 GB
STXXL_GB="$(cd "$CODE" && "$CODE/venv/bin/python" -c \
	'from utils.resource_cap import available_memory_mb; print(max(5, available_memory_mb() // 2 // 1024))' \
	2> /dev/null || echo 5)"

# Generate Qleverfile from template
sed -e "s|:DBNAME|${DBNAME}|g" \
    -e "s|:STXXL_MEMORY|${STXXL_GB}G|g" \
    -e "s|:DESCRIPTION|${DESCRIPTION}|g" \
    -e "s|:INPUT_FILE|${DBNAME}.nt|g" \
    -e "s|:ACCESS_TOKEN|${ACCESS_TOKEN}|g" \
    "$TEMPLATE" > "$QLEVER_DIR/Qleverfile"

# Run qlever index from the database directory
cd "$QLEVER_DIR"
if ! qlever index --name "$DBNAME" --input-files "${DBNAME}.nt" --overwrite-existing; then
	echo "$0: qlever index failed for ${DBNAME}" >&2
	exit 1
fi

# Create the materialized view for the reachability_between_annotations query
if ! (qlever start && qlever materialized-view --load directannot && qlever stop --name ${DBNAME}); then
  echo "$0: qlever creation of materialized view directannot failed" >&2
  exit 1
fi

# Clean up the .nt file (it's been indexed, we don't need the original)
rm -f "$QLEVER_DIR/${DBNAME}.nt"

echo "QLever database created: $QLEVER_DIR"
