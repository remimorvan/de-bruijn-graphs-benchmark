#! /bin/bash
set -euo pipefail

# ---
# Sets up the Python virtual environment for the benchmark in code/venv.
# Ensures Python >= 3.11, installs vizitig, vizibridge, networkdisk, networkx,
# mypy, and types-networkx, and links tools/bin into PATH.
# ---

HERE="$(cd "$(dirname "$0")" && pwd)"
CODE_DIR="$(cd "$HERE/.." && pwd)"
TOOLS="$CODE_DIR/tools"
VENV="$CODE_DIR/venv"

# Find a suitable Python binary (>= 3.11)
find_python() {
	if [ -n "${PYTHON:-}" ] && "$PYTHON" -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then
		echo "$PYTHON"
		return 0
	fi
	for candidate in python3.13 python3.12 python3.11 python3; do
		if command -v "$candidate" > /dev/null 2>&1; then
			if "$candidate" -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then
				echo "$(command -v "$candidate")"
				return 0
			fi
		fi
	done
	return 1
}

if [ ! -x "$VENV/bin/python" ]; then
	PYTHON_BIN="$(find_python || true)"
	if [ -z "$PYTHON_BIN" ]; then
		# If missing on Grid'5000, attempt to install via sudo-g5k or sudo
		if command -v sudo-g5k > /dev/null 2>&1; then
			echo "Python >= 3.11 not found. Attempting to install via sudo-g5k..."
			sudo-g5k apt update && sudo-g5k apt install -y python3 python3-venv python3-pip
			PYTHON_BIN="$(find_python || true)"
		elif command -v sudo > /dev/null 2>&1; then
			echo "Python >= 3.11 not found. Attempting to install via sudo..."
			sudo apt update && sudo apt install -y python3 python3-venv python3-pip
			PYTHON_BIN="$(find_python || true)"
		fi
	fi

	if [ -z "$PYTHON_BIN" ]; then
		echo "$0: Python >= 3.11 is required but could not be found." >&2
		exit 1
	fi

	echo "Creating virtual environment at $VENV with $PYTHON_BIN..."
	"$PYTHON_BIN" -m venv "$VENV"
fi

echo "Checking Python benchmark dependencies in $VENV..."
"$VENV/bin/pip" install -q --upgrade pip

# Install benchmark python dependencies
"$VENV/bin/pip" install -q \
	"vizitig @ git+https://gitlab.inria.fr/vizisoft/vizitig.git@c9ae844f1e87ea7d75a91bdb911ddda246878f53" \
	"vizibridge>=0.6.2" \
	"networkdisk>=1.1.9" \
	"networkx>=2.8" \
	"mypy>=1.14" \
	"types-networkx"

# Ensure tools/bin is added to venv/bin/activate if not already present
ACTIVATE="$VENV/bin/activate"
if [ -f "$ACTIVATE" ]; then
	HOOK='export PATH="'"$TOOLS"'/bin:$PATH"'
	if ! grep -qF "$TOOLS/bin" "$ACTIVATE"; then
		echo "" >> "$ACTIVATE"
		echo "# Add benchmark tools/bin to PATH" >> "$ACTIVATE"
		echo "$HOOK" >> "$ACTIVATE"
	fi
fi

echo "Virtual environment ready at $VENV ($("$VENV/bin/python" --version))"
