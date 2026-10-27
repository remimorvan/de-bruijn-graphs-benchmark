#! /bin/bash
set -euo pipefail
# ---
# Runs plot_times.py in plot_results/venv, created or updated as needed.
# Usage: plot_times.sh RUN_DIR... [-o OUT_DIR] [--engines FILE] [--all] [--dachshund] [--legend top|right]
# ---

HERE="$(cd "$(dirname "$0")" && pwd)"
VENV="$HERE/venv"

if [ ! -x "$VENV/bin/python" ]; then
	echo "Creating $VENV..." >&2
	python3 -m venv "$VENV"
fi
if ! cmp -s "$HERE/requirements.txt" "$VENV/requirements.txt"; then
	echo "Installing $HERE/requirements.txt into $VENV..." >&2
	"$VENV/bin/pip" install -q -r "$HERE/requirements.txt"
	cp "$HERE/requirements.txt" "$VENV/requirements.txt"
fi

exec "$VENV/bin/python" "$HERE/plot_times.py" "$@"
