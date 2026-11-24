#! /bin/bash
set -euo pipefail

# ---
# Master installer for the de Bruijn graphs benchmark prerequisites.
# Installs all database engines, tools, runtimes, and Python dependencies
# into tools/ and venv/, working identically on macOS and Linux (Grid'5000).
# ---

HERE="$(cd "$(dirname "$0")" && pwd)"
CODE_DIR="$(cd "$HERE/.." && pwd)"
TOOLS="$CODE_DIR/tools"
BIN_DIR="$TOOLS/bin"

mkdir -p "$TOOLS" "$BIN_DIR"
export PATH="$BIN_DIR:$PATH"

# 1. Ensure basic POSIX utilities are available
ensure_base_tools() {
	local missing=()
	for tool in curl unzip tar gzip; do
		if ! command -v "$tool" > /dev/null 2>&1; then
			missing+=("$tool")
		fi
	done
	if [ ${#missing[@]} -gt 0 ]; then
		if command -v sudo-g5k > /dev/null 2>&1; then
			echo "Installing missing base tools (${missing[*]}) using sudo-g5k..."
			sudo-g5k apt update && sudo-g5k apt install -y "${missing[@]}"
		elif command -v sudo > /dev/null 2>&1; then
			echo "Installing missing base tools (${missing[*]}) using sudo..."
			sudo apt update && sudo apt install -y "${missing[@]}"
		else
			echo "$0: missing required base tools: ${missing[*]}" >&2
			exit 1
		fi
	fi
}

echo "=== 1/12 aria2c ==="
ensure_base_tools
"$HERE/aria2.sh"

echo
echo "=== 2/12 SQLite ==="
"$HERE/sqlite.sh"

echo
echo "=== 3/12 DuckDB ==="
"$HERE/duckdb.sh"

echo
echo "=== 4/12 DuckPGQ ==="
"$HERE/duckpgq.sh" || echo "! DuckPGQ not installed: export_all.sh and the benchmark's DuckPGQ queries will fail"

# Kùzu, disabled
# echo
# echo "=== Kùzu ==="
# "$HERE/kuzu.sh"

echo
echo "=== 5/12 LadybugDB ==="
"$HERE/lbug.sh"

echo
echo "=== 6/12 Neo4j Community, Java & Driver ==="
"$HERE/neo4j.sh"

echo
echo "=== 7/12 Neo4j Graph Data Science ==="
"$HERE/gds.sh"

echo
echo "=== 8/12 Virtuoso ==="
"$HERE/virtuoso.sh" || echo "! Virtuoso not installed: the benchmark's Virtuoso queries will fail"

echo
echo "=== 9/12 Python Virtual Environment ==="
"$HERE/venv.sh"

echo
echo "=== 10/12 scipy ==="
"$HERE/scipy.sh"

echo
echo "=== 11/12 QLever ==="
"$HERE/qlever.sh" || echo "! QLever not installed: the benchmark's QLever queries will fail"

echo
echo "=== 12/12 Soufflé ==="
"$HERE/souffle.sh" || echo "! Soufflé not installed: the benchmark's Soufflé queries will fail"

echo
echo "=========================================================="
echo "All prerequisites installed successfully!"
echo "Tools directory: $TOOLS"
echo "Bin directory:   $BIN_DIR"
echo "=========================================================="
echo "Versions:"
echo "  aria2c:    $("$BIN_DIR/aria2c" --version | head -1)"
echo "  sqlite3:   $("$BIN_DIR/sqlite3" --version | cut -d' ' -f1,2)"
echo "  duckdb-1.5: $("$BIN_DIR/duckdb-1.5" --version 2>&1 | tail -1)"
echo "  duckdb-2.0: $("$BIN_DIR/duckdb-2.0" -no-agent --version 2>&1 | tail -1)"
DUCKPGQ_VERSION="$(awk '$1 == "version" { print $2 }' "$HERE/duckpgq.sha256")"
if [ -d "$TOOLS/duckpgq-$DUCKPGQ_VERSION" ]; then
	echo "  duckpgq:   $DUCKPGQ_VERSION"
else
	echo "  duckpgq:   not installed"
fi
# echo "  kuzu:      $("$BIN_DIR/kuzu" --version 2>&1 | head -1)"  # Kùzu, disabled
echo "  lbug:      $("$BIN_DIR/lbug" --version 2>&1 | head -1)"
echo "  java:      $(JAVA_HOME="$TOOLS/java" "$TOOLS/java/bin/java" -version 2>&1 | head -1)"
echo "  neo4j:     $(JAVA_HOME="$TOOLS/java" "$TOOLS/neo4j/bin/neo4j" version)"
echo "  gds:       $(ls "$TOOLS/gds/")"
if [ -x "$BIN_DIR/virtuoso-t" ]; then
	echo "  virtuoso:  $({ "$BIN_DIR/virtuoso-t" +help 2>&1 || true; } | sed -n 2p)"
else
	echo "  virtuoso:  not installed"
fi
if [ -x "$BIN_DIR/qlever-server" ]; then
	echo "  qlever:    $("$BIN_DIR/qlever-server" --version 2>&1 | head -1 | awk '{print $NF}')"
else
	echo "  qlever:    not installed"
fi
if [ -x "$BIN_DIR/souffle" ]; then
	echo "  souffle:   $("$BIN_DIR/souffle" --version 2>&1 | sed -n 's/^Version: //p')"
else
	echo "  souffle:   not installed"
fi
echo "  scipy:     $("$TOOLS/scipy-venv/bin/python" -c 'import scipy; print(scipy.__version__)')"
echo "  python:    $("$CODE_DIR/venv/bin/python" --version)"
echo "  vizitig:   $("$CODE_DIR/venv/bin/python" -c "import importlib.metadata; print(importlib.metadata.version('vizitig'))")"
echo "=========================================================="
echo "To use the tools in your shell, run:"
echo "  source venv/bin/activate"
echo "or:"
echo "  export PATH=\"$BIN_DIR:\$PATH\""
echo "=========================================================="
