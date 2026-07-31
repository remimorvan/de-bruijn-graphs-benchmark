#!/bin/bash

if [ $# -eq 0 ]; then
    echo "Usage: $0 <sqlite db file> <list of table names to export>"
    echo "For instance: $0 cic_gene.db node_data1 node_data2 edges1"
    echo "Set up your sqlite3 binary path first (in the script file)."
    exit 1
fi



SQLITEHOME=/home/io/Documents/rech/vizitig/soft/sqlite

DBFILE=$1
shift
TABLES=$*


tempfile=$(mktemp)
echo ".mode csv --title on" >> "$tempfile"

for t in $TABLES; do
   echo ".output /tmp/$t.csv" >> "$tempfile"
   echo "select * from $t;" >> "$tempfile"
done

echo "Executing queries on $DBFILE:"
cat "$tempfile"

$SQLITEHOME/sqlite3 $DBFILE < "$tempfile"

rm "$tempfile"
