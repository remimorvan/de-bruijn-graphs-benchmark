#! /bin/bash
set -euo pipefail

# ---
# Creates all databases of a Vizitig graph (first argument),
# and stores them in a new directory (second argument).
# ---

if [ $# -ne 2 ]; then
  echo "Usage: $0 <db_name> <output_dir>" >&2
  exit 1
fi

HERE=`dirname $0`
DBNAME="$1"
DIRNAME=`echo "$2" | sed 's![^/]$!&/!'` # Postpend a '/' to second arg if it doesn't end with one

mkdir -p "$HERE/../$2"

# Create dbs
python3 "$HERE/create_sqlite.py" "$DBNAME"
"$HERE/create_csv.sh" "$DBNAME"
"$HERE/create_parquet.sh" "$DBNAME"
"$HERE/create_pg.sh" "$DBNAME"

# Move them to new dir. Listed explicitly (not "$DBNAME"*) so a graph name
# that is a prefix of another (e.g. cic_k31_f1 vs cic_k31_f10) can't sweep up
# the other graph's files.
mv "$HOME/.vizitig/data/$DBNAME.db" \
   "$HOME/.vizitig/data/${DBNAME}_sqlite.db" \
   "$HOME/.vizitig/data/${DBNAME}.duckdb" \
   "$HOME/.vizitig/data/${DBNAME}_csv" \
   "$HOME/.vizitig/data/${DBNAME}_parquet" \
   "$HOME/.vizitig/data/${DBNAME}.lbug" \
   "$HERE/../$DIRNAME"
mv "$HERE/../$DIRNAME/$DBNAME.db" ~/.vizitig/data/

# Cleaning
rm "$HOME/.vizitig/data/.color_sequences.txt"
echo "DROP TABLE pg_unitigs; DROP TABLE pg_to;" | sqlite3 "$HERE/../$DIRNAME/${DBNAME}_sqlite.db"
rm "$HERE/../$DIRNAME/${DBNAME}_csv/pg_"*