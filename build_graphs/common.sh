# Sourced by the build scripts: the code worktree's vizitig and Python, and
# the compaction of a built graph.

CODE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VIZITIG="$CODE_DIR/venv/bin/vizitig"
VENV_PYTHON="$CODE_DIR/venv/bin/python"

# Compacts the graph $1 of $VIZITIG_DIR (utils/compact.py); a failure only warns, and returns 1.
compact_graph() {
	if "$VENV_PYTHON" "$CODE_DIR/utils/compact.py" "${VIZITIG_DIR:-$HOME/.vizitig}/data/$1.db"; then
		return 0
	fi
	echo "Warning: compaction failed; $1 is kept uncompacted." >&2
	return 1
}
