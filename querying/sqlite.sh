#! /bin/bash
set -euo pipefail

# ---
# Lunches all .sql queries in SQLite3.
# Input: Timeout (in TODO), and file in which the result must be written.
# Output: Time taken to run the query, in csv format (written in the file given as input). 
# ---

HERE=`dirname $0`

for db in $HERE/../dbs/*_sqlite.db; do
	dbname=$(basename $db _sqlite.db)

	for query in $HERE/../querying/*/*.sql; do
		queryname=$(basename $query .sql)
		queryclassname=$(basename $(dirname $query))
		time=$( { cat $query | time timeout 100 sqlite3 $db >/dev/null; } 2>&1 \
        | awk '{printf "%.0f", $(NF-1)*1000}' )
		echo "$dbname $queryname ${time}ms";
	done
done