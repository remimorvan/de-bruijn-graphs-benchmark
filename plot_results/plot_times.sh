#! /bin/bash
set -euo pipefail
# ---
# Runs plot_times.py in plot_results/venv, created or updated as needed; the plots and plot.log go into
# ../results/<UTC time>-plot/ (or OUT_DIR), opened at the end with --open.
# Usage: plot_times.sh RUN_DIR... [-o OUT_DIR] [--engines FILE] [--all] [--dachshund] [--legend top|right] [--open]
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

DBG_PLOT_ARGV0="$0" exec "$VENV/bin/python" "$HERE/plot_times.py" "$@"
