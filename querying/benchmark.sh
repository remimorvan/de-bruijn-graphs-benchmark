#! /bin/bash
set -euo pipefail

# ---
# Lunches all .sql and .py queries against SQLite, DuckDB and/or vizitig.
# Usage: benchmark.sh [timeout_ms] [engines]  (redirect stdout to save results)
#   timeout_ms: per-query timeout in milliseconds (default 100000 = 100s).
#               Queries exceeding it get the value TIMEOUT.
#   engines:    comma-separated subset of "sqlite3,duckdb,vizitig" (default all).
#               SQL queries (.sql / .sql.sh) run on sqlite3 (dbs/<graph>_sqlite.db)
#               and duckdb (dbs/<graph>.duckdb, opened -readonly). Python queries
#               (.py, using vizitig + networkx) run on the "vizitig" engine, as
#               `venv/bin/python <query.py> <graph> <params...>`.
# Output: CSV on stdout, header "database,engine,query class,query,time (in ms)".
#         The query class is the query's directory; the query field is quoted
#         because parametric labels may contain commas. A query an engine cannot
#         run (lock, rejected SQL, missing db file, python error) gets the value
#         ERROR; the engine's full error message is written verbatim to stderr (a
#         sidecar log). Keep the CSV and the messages apart with, e.g.:
#             ./benchmark.sh 5000 > results.csv 2> errors.log
#
# A query may be parametric: if a "<queryname>.params" file sits next to
# "<queryname>.sql" or "<queryname>.py", it is a template whose <PLACEHOLDER>
# tokens (SQL) / positional args (.py / .sql.sh generator) are supplied by the
# params file, one line per (graph, parameter instance):
#     <dbname>  <VALUE_FOR_FIRST_PLACEHOLDER>  <VALUE_FOR_SECOND_PLACEHOLDER> ...
# Placeholders are filled, in file order, by the header line of the params file
# (the "# <dbname> <PLACEHOLDER_A> <PLACEHOLDER_B> ..." comment).
#
# A params value may be a comma-separated union of single values and/or numeric
# ranges "start:stop:step" (step optional, default 1; both ends inclusive), e.g.
#     1:20:1,20:30:2,30:50:5
# expands to 1..20, then 22 24 26 28 30, then 35 40 45 50 (overlaps deduped).
# Every field is expanded and the Cartesian product across fields is run.
# ---

HERE=`dirname $0`
DBDIR="$HERE/../dbs"
PYTHON="$HERE/../venv/bin/python"   # venv with vizitig + networkx (for .py queries)
PY_ENGINE=vizitig                   # engine label for Python (.py) queries

# Per-query timeout, given in milliseconds, converted to (fractional) seconds
# for `timeout`. Defaults to 100s to match the previous hard-coded value.
TIMEOUT_MS="${1:-100000}"
TIMEOUT_S=$(awk -v ms="$TIMEOUT_MS" 'BEGIN{printf "%.3f", ms/1000}')

# Engines to run: comma-separated subset of "sqlite3,duckdb,vizitig" (default all).
ENGINES="${2:-sqlite3,duckdb,$PY_ENGINE}"
IFS=',' read -r -a ENGINE_LIST <<< "$ENGINES"
for engine in "${ENGINE_LIST[@]}"; do
	case "$engine" in
		sqlite3|duckdb|"$PY_ENGINE") ;;
		*) echo "benchmark.sh: unknown engine '$engine' (want sqlite3, duckdb and/or $PY_ENGINE)" >&2; exit 2 ;;
	esac
done

# engine_selected <engine> -- is <engine> in the requested ENGINE_LIST?
engine_selected() {
	local e
	for e in "${ENGINE_LIST[@]}"; do [[ "$e" == "$1" ]] && return 0; done
	return 1
}

# Rows are buffered here and sorted at the end so that output is ordered by
# (query class, query, database, engine) -- keeping the sqlite3/duckdb/vizitig
# lines of one query on consecutive rows. Each buffered line is prefixed with
# tab-separated sort keys (stripped before printing). Sorting needs the whole
# run, so nothing is printed until it completes.
BODY=$(mktemp)
trap 'rm -f "$BODY"' EXIT

