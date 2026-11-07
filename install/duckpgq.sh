#! /bin/bash
set -euo pipefail

# ---
# Installs the DuckPGQ extension of DuckDB 2.0.0 into tools/duckpgq-<version>,
# from DuckDB's community repository (signed, loaded by name), and checks it is
# the version and SHA-256 pinned in install/duckpgq.sha256. Needs install/duckdb.sh.
# Skips what is already installed.
# ---

HERE="$(cd "$(dirname "$0")" && pwd)"
VERSION="$(awk '$1 == "version" { print $2 }' "$HERE/duckpgq.sha256")"
TOOLS="$(cd "$HERE/.." && pwd)/tools"
DUCKDB="$TOOLS/bin/duckdb-2.0"
DEST="$TOOLS/duckpgq-$VERSION"

if [ ! -x "$DUCKDB" ]; then
	echo "$0: $DUCKDB not found: run install/duckdb.sh first" >&2
	exit 1
fi

sha256() {
	if command -v sha256sum > /dev/null; then
		sha256sum "$1" | cut -d' ' -f1
	else
		shasum -a 256 "$1" | cut -d' ' -f1
	fi
}

PLATFORM="$("$DUCKDB" -no-agent -csv -noheader :memory: -c "PRAGMA platform;")"
PINNED="$(awk -v p="$PLATFORM" '$1 == p { print $2 }' "$HERE/duckpgq.sha256")"
if [ -z "$PINNED" ]; then
	echo "$0: no DuckPGQ build pinned for platform $PLATFORM in $HERE/duckpgq.sha256" >&2
	exit 1
fi

# check DIR: the extension under the extension directory DIR is the pinned build
check() {
	local binary="$1/v2.0.0/$PLATFORM/duckpgq.duckdb_extension"
	[ -f "$binary" ] || return 1
	local got version
	got="$(sha256 "$binary")"
	if [ "$got" != "$PINNED" ]; then
		echo "$0: SHA-256 mismatch for $binary: got $got, pinned $PINNED" >&2
		return 1
	fi
	version="$("$DUCKDB" -no-agent -csv -noheader :memory: -c \
		"SET extension_directories=['$1']; LOAD duckpgq; SELECT extension_version FROM duckdb_extensions() WHERE extension_name = 'duckpgq';")"
	if [ "$version" != "$VERSION" ]; then
		echo "$0: $binary is DuckPGQ $version, not $VERSION" >&2
		return 1
	fi
}

if [ -d "$DEST" ]; then
	if check "$DEST"; then
		echo "$DEST already installed"
		exit 0
	fi
	echo "$0: $DEST is not the pinned build; remove it and rerun" >&2
	exit 1
fi

TMP="$(mktemp -d "$TOOLS/.download.XXXXXX")"
trap 'rm -rf "${TMP:?}"' EXIT
echo "Installing DuckPGQ from the community repository..."
"$DUCKDB" -no-agent :memory: -c "SET extension_directories=['$TMP']; INSTALL duckpgq FROM community;"
if ! check "$TMP"; then
	echo "$0: the community repository no longer serves DuckPGQ $VERSION for $PLATFORM" >&2
	exit 1
fi
mv "${TMP:?}" "${DEST:?}"
trap - EXIT
echo "DuckPGQ $VERSION installed into $DEST"
