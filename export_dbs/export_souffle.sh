#! /bin/bash
set -euo pipefail

# ---
# Builds dbs/<db_name>.souffle/ from dbs/<db_name>.sqlite: one tab-separated
# <relation>.facts per relation of queries/schema.dl, without header.
# Takes as input the name of the DBG.
# ---

if [ $# -ne 1 ]; then
	echo "Usage: $0 <db_name>" >&2
	exit 1
fi

HERE="$(cd "$(dirname "$0")" && pwd)"
DBNAME="$1"
case "$DBNAME" in
	""|*[!A-Za-z0-9._-]*)
		echo "$0: invalid graph name '$DBNAME' (letters, digits, '.', '_', '-' only)" >&2
		exit 1 ;;
esac

DBDIR="${DBG_DBS_DIR:-$(cd "$HERE/.." && pwd)/dbs}"
SOURCE="$DBDIR/$DBNAME.sqlite"
TARGET="$DBDIR/$DBNAME.souffle"

if [ ! -f "$SOURCE" ]; then
	echo "$0: $SOURCE not found" >&2
	exit 1
fi
if [ -e "$TARGET" ]; then
	echo "$0: $TARGET already exists" >&2
	exit 1
fi

# text values holding a tab or a newline, which a .facts file cannot hold
# (nodes.sequence is not checked: nucleotides only)
BAD="$(sqlite3 -readonly -bail "$SOURCE" "
	SELECT 'color_names' FROM color_names WHERE instr(name, char(9)) OR instr(name, char(10)) OR instr(name, char(13))
	UNION SELECT 'annotation_names' FROM annotation_names
		WHERE instr(type || name || fullname, char(9)) OR instr(type || name || fullname, char(10))
			OR instr(type || name || fullname, char(13))
	UNION SELECT 'graph_info' FROM graph_info WHERE instr(name, char(9)) OR instr(name, char(10)) OR instr(name, char(13));")"
if [ -n "$BAD" ]; then
	echo "$0: text with a tab or a newline in: $(echo "$BAD" | tr '\n' ' ')" >&2
	exit 1
fi

WORK="$(mktemp -d "$DBDIR/.${DBNAME}.souffle.XXXXXX")"
trap 'rm -rf "${WORK:?}"' EXIT
# list mode: values unquoted (tabs mode quotes some in sqlite3 3.53)
sqlite3 -readonly -bail "$SOURCE" <<EOF
.headers off
.mode list
.separator "\t" "\n"
.once '${WORK:?}/nodes.facts'
SELECT node, sequence FROM nodes;
.once '${WORK:?}/edges.facts'
SELECT source, target, leftsign, rightsign FROM edges;
.once '${WORK:?}/color_names.facts'
SELECT id, name FROM color_names;
.once '${WORK:?}/colors.facts'
SELECT node, colorid, abundance FROM colors;
.once '${WORK:?}/annotation_names.facts'
SELECT id, type, name, fullname FROM annotation_names;
.once '${WORK:?}/annotations.facts'
SELECT node, annotationid FROM annotations;
.once '${WORK:?}/graph_info.facts'
SELECT name, k FROM graph_info;
EOF
mv "${WORK:?}" "${TARGET:?}"
trap - EXIT
