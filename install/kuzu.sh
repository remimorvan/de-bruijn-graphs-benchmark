#! /bin/bash
set -euo pipefail

# ---
# Installs Kùzu CLI into tools/kuzu-0.11.3, reachable as tools/kuzu,
# and symlinks the binary into tools/bin/kuzu.
# Checks the SHA-256 of the download, and skips what is already installed.
# ---

VERSION="0.11.3"
PLATFORM="$(uname -s)-$(uname -m)"

case "$PLATFORM" in
	Darwin-arm64|Darwin-x86_64)
		FILE="kuzu_cli-osx-universal.tar.gz"
		SHA256="a35aac5c616966e3042b3fcb939b3d145a8afe19bead58a9129337238b867d79" ;;
	Linux-x86_64)
		FILE="kuzu_cli-linux-x86_64.tar.gz"
		SHA256="5b6c589b34f1b661b1d58fd35003cb2212cdfd53b8dd660e343adb25754c5003" ;;
	Linux-aarch64)
		FILE="kuzu_cli-linux-aarch64.tar.gz"
		SHA256="2805b5b0e8a9cb869394d24af31e8f6a19925af123b768d33446d53c6ec42613" ;;
	*)
		echo "$0: unsupported platform $PLATFORM" >&2
		exit 1 ;;
esac

URL="https://github.com/kuzudb/kuzu/releases/download/v$VERSION/$FILE"

HERE="$(cd "$(dirname "$0")" && pwd)"
TOOLS="$(cd "$HERE/.." && pwd)/tools"
BIN_DIR="$TOOLS/bin"
DEST="$TOOLS/kuzu-$VERSION"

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

if [ -x "$BIN_DIR/kuzu" ]; then
	echo "$BIN_DIR/kuzu already installed"
	exit 0
fi

if [ ! -d "$DEST" ]; then
	TMP="$(mktemp -d "$TOOLS/.download.XXXXXX")"
	echo "Downloading $URL..."
	download "$URL" "$TMP/archive.tar.gz"
	got="$(sha256 "$TMP/archive.tar.gz")"
	if [ "$got" != "$SHA256" ]; then
		echo "$0: SHA-256 mismatch for $URL: got $got, pinned $SHA256" >&2
		exit 1
	fi
	mkdir -p "$TMP/unpacked"
	tar -xzf "$TMP/archive.tar.gz" -C "$TMP/unpacked"
	chmod +x "$TMP/unpacked/kuzu"
	mv "$TMP/unpacked" "$DEST"
	rm -rf "$TMP"
	echo "Installed $DEST"
fi

ln -sfn "kuzu-$VERSION" "$TOOLS/kuzu"
ln -sfn "$DEST/kuzu" "$BIN_DIR/kuzu"
