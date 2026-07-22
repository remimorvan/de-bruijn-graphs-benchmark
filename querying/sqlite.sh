#! /bin/bash
set -euo pipefail

# ---
# Lunches all .sql queries in SQLite3.
# Usage: sqlite.sh [timeout_ms]   (redirect stdout to a file to save results)
#   timeout_ms: per-query timeout in milliseconds (default 100000 = 100s).
#               Queries exceeding it get the value TIMEOUT.
# Output: CSV on stdout, header "database,query class,query,time (in ms)".
#         The query class is the query's directory; the query field is quoted
#         because parametric labels may contain commas.
#
# A query may be parametric: if a "<queryname>.params" file sits next to
# "<queryname>.sql", the query is a template with <PLACEHOLDER> tokens and the
# params file supplies concrete values, one line per (graph, parameter instance):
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

# Per-query timeout, given in milliseconds, converted to (fractional) seconds
# for `timeout`. Defaults to 100s to match the previous hard-coded value.
TIMEOUT_MS="${1:-100000}"
TIMEOUT_S=$(awk -v ms="$TIMEOUT_MS" 'BEGIN{printf "%.3f", ms/1000}')

# CSV header.
echo "database,query class,query,time (in ms)"

# emit <dbname> <queryclass> <label> <value>  (value is a ms number or TIMEOUT)
# Prints one CSV row to stdout. The query field is quoted because parametric
# labels may contain commas.
emit() {
	local dbname="$1" queryclass="$2" label="$3" value="$4"
	echo "$dbname,$queryclass,\"$label\",$value"
}

# run_sql <dbname> <db> <queryclass> <label> <sql-text>
# Times a single query and emits one CSV row.
# Uses bash's `time` keyword with an explicit TIMEFORMAT so we always report
# wall-clock ('%R', real seconds) regardless of the shell or /usr/bin/time
# variant. sqlite's own stdout/stderr are discarded; only the timing is kept.
run_sql() {
	local dbname="$1" db="$2" queryclass="$3" label="$4" sql="$5"
	local secs status value
	secs=$( TIMEFORMAT='%R'; { time timeout "$TIMEOUT_S" sqlite3 "$db" <<<"$sql" >/dev/null 2>&1; } 2>&1 ) \
		&& status=0 || status=$?
	if [[ $status -eq 124 ]]; then
		value=TIMEOUT
	else
		value=$(awk -v s="$secs" 'BEGIN{printf "%.0f", s*1000}')
	fi
	emit "$dbname" "$queryclass" "$label" "$value"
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

for db in $HERE/../dbs/*_sqlite.db; do
	dbname=$(basename $db _sqlite.db)

	for query in $HERE/../querying/*/*.sql $HERE/../querying/*/*.sql.sh; do
		[ -e "$query" ] || continue   # skip a glob that matched nothing

		# A query is either a static ".sql" (optionally carrying <PLACEHOLDER>
		# tokens) or a ".sql.sh" generator that prints SQL given the parameter
		# values as positional arguments (used when the query's shape depends on
		# a parameter, e.g. a number of joins that grows with K).
		if [[ "$query" == *.sql.sh ]]; then
			base="${query%.sql.sh}"; generator=1
		else
			base="${query%.sql}"; generator=0
		fi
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
					# Build the SQL: a generator is called with the values as args;
					# a static template has its placeholders substituted in file order.
					if [[ $generator -eq 1 ]]; then
						sql=$(bash "$query" "${vals[@]}")
					else
						sql=$(cat "$query")
						for i in "${!placeholders[@]}"; do
							sql=${sql//${placeholders[$i]}/${vals[$i]}}
						done
					fi
					# Label carries the parameter values: queryname[v1,v2,...].
					label="$queryname["
					for i in "${!vals[@]}"; do
						label+="${vals[$i]}"
						[[ $i -lt $(( ${#vals[@]} - 1 )) ]] && label+=","
					done
					label+="]"
					run_sql "$dbname" "$db" "$queryclass" "$label" "$sql"
				done
			done
		elif [[ $generator -eq 0 ]]; then
			# Non-parametric static query: run verbatim. (Generators require a
			# .params file, so a generator with none is skipped.)
			run_sql "$dbname" "$db" "$queryclass" "$queryname" "$(cat "$query")"
		fi
	done
done
