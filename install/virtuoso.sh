#! /bin/bash
set -euo pipefail

# ---
# Installs Virtuoso Open Source into tools/virtuoso-7.2.17, reachable as
# tools/virtuoso, and symlinks its server and client into tools/bin/virtuoso-t
# and tools/bin/isql-vt (Debian's name, so as not to shadow unixODBC's isql).
# On Linux, the client's libncurses.so.5 comes along, from Debian 12.
# Checks the SHA-256 of every download, and skips what is already installed.
# ---

VERSION="7.2.17"
PLATFORM="$(uname -s)-$(uname -m)"

# The SHA-256 GitHub publishes for each release asset.
case "$PLATFORM" in
	Darwin-arm64|Darwin-x86_64)
		FILE="Virtuoso_Open_Source_for_macOS.dmg"
		SHA256="24ed4efe3cf64bba276a737c9eb45fae341450e224de0c06158e9a797002bb33" ;;
	Linux-x86_64)
		FILE="virtuoso-opensource.x86_64-generic_glibc25-linux-gnu.tar.gz"
		SHA256="45385ea8c1940e41d88d628f9318bbc992081c4cd5c4e18b57277b6df516b15b" ;;
	*)
		echo "$0: no Virtuoso build published for $PLATFORM" >&2
		exit 1 ;;
esac

URL="https://github.com/openlink/virtuoso-opensource/releases/download/v$VERSION/$FILE"

# Debian 12's packages of libncurses.so.5 and the libtinfo.so.5 it needs
# (Debian 13 has none), from the permanent snapshot archive.
NCURSES_URL="https://snapshot.debian.org/archive/debian/20230507T205304Z/pool/main/n/ncurses"
NCURSES_DEBS="libncurses5_6.4-4_amd64.deb:02f4f7f52c4ce2fc4021793a931bfd85f7870554b8e4d56576d73a4ed0bdb390
libtinfo5_6.4-4_amd64.deb:dd347f794e651039e7b4c391f86c674fed7f415b3dca6b0937beb0d470f09c1a"

HERE="$(cd "$(dirname "$0")" && pwd)"
TOOLS="$(cd "$HERE/.." && pwd)/tools"
BIN_DIR="$TOOLS/bin"
DEST="$TOOLS/virtuoso-$VERSION"

mkdir -p "$TOOLS" "$BIN_DIR"
export PATH="$BIN_DIR:$PATH"
TMP=""
MNT=""
trap '[ -z "$MNT" ] || hdiutil detach -quiet "$MNT" || true; [ -z "$TMP" ] || rm -rf "${TMP:?}"' EXIT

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

# Downloads $1 into $2, and exits if its SHA-256 is not $3.
fetch() {
	local url="$1" out="$2" expected="$3" got
	echo "Downloading $url..."
	download "$url" "$out"
	got="$(sha256 "$out")"
	if [ "$got" != "$expected" ]; then
		echo "$0: SHA-256 mismatch for $url: got $got, pinned $expected" >&2
		exit 1
	fi
}

# Unpacks the files of the .deb $1 into the directory $2.
unpack_deb() {
	if command -v dpkg-deb > /dev/null; then
		dpkg-deb -x "$1" "$2"
	elif command -v ar > /dev/null; then
		(cd "$2" && ar p "$1" data.tar.xz | tar -xJ)
	else
		echo "$0: neither dpkg-deb nor ar found, to unpack $1" >&2
		exit 1
	fi
}

if [ -d "$DEST" ]; then
	echo "$DEST already installed"
else
	TMP="$(mktemp -d "$TOOLS/.download.XXXXXX")"
	fetch "$URL" "$TMP/$FILE" "$SHA256"
	case "$PLATFORM" in
		Darwin-*)
			# The installation tree inside the disk image's app bundle.
			MNT="$TMP/mnt"
			mkdir "$MNT"
			hdiutil attach -quiet -nobrowse -readonly -mountpoint "$MNT" "$TMP/$FILE"
			ditto "$MNT/Virtuoso Open Source Edition v7.2.app/Contents/virtuoso-opensource" "${TMP:?}/unpacked"
			hdiutil detach -quiet "$MNT"
			MNT="" ;;
		Linux-*)
			mkdir "$TMP/tar"
			tar -xzf "$TMP/$FILE" -C "$TMP/tar"
			mv "${TMP:?}/tar/virtuoso-opensource" "${TMP:?}/unpacked"
			mkdir "$TMP/debs" "$TMP/unpacked/lib-ncurses5"
			for deb in $NCURSES_DEBS; do
				fetch "$NCURSES_URL/${deb%%:*}" "$TMP/${deb%%:*}" "${deb#*:}"
				unpack_deb "$TMP/${deb%%:*}" "$TMP/debs"
			done
			cp -P "$TMP"/debs/lib/x86_64-linux-gnu/lib{ncurses,tinfo}.so.5* "${TMP:?}/unpacked/lib-ncurses5/"
			cat > "${TMP:?}/unpacked/bin/isql-vt" <<-'EOF'
				#! /bin/sh
				# isql, with the libncurses.so.5 of install/virtuoso.sh
				BIN="$(dirname "$(readlink -f "$0")")"
				LD_LIBRARY_PATH="$BIN/../lib-ncurses5${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}" exec "$BIN/isql" "$@"
			EOF
			chmod +x "$TMP/unpacked/bin/isql-vt"
			libs="$(LD_LIBRARY_PATH="$TMP/unpacked/lib-ncurses5" ldd "$TMP/unpacked/bin/isql" 2>&1)"
			if grep 'not found' <<< "$libs"; then
				echo "$0: $DEST/bin/isql would miss the libraries above" >&2
				exit 1
			fi ;;
	esac
	mv "${TMP:?}/unpacked" "${DEST:?}"
	rm -rf "${TMP:?}"
	echo "Installed $DEST"
fi

ln -sfn "virtuoso-$VERSION" "${TOOLS:?}/virtuoso"
ln -sfn "$TOOLS/virtuoso/bin/virtuoso-t" "${BIN_DIR:?}/virtuoso-t"
case "$PLATFORM" in
	Darwin-*)
		ln -sfn "$TOOLS/virtuoso/bin/isql" "${BIN_DIR:?}/isql-vt" ;;
	Linux-*)
		if [ ! -x "$DEST/bin/isql-vt" ]; then
			echo "$0: $DEST has no bin/isql-vt (an older install?): move it away and rerun" >&2
			exit 1
		fi
		ln -sfn "$TOOLS/virtuoso/bin/isql-vt" "${BIN_DIR:?}/isql-vt" ;;
esac
