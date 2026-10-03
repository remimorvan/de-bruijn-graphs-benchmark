#! /bin/bash
set -euo pipefail

# ---
# Installs sqlite-tools into tools/sqlite-3.53.4, reachable as tools/sqlite,
# and symlinks the binary into tools/bin/sqlite3.
# Checks the SHA-256 of the download, and skips what is already installed.
# ---

VERSION="3.53.4"
RELEASE_TAG="3530400"
PLATFORM="$(uname -s)-$(uname -m)"

case "$PLATFORM" in
	Darwin-arm64)
		FILE="sqlite-tools-osx-arm64-$RELEASE_TAG.zip"
		SHA256="e56768d61017ab3dbd9ff5690b5551846d9945830fdc0b8a9610df722f05e33b"
		URL="https://www.sqlite.org/2026/$FILE" ;;
	Darwin-x86_64)
		FILE="sqlite-tools-osx-x64-$RELEASE_TAG.zip"
		SHA256="76c187f19990c4a6fe9a4f8d01de038a63fc339aaf9d491202c9c56d058cb110"
		URL="https://www.sqlite.org/2026/$FILE" ;;
	Linux-x86_64)
		FILE="sqlite-tools-linux-x64-$RELEASE_TAG.zip"
		SHA256="7a6f4d1720e4bc13faa3d934bfce37b816a496c0a2480deacd64cfd8be6cf224"
		URL="https://www.sqlite.org/2026/$FILE" ;;
	Linux-aarch64)
		URL="" ;;
	*)
		echo "$0: unsupported platform $PLATFORM" >&2
		exit 1 ;;
esac

HERE="$(cd "$(dirname "$0")" && pwd)"
TOOLS="$(cd "$HERE/.." && pwd)/tools"
BIN_DIR="$TOOLS/bin"
DEST="$TOOLS/sqlite-$VERSION"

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

if [ -x "$BIN_DIR/sqlite3" ]; then
	echo "$BIN_DIR/sqlite3 already installed"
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
		# The zip may contain files in root or under a subdirectory
		if [ -f "$TMP/unpacked/sqlite3" ]; then
			mv "$TMP/unpacked" "$DEST"
		else
			sub="$(find "$TMP/unpacked" -mindepth 1 -maxdepth 1 -type d | head -1)"
			mv "$sub" "$DEST"
		fi
		chmod +x "$DEST/sqlite3"
		rm -rf "$TMP"
		echo "Installed $DEST"
	fi
	ln -sfn "sqlite-$VERSION" "$TOOLS/sqlite"
	ln -sfn "$DEST/sqlite3" "$BIN_DIR/sqlite3"
else
	# Fallback for Linux-aarch64 (system sqlite3)
	SYS_SQLITE="$(command -v sqlite3 || true)"
	if [ -z "$SYS_SQLITE" ]; then
		if command -v sudo-g5k > /dev/null 2>&1; then
			echo "Installing sqlite3 via sudo-g5k..."
			sudo-g5k apt update && sudo-g5k apt install -y sqlite3
			SYS_SQLITE="$(command -v sqlite3 || true)"
		elif command -v sudo > /dev/null 2>&1; then
			echo "Installing sqlite3 via sudo..."
			sudo apt update && sudo apt install -y sqlite3
			SYS_SQLITE="$(command -v sqlite3 || true)"
		fi
	fi
	if [ -z "$SYS_SQLITE" ]; then
		echo "$0: sqlite3 binary not found for $PLATFORM" >&2
		exit 1
	fi
	ln -sfn "$SYS_SQLITE" "$BIN_DIR/sqlite3"
	echo "Linked $SYS_SQLITE to $BIN_DIR/sqlite3"
fi
