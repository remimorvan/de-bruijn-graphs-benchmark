#!/bin/bash
# Needs docker running


if [ $# -ne 1 ]; then
  echo "Usage: $0 <format number>" >&2
  echo "       <format number> is 1 or 2" >&2
  exit 1
fi

FORMAT=$1
DB_NAME=cic_k31_f1

RDF_GRAPH_NAME=${DB_NAME}_${FORMAT}
DB_DIR=$RDF_GRAPH_NAME.qlever
NT_FILE=$RDF_GRAPH_NAME.nt

mkdir $DB_DIR
cp Qleverfile_$FORMAT $DB_DIR/Qleverfile
cp ../de-bruin-graphs-benchmark-git/create_dbs/output/$NT_FILE $DB_DIR/
cd $DB_DIR
echo "-------------------------------------"
echo "Running qlever index"
qlever index
if [ $? -ne 0 ]; then
    exit 1
fi

echo "-------------------------------------"
echo "Running qlever start"
qlever start
if [ $? -ne 0 ]; then
    exit 1
fi

echo "-------------------------------------"
echo "Running qlever ui"
qlever ui   
if [ $? -ne 0 ]; then
    exit 1
fi
