#! /bin/bash
set -euo pipefail

# ---
# Installs numpy and scipy into tools/scipy-venv (with $PYTHON, by default
# the Python of code/venv, at least 3.11), for utils/diameter.py. Checks the
# SHA-256 of every wheel, and skips what is already installed.
# ---

HERE="$(cd "$(dirname "$0")" && pwd)"
TOOLS="$(cd "$HERE/.." && pwd)/tools"
PYTHON="${PYTHON:-$HERE/../venv/bin/python}"
REQUIREMENTS="$HERE/scipy-requirements.txt"
VENV="$TOOLS/scipy-venv"

if [ ! -x "$VENV/bin/python" ]; then
	if ! "$PYTHON" -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2> /dev/null; then
		echo "$0: scipy needs Python 3.11 or later; set PYTHON to one ($PYTHON is not)" >&2
		exit 1
	fi
	echo "Creating $VENV..."
	mkdir -p "$TOOLS"
	"$PYTHON" -m venv "$VENV"
fi
if ! cmp -s "$REQUIREMENTS" "$VENV/requirements.txt"; then
	echo "Installing $REQUIREMENTS into $VENV..."
	"$VENV/bin/pip" install -q --only-binary :all: --require-hashes -r "$REQUIREMENTS"
	cp "$REQUIREMENTS" "${VENV:?}/requirements.txt"
fi

echo "scipy $("$VENV/bin/python" -c 'import scipy; print(scipy.__version__)')"
