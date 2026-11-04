#!/bin/bash
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
CODE_DIR="$(cd "$HERE/.." && pwd)"
PYTHON="${PYTHON:-python3}"
"$PYTHON" -c 'import sys; assert sys.version_info >= (3, 11), "DuckPGQ needs Python >= 3.11"'
mkdir -p "$CODE_DIR/tools"
if [ ! -x "$CODE_DIR/tools/duckpgq-venv/bin/python" ]; then
    "$PYTHON" -m venv "$CODE_DIR/tools/duckpgq-venv"
fi
PY="$CODE_DIR/tools/duckpgq-venv/bin/python"
if ! cmp -s "$HERE/duckpgq-requirements.txt" "$CODE_DIR/tools/duckpgq-venv/requirements.txt"; then
    "$PY" -m pip install --require-hashes -r "$HERE/duckpgq-requirements.txt"
    cp "$HERE/duckpgq-requirements.txt" "$CODE_DIR/tools/duckpgq-venv/requirements.txt"
fi
"$PY" "$HERE/duckpgq_download.py"
"$PY" "$CODE_DIR/utils/duckpgq_query.py" --version
