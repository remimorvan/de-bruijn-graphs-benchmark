#! /bin/bash
set -euo pipefail

# ---
# Installs LadybugDB CLI into tools/lbug-0.22.0, reachable as tools/lbug,
# and symlinks the binary into tools/bin/lbug.
# Checks the SHA-256 of the download, and skips what is already installed.
# ---

VERSION="0.22.0"
PLATFORM="$(uname -s)-$(uname -m)"

case "$PLATFORM" in
	Darwin-arm64)
		FILE="lbug_cli-osx-arm64.tar.gz"
		SHA256="6483fc94a4a4391b9805cadf19f48bd6cec0b1d23533cd5c744e12a30d62cab6" ;;
	Darwin-x86_64)
		FILE="lbug_cli-osx-x86_64.tar.gz"
		SHA256="d66178741a6f89fffe128e8de4ad236447cea58f1a2ec917bfd02d1d51b9cf79" ;;
	Linux-x86_64)
		FILE="lbug_cli-linux-x86_64.tar.gz"
		SHA256="bb05f37f93ea1f79eefef08ed4572bcd860f611674f0aa2ded801b0a8564c72b" ;;
	Linux-aarch64)
		FILE="lbug_cli-linux-aarch64.tar.gz"
		SHA256="9606c55698d1148b839b2a656e40db013eef79a0024ab03587d2048acde6e9c2" ;;
	*)
		echo "$0: unsupported platform $PLATFORM" >&2
		exit 1 ;;
esac

URL="https://github.com/LadybugDB/ladybug/releases/download/v$VERSION/$FILE"

HERE="$(cd "$(dirname "$0")" && pwd)"
TOOLS="$(cd "$HERE/.." && pwd)/tools"
BIN_DIR="$TOOLS/bin"
DEST="$TOOLS/lbug-$VERSION"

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

if [ -d "$DEST" ]; then
	echo "$DEST already installed"
else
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
	chmod +x "$TMP/unpacked/lbug"
	mv "$TMP/unpacked" "$DEST"
	rm -rf "$TMP"
	echo "Installed $DEST"
fi

ln -sfn "lbug-$VERSION" "$TOOLS/lbug"
ln -sfn "$DEST/lbug" "$BIN_DIR/lbug"
