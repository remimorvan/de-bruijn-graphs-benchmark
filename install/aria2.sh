#! /bin/bash
set -euo pipefail

# ---
# Installs aria2c into tools/aria2-1.37.0 and symlinks it into tools/bin/aria2c.
# On Linux, downloads a static musl binary.
# On macOS, symlinks an existing aria2c (e.g. from Homebrew) or installs it via brew.
# Checks the SHA-256 of the download, and skips what is already installed.
# ---

VERSION="1.37.0"
PLATFORM="$(uname -s)-$(uname -m)"

case "$PLATFORM" in
	Linux-x86_64)
		FILE="aria2-x86_64-linux-musl_static.zip"
		SHA256="e0a09b12ef67f35f8a8e4fdddbec851d235b7c31da549d0578bff459032b499a"
		URL="https://github.com/abcfy2/aria2-static-build/releases/download/$VERSION/$FILE" ;;
	Linux-aarch64)
		FILE="aria2-aarch64-linux-musl_static.zip"
		SHA256="0c681a89a40e0f82d1f5137608e86257eb0af201459c002941ea098f2b8c26b6"
		URL="https://github.com/abcfy2/aria2-static-build/releases/download/$VERSION/$FILE" ;;
	Darwin-*)
		URL="" ;;
	*)
		echo "$0: unsupported platform $PLATFORM" >&2
		exit 1 ;;
esac

HERE="$(cd "$(dirname "$0")" && pwd)"
TOOLS="$(cd "$HERE/.." && pwd)/tools"
BIN_DIR="$TOOLS/bin"
DEST="$TOOLS/aria2-$VERSION"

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

if [ -x "$BIN_DIR/aria2c" ]; then
	echo "$BIN_DIR/aria2c already installed"
	exit 0
fi

if [ -n "$URL" ]; then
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
		chmod +x "$TMP/unpacked/aria2c"
		mv "$TMP/unpacked" "$DEST"
		rm -rf "$TMP"
		echo "Installed $DEST"
	fi
	ln -sfn "$DEST/aria2c" "$BIN_DIR/aria2c"
else
	# Darwin (macOS)
	SYS_ARIA2="$(command -v aria2c || true)"
	if [ -z "$SYS_ARIA2" ] && command -v brew > /dev/null 2>&1; then
		echo "Installing aria2 via Homebrew..."
		brew install aria2
		SYS_ARIA2="$(command -v aria2c || true)"
	fi
	if [ -z "$SYS_ARIA2" ]; then
		echo "$0: aria2c not found on macOS. Please install Homebrew or aria2." >&2
		exit 1
	fi
	ln -sfn "$SYS_ARIA2" "$BIN_DIR/aria2c"
	echo "Linked $SYS_ARIA2 to $BIN_DIR/aria2c"
fi
