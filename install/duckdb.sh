#! /bin/bash
set -euo pipefail

# ---
# Installs DuckDB CLI into tools/duckdb-1.5.5, reachable as tools/duckdb,
# and symlinks the binary into tools/bin/duckdb.
# Checks the SHA-256 of the download, and skips what is already installed.
# ---

VERSION="1.5.5"
PLATFORM="$(uname -s)-$(uname -m)"

case "$PLATFORM" in
	Darwin-arm64|Darwin-x86_64)
		FILE="duckdb_cli-osx-universal.zip"
		SHA256="7a4bc3a93f7f92f5b40cd09c21afaf98e415c6cb9d9170064993782e779f4115" ;;
	Linux-x86_64)
		FILE="duckdb_cli-linux-amd64.zip"
		SHA256="08c0ca117111fcede14239d0093792352befdc174218c344d232c13279643d05" ;;
	Linux-aarch64)
		FILE="duckdb_cli-linux-arm64.zip"
		SHA256="02163197027a42149147364d31fa67cac82108517a4be43304a1cc226eaef07a" ;;
	*)
		echo "$0: unsupported platform $PLATFORM" >&2
		exit 1 ;;
esac

URL="https://github.com/duckdb/duckdb/releases/download/v$VERSION/$FILE"

HERE="$(cd "$(dirname "$0")" && pwd)"
TOOLS="$(cd "$HERE/.." && pwd)/tools"
BIN_DIR="$TOOLS/bin"
DEST="$TOOLS/duckdb-$VERSION"

mkdir -p "$TOOLS" "$BIN_DIR"
TMP=""
trap '[ -z "$TMP" ] || rm -rf "${TMP:?}"' EXIT

sha256() {
	if command -v sha256sum > /dev/null; then
		sha256sum "$1" | cut -d' ' -f1
	else
		shasum -a 256 "$1" | cut -d' ' -f1
	fi
}

download() {
	local url="$1" out="$2"
	if command -v aria2c > /dev/null 2>&1; then
		aria2c -x 8 -s 8 -k 20M --file-allocation=none --allow-overwrite=true --auto-file-renaming=false \
			--max-tries=20 --retry-wait=10 \
			--console-log-level=warn --summary-interval=0 \
			-d "$(dirname "$out")" -o "$(basename "$out")" "$url"
	elif command -v curl > /dev/null 2>&1; then
		curl -fSL --retry 5 --retry-delay 5 -o "$out" "$url"
	else
		echo "$0: neither aria2c nor curl found" >&2
		exit 1
	fi
}

if [ -x "$BIN_DIR/duckdb" ]; then
	echo "$BIN_DIR/duckdb already installed"
	exit 0
fi

if [ ! -d "$DEST" ]; then
	TMP="$(mktemp -d "$TOOLS/.download.XXXXXX")"
	echo "Downloading $URL..."
	download "$URL" "$TMP/archive.zip"
	got="$(sha256 "$TMP/archive.zip")"
	if [ "$got" != "$SHA256" ]; then
		echo "$0: SHA-256 mismatch for $URL: got $got, pinned $SHA256" >&2
		exit 1
	fi
	mkdir -p "$TMP/unpacked"
	unzip -q "$TMP/archive.zip" -d "$TMP/unpacked"
	chmod +x "$TMP/unpacked/duckdb"
	mv "$TMP/unpacked" "$DEST"
	rm -rf "$TMP"
	echo "Installed $DEST"
fi

ln -sfn "duckdb-$VERSION" "$TOOLS/duckdb"
ln -sfn "$DEST/duckdb" "$BIN_DIR/duckdb"