# emit <dbname> <engine> <queryclass> <label> <value>  (value: ms / TIMEOUT / ERROR)
# Buffers one CSV row (query field quoted, as labels may contain commas), tagged
# with sort keys: query class, query, database, then a fixed engine rank so the
# engines keep their sqlite3 < duckdb < vizitig order rather than alphabetical.
emit() {
	local dbname="$1" engine="$2" queryclass="$3" label="$4" value="$5" rank
	case "$engine" in
		sqlite3) rank=1 ;;
		duckdb)  rank=2 ;;
		"$PY_ENGINE") rank=3 ;;
		*) rank=9 ;;
	esac
	printf '%s\t%s\t%s\t%d\t%s,%s,%s,"%s",%s\n' \
		"$queryclass" "$label" "$dbname" "$rank" \
		"$dbname" "$engine" "$queryclass" "$label" "$value" >> "$BODY"
}

# log_error <dbname> <engine> <queryclass> <label> <errfile> [note]
# Writes a verbatim error block for one failed (engine, query) to stderr -- the
# sidecar log that keeps the CSV on stdout clean. Redirect with `2> errors.log`.
# If <errfile> is empty/absent, the process left no message (e.g. killed by the
# OS on OOM); we say so unless an explicit <note> is given.
log_error() {
	local dbname="$1" engine="$2" queryclass="$3" label="$4" errfile="$5" note="${6:-}"
	{
		echo "===== ERROR | $dbname | $engine | $queryclass | $label ====="
		[[ -n "$note" ]] && echo "$note"
		if [[ -n "$errfile" && -s "$errfile" ]]; then
			cat "$errfile"
		elif [[ -z "$note" ]]; then
			echo "(no stderr captured; process likely killed, e.g. OOM/OS)"
		fi
		echo
	} >&2
}

# emit_result <dbname> <engine> <queryclass> <label> <status> <secs> <errfile>
# Maps an exit status to a CSV value and emits the row (logging ERRORs verbatim).
# Uses bash's `time` (TIMEFORMAT='%R') upstream so <secs> is wall-clock, engine-
# and shell-independent. Status: 124 -> TIMEOUT, 0 -> <ms>, else -> ERROR.
emit_result() {
	local dbname="$1" engine="$2" queryclass="$3" label="$4" status="$5" secs="$6" errfile="$7" value
	if [[ $status -eq 124 ]]; then
		value=TIMEOUT
	elif [[ $status -eq 0 ]]; then
		value=$(awk -v s="$secs" 'BEGIN{printf "%.0f", s*1000}')
	else
		value=ERROR
		log_error "$dbname" "$engine" "$queryclass" "$label" "$errfile"
	fi
	emit "$dbname" "$engine" "$queryclass" "$label" "$value"
}

# run_sql <dbname> <queryclass> <label> <sql-text>
# Runs the SQL on each selected SQL engine (sqlite3/duckdb) and emits one row
# each. The engine's own stdout/stderr are discarded; only the timing is kept.
# A missing db file for an engine yields ERROR.
run_sql() {
	local dbname="$1" queryclass="$2" label="$3" sql="$4"
	local engine dbfile secs status errfile
	local cmd=()
	for engine in "${ENGINE_LIST[@]}"; do
		case "$engine" in
			sqlite3) dbfile="$DBDIR/${dbname}_sqlite.db"; cmd=(sqlite3 "$dbfile") ;;
			duckdb)  dbfile="$DBDIR/${dbname}.duckdb";     cmd=(duckdb -readonly "$dbfile") ;;
			*) continue ;;   # non-SQL engine (e.g. vizitig): not for SQL queries
		esac
		if [[ ! -e "$dbfile" ]]; then
			emit "$dbname" "$engine" "$queryclass" "$label" ERROR
			log_error "$dbname" "$engine" "$queryclass" "$label" "" "db file not found: $dbfile"
			continue
		fi
		# Capture the engine's own stderr to a temp file (its stdout is discarded).
		# The `time` keyword's report still reaches the captured group stderr.
		errfile=$(mktemp)
		secs=$( TIMEFORMAT='%R'; { time timeout "$TIMEOUT_S" "${cmd[@]}" <<<"$sql" >/dev/null 2>"$errfile"; } 2>&1 ) \
			&& status=0 || status=$?
		emit_result "$dbname" "$engine" "$queryclass" "$label" "$status" "$secs" "$errfile"
		rm -f "$errfile"
	done
}

