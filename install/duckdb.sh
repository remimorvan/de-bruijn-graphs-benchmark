#! /bin/bash
set -euo pipefail

# ---
# Installs the DuckDB CLIs 1.5.5 and 2.0.0 into tools/duckdb-<version>, and
# symlinks them into tools/bin as duckdb-1.5 and duckdb-2.0; tools/bin/duckdb
# and tools/duckdb are 2.0.0.
# Checks the SHA-256 of each download, and skips what is already installed.
# ---

V15="1.5.5"
V20="2.0.0"
PLATFORM="$(uname -s)-$(uname -m)"

# 1.5.5's assets are duckdb_cli-*.zip, 2.0.0's duckdb-cli-*.tar.gz
case "$PLATFORM" in
	Darwin-arm64|Darwin-x86_64)
		FILE15="duckdb_cli-osx-universal.zip"
		SHA15="7a4bc3a93f7f92f5b40cd09c21afaf98e415c6cb9d9170064993782e779f4115"
		FILE20="duckdb-cli-osx-universal.tar.gz"
		SHA20="8a8f67e7c7f7d1392fa63ba3971948391392fe2a25fca63e7008e33c50beb4c2" ;;
	Linux-x86_64)
		FILE15="duckdb_cli-linux-amd64.zip"
		SHA15="08c0ca117111fcede14239d0093792352befdc174218c344d232c13279643d05"
		FILE20="duckdb-cli-linux-amd64.tar.gz"
		SHA20="c6507206baf7793c6013dbd82368469a45f20dc0e17a6f92f204602f652ed2bc" ;;
	Linux-aarch64)
		FILE15="duckdb_cli-linux-arm64.zip"
		SHA15="02163197027a42149147364d31fa67cac82108517a4be43304a1cc226eaef07a"
		FILE20="duckdb-cli-linux-arm64.tar.gz"
		SHA20="859e1875d2a9515fbb4bf8871061437a14af82320da68c753f094c4b776348fe" ;;
	*)
		echo "$0: unsupported platform $PLATFORM" >&2
		exit 1 ;;
esac

HERE="$(cd "$(dirname "$0")" && pwd)"
TOOLS="$(cd "$HERE/.." && pwd)/tools"
BIN_DIR="$TOOLS/bin"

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

# install_version VERSION FILE SHA256: tools/duckdb-VERSION/duckdb, from the release asset FILE
install_version() {
	local version="$1" file="$2" pinned="$3"
	local url="https://github.com/duckdb/duckdb/releases/download/v$version/$file"
	local dest="$TOOLS/duckdb-$version"
	if [ -d "$dest" ]; then
		echo "$dest already installed"
		return
	fi
	TMP="$(mktemp -d "$TOOLS/.download.XXXXXX")"
	echo "Downloading $url..."
	download "$url" "$TMP/$file"
	local got
	got="$(sha256 "$TMP/$file")"
	if [ "$got" != "$pinned" ]; then
		echo "$0: SHA-256 mismatch for $url: got $got, pinned $pinned" >&2
		exit 1
	fi
	mkdir -p "$TMP/unpacked"
	case "$file" in
		*.zip) unzip -q "$TMP/$file" -d "$TMP/unpacked" ;;
		*) tar -xzf "$TMP/$file" -C "$TMP/unpacked" ;;
	esac
	chmod +x "$TMP/unpacked/duckdb"
	mv "$TMP/unpacked" "$dest"
	rm -rf "${TMP:?}"
	TMP=""
	echo "Installed $dest"
}

install_version "$V15" "$FILE15" "$SHA15"
install_version "$V20" "$FILE20" "$SHA20"

ln -sfn "$TOOLS/duckdb-$V15/duckdb" "$BIN_DIR/duckdb-1.5"
ln -sfn "$TOOLS/duckdb-$V20/duckdb" "$BIN_DIR/duckdb-2.0"
ln -sfn "$TOOLS/duckdb-$V20/duckdb" "$BIN_DIR/duckdb"
ln -sfn "duckdb-$V20" "$TOOLS/duckdb"