# run_py <dbname> <queryclass> <label> <pyfile> [param-values...]
# Runs a Python (.py) query on the vizitig engine (if selected), invoked as
# `venv/bin/python <pyfile> <graph> <param-values...>`. The graph is the vizitig
# graph name (same as <dbname>). stdout is discarded; only the timing is kept.
run_py() {
	local dbname="$1" queryclass="$2" label="$3" pyfile="$4"; shift 4
	engine_selected "$PY_ENGINE" || return 0
	if [[ ! -e "$PYTHON" ]]; then
		emit "$dbname" "$PY_ENGINE" "$queryclass" "$label" ERROR
		log_error "$dbname" "$PY_ENGINE" "$queryclass" "$label" "" "python not found: $PYTHON"
		return 0
	fi
	local secs status errfile
	errfile=$(mktemp)
	secs=$( TIMEFORMAT='%R'; { time timeout "$TIMEOUT_S" "$PYTHON" "$pyfile" "$dbname" "$@" >/dev/null 2>"$errfile"; } 2>&1 ) \
		&& status=0 || status=$?
	emit_result "$dbname" "$PY_ENGINE" "$queryclass" "$label" "$status" "$secs" "$errfile"
	rm -f "$errfile"
}

# expand_field <field>
# Expands one params field into its list of values, printed one per line.
# A field is a comma-separated union of items; each item is either a single
# value or a numeric range "start:stop:step" (step optional, default 1; both
# ends inclusive, via seq). Values are deduped preserving first-seen order.
# Always prints at least one line (the raw field, if nothing else expanded), so
# callers never face an empty array (unsafe under `set -u` in bash 3.2).
expand_field() {
	local field="$1" item start stop step v w found oldifs="$IFS"
	local out=() uniq=()
	# Split the field on commas into positional params, then restore IFS.
	IFS=','; set -- $field; IFS="$oldifs"
	for item in "$@"; do
		if [[ "$item" == *:* ]]; then
			IFS=':' read -r start stop step <<< "$item"
			step="${step:-1}"
			for v in $(seq "$start" "$step" "$stop"); do out[${#out[@]}]="$v"; done
		else
			out[${#out[@]}]="$item"
		fi
	done
	[[ ${#out[@]} -eq 0 ]] && out=("$field")   # never empty (safe under set -u)
	# Dedup, preserving first-seen order.
	for v in "${out[@]}"; do
		found=0
		if [[ ${#uniq[@]} -gt 0 ]]; then
			for w in "${uniq[@]}"; do [[ "$w" == "$v" ]] && { found=1; break; }; done
		fi
		[[ $found -eq 0 ]] && uniq[${#uniq[@]}]="$v"
	done
	printf '%s\n' "${uniq[@]}"
}

# Discover graphs from the canonical SQLite files; each graph's DuckDB export is
# dbs/<graph>.duckdb (resolved per engine inside run_sql).
for db in "$DBDIR"/*_sqlite.db; do
	dbname=$(basename $db _sqlite.db)

	for query in $HERE/../querying/*/*.sql $HERE/../querying/*/*.sql.sh $HERE/../querying/*/*.py; do
		[ -e "$query" ] || continue   # skip a glob that matched nothing

		# Query kinds:
		#   sql       - static ".sql", optionally with <PLACEHOLDER> tokens
		#   generator - ".sql.sh" that prints SQL given the params as args (shape
		#               depends on a parameter, e.g. joins that grow with MAXDIST)
		#   py        - ".py" vizitig/networkx query, run with the params as args
		# A ".py" and a ".sql" in the same class can share one ".params" file when
		# they share a basename (e.g. reachability_oneend.{sql,py,params}).
		case "$query" in
			*.sql.sh) base="${query%.sql.sh}"; qtype=generator ;;
			*.py)     base="${query%.py}";     qtype=py ;;
			*)        base="${query%.sql}";    qtype=sql ;;
		esac
		queryname=$(basename "$base")
		queryclass=$(basename "$(dirname "$query")")
		params="$base.params"

		if [[ -f "$params" ]]; then
			# Parametric query. Read placeholder names from the header comment,
			# then run once per params row matching this graph.
			read -r -a placeholders < <(grep -m1 '^#.*<dbname>' "$params" | sed 's/^#//')
			# placeholders[0] is the "<dbname>" header cell; drop it.
			placeholders=("${placeholders[@]:1}")

			grep -v '^[[:space:]]*#' "$params" | grep -E "^${dbname}[[:space:]]" | \
			while read -r rowdb values; do
				read -r -a rawvals <<< "$values"

				# Expand each field (ranges/unions) and take the Cartesian product
				# across fields. Combos are space-joined tuples; params values never
				# contain spaces, so they split back cleanly. (Seeded with one empty
				# tuple; expand_field always yields >=1 value, so combos stays
				# non-empty -- safe under `set -u` in bash 3.2.)
				combos=("")
				for field in "${rawvals[@]}"; do
					expanded=()
					while IFS= read -r ev; do expanded[${#expanded[@]}]="$ev"; done \
						< <(expand_field "$field")
					new_combos=()
					for c in "${combos[@]}"; do
						for e in "${expanded[@]}"; do
							if [[ -z "$c" ]]; then
								new_combos[${#new_combos[@]}]="$e"
							else
								new_combos[${#new_combos[@]}]="$c $e"
							fi
						done
					done
					combos=("${new_combos[@]}")
				done

				for combo in "${combos[@]}"; do
					read -r -a vals <<< "$combo"
					# Label carries the parameter values: queryname[v1,v2,...].
					label="$queryname["
					for i in "${!vals[@]}"; do
						label+="${vals[$i]}"
						[[ $i -lt $(( ${#vals[@]} - 1 )) ]] && label+=","
					done
					label+="]"
					# Dispatch by kind: a generator is called with the values as
					# args to produce SQL; a static template has its placeholders
					# substituted in file order; a .py is run with the values.
					if [[ "$qtype" == py ]]; then
						run_py "$dbname" "$queryclass" "$label" "$query" "${vals[@]}"
					elif [[ "$qtype" == generator ]]; then
						run_sql "$dbname" "$queryclass" "$label" "$(bash "$query" "${vals[@]}")"
					else
						sql=$(cat "$query")
						for i in "${!placeholders[@]}"; do
							sql=${sql//${placeholders[$i]}/${vals[$i]}}
						done
						run_sql "$dbname" "$queryclass" "$label" "$sql"
					fi
				done
			done
		elif [[ "$qtype" == sql ]]; then
			# Non-parametric static query: run verbatim.
			run_sql "$dbname" "$queryclass" "$queryname" "$(cat "$query")"
		elif [[ "$qtype" == py ]]; then
			# Non-parametric Python query (e.g. tips.py takes only the graph name).
			run_py "$dbname" "$queryclass" "$queryname" "$query"
		fi
		# A generator with no .params file is skipped (it requires parameters).
	done
done

# Emit the header, then the buffered rows sorted by query class, query, database
# and engine rank (columns 1-4 of BODY); column 5 onward is the CSV row itself.
# LC_ALL=C for a stable byte-order sort. The query column is a lexicographic sort
# (so e.g. "[0,10]" precedes "[0,2]").
echo "database,engine,query class,query,time (in ms)"
LC_ALL=C sort -t$'\t' -k1,1 -k2,2 -k3,3 -k4,4n "$BODY" | cut -f5-
