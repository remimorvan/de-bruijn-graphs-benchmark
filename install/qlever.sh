#! /bin/bash
set -euo pipefail

# ---
# Installs QLever, native: its binaries qlever-index and qlever-server into
# tools/qlever-0.6.0, reachable as tools/qlever, and the qlever command
# (qlever-control) into tools/qlever-venv (with $PYTHON, by default code/venv's,
# at least 3.10); all three are linked into tools/bin. On macOS (arm64 only) the
# binaries' libraries come from Homebrew; on Linux (x86_64, Debian 12 or 13)
# from Debian packages, unpacked next to them.
# Checks the SHA-256 of every download, and skips what is already installed.
# ---

VERSION="0.6.0"
PLATFORM="$(uname -s)-$(uname -m)"
QLEVER_REPO="https://packages.qlever.dev"
SNAPSHOT="https://snapshot.debian.org/archive/debian/20261030T000000Z"

# The SHA-256 of the macOS tarball is the Homebrew formula's (qlever-dev/qlever),
# those of the .deb files their repository's Packages index's.
case "$PLATFORM" in
	Darwin-arm64)
		FILE="qlever_${VERSION}-1_macos_arm64.tar.gz"
		SHA256="e496c08902a8e4a2262dfcea8106f00feaa6060cabdfcf55e4838639396022f3"
		BREW_LIBS="jemalloc openssl@3 icu4c@78 xz zstd" ;;
	Linux-x86_64)
		CODENAME="$(. /etc/os-release && echo "${VERSION_CODENAME:-}")"
		case "$CODENAME" in
			bookworm)
				DEBS="$QLEVER_REPO/pool/main/q/qlever-bin/qlever-bin_0.6.0-1~bookworm~deb12_amd64.deb:6041c89bf902f8b2c2398970e52b7a7a9f1c290ec1ab0c1fb71a2918631c3ae9
$QLEVER_REPO/pool/main/b/boost1.83/libboost-iostreams1.83.0_1.83.0-4.2~bpo12+1_amd64.deb:0cefb6f48bf330f3a9e6b7b991d227558e10728a65bda4d58934ffb62cc3a97a
$QLEVER_REPO/pool/main/b/boost1.83/libboost-program-options1.83.0_1.83.0-4.2~bpo12+1_amd64.deb:616d4e529817c52052a529b5bc28f9dc0444fc52abf749cf3d2d1734577157e7
$QLEVER_REPO/pool/main/b/boost1.83/libboost-url1.83.0_1.83.0-4.2~bpo12+1_amd64.deb:dc507be28a7b61555bf73382e5a042fe9753a4d18699f7c36ca5e014994e9046
$SNAPSHOT/pool/main/j/jemalloc/libjemalloc2_5.3.0-1_amd64.deb:a4117c23c5c8acf6c9678a6cb086f000b79476369da7efe8a78a70826956ad3d
$SNAPSHOT/pool/main/i/icu/libicu72_72.1-3+deb12u1_amd64.deb:f7f6f99c6d7b025914df2447fc93e11d22c44c0c8bdd8b6f36691c9e7ddcef88
$SNAPSHOT/pool/main/g/gcc-12/libgomp1_12.2.0-14+deb12u1_amd64.deb:48fec46bda7f5b1638b9e959889bfbc20491247d402d120bb152687eb48143d7" ;;
			trixie)
				DEBS="$QLEVER_REPO/pool/main/q/qlever-bin/qlever-bin_0.6.0-1~trixie~deb13_amd64.deb:3b7ec8ead75e3e6fa38354d4a998074bbd7549f87cc48a87b83b5a035e134339
$SNAPSHOT/pool/main/b/boost1.83/libboost-iostreams1.83.0_1.83.0-4.2_amd64.deb:65db6c6900a35c44a23e680aa9f5b93ce6fd51c6b18eb74f64cecbd824077386
$SNAPSHOT/pool/main/b/boost1.83/libboost-program-options1.83.0_1.83.0-4.2_amd64.deb:dc5fa835e9362fd3d285ccb0aeaecada4954b9a2ccf765891af868482edeb6f4
$SNAPSHOT/pool/main/b/boost1.83/libboost-url1.83.0_1.83.0-4.2_amd64.deb:ad594f1afbcd0d9b9015a951fbdd86620483b9213f665b430d5da1ef3674a7b5
$SNAPSHOT/pool/main/j/jemalloc/libjemalloc2_5.3.0-3_amd64.deb:e7d64919e620e8ea46960104efe1e9c977d751e5b610a5d89b0b51aeae9530d7
$SNAPSHOT/pool/main/i/icu/libicu76_76.1-4_amd64.deb:c1bf762996de9ecba9b9d871e4928a8090f023a3e9e7fa3240b3d90f892a01dc
$SNAPSHOT/pool/main/g/gcc-14/libgomp1_14.2.0-19_amd64.deb:72b7a1a33c48f3195efeb044111b34ae684b1e640bb6495c832443b798601cd5" ;;
			*)
				echo "$0: QLever's packages are pinned for Debian 12 (bookworm) and 13 (trixie), not '$CODENAME'" >&2
				exit 1 ;;
		esac ;;
	*)
		echo "$0: no QLever build pinned for $PLATFORM" >&2
		exit 1 ;;
esac

HERE="$(cd "$(dirname "$0")" && pwd)"
TOOLS="$(cd "$HERE/.." && pwd)/tools"
BIN_DIR="$TOOLS/bin"
DEST="$TOOLS/qlever-$VERSION"
PYTHON="${PYTHON:-$HERE/../venv/bin/python}"
REQUIREMENTS="$HERE/qlever-requirements.txt"
VENV="$TOOLS/qlever-venv"

mkdir -p "$TOOLS" "$BIN_DIR"
export PATH="$BIN_DIR:$PATH"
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
		(cd "$2" && ar p "$1" "$(ar t "$1" | grep '^data\.tar')" | tar -x --auto-compress -f -)
	else
		echo "$0: neither dpkg-deb nor ar found, to unpack $1" >&2
		exit 1
	fi
}

if [ "${BREW_LIBS:-}" ]; then
	for formula in $BREW_LIBS; do
		if [ ! -d "/opt/homebrew/opt/$formula" ]; then
			echo "Installing $formula with Homebrew, for QLever's binaries..."
			brew install "$formula"
		fi
	done
fi

if [ -d "$DEST" ]; then
	echo "$DEST already installed"
else
	TMP="$(mktemp -d "$TOOLS/.download.XXXXXX")"
	mkdir -p "$TMP/unpacked/bin"
	case "$PLATFORM" in
		Darwin-*)
			fetch "$QLEVER_REPO/mac/$FILE" "$TMP/$FILE" "$SHA256"
			tar -xzf "$TMP/$FILE" -C "$TMP/unpacked/bin" qlever-index qlever-server
			# the system's libraries are in the dyld cache, not on disk
			missing="$(otool -L "$TMP"/unpacked/bin/qlever-* | awk '/^\t\/opt\/homebrew\// {print $1}' | sort -u |
				while read -r lib; do [ -e "$lib" ] || echo "$lib"; done)" ;;
		Linux-*)
			mkdir "$TMP/debs" "$TMP/unpacked/libexec" "$TMP/unpacked/lib"
			for deb in $DEBS; do
				name="$(basename "${deb%:*}")"
				fetch "${deb%:*}" "$TMP/$name" "${deb##*:}"
				unpack_deb "$TMP/$name" "$TMP/debs"
			done
			mv "$TMP"/debs/usr/bin/qlever-{index,server} "$TMP/unpacked/libexec/"
			cp -P "$TMP"/debs/usr/lib/x86_64-linux-gnu/lib*.so* "$TMP/unpacked/lib/"
			for binary in qlever-index qlever-server; do
				# keeps argv[0], which `qlever stop` and `qlever status` match
				cat > "$TMP/unpacked/bin/$binary" <<-EOF
					#! /bin/bash
					# $binary, with the libraries of install/qlever.sh
					DIR="\$(dirname "\$(readlink -f "\$0")")/.."
					export LD_LIBRARY_PATH="\$DIR/lib\${LD_LIBRARY_PATH:+:\$LD_LIBRARY_PATH}"
					exec -a $binary "\$DIR/libexec/$binary" "\$@"
				EOF
				chmod +x "$TMP/unpacked/bin/$binary"
			done
			missing="$(LD_LIBRARY_PATH="$TMP/unpacked/lib" ldd "$TMP"/unpacked/libexec/qlever-* 2>&1 |
				grep 'not found' || true)" ;;
	esac
	if [ "$missing" ]; then
		echo "$0: QLever's binaries would miss these libraries:" >&2
		echo "$missing" >&2
		exit 1
	fi
	mv "${TMP:?}/unpacked" "${DEST:?}"
	rm -rf "${TMP:?}"
	echo "Installed $DEST"
fi

ln -sfn "qlever-$VERSION" "${TOOLS:?}/qlever"
ln -sfn "$TOOLS/qlever/bin/qlever-index" "${BIN_DIR:?}/qlever-index"
ln -sfn "$TOOLS/qlever/bin/qlever-server" "${BIN_DIR:?}/qlever-server"

if [ ! -x "$VENV/bin/python" ]; then
	if ! "$PYTHON" -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2> /dev/null; then
		echo "$0: qlever-control needs Python 3.10 or later; set PYTHON to one ($PYTHON is not)" >&2
		exit 1
	fi
	echo "Creating $VENV..."
	"$PYTHON" -m venv "$VENV"
fi
if ! cmp -s "$REQUIREMENTS" "$VENV/requirements.txt"; then
	echo "Installing $REQUIREMENTS into $VENV..."
	"$VENV/bin/pip" install -q --require-hashes -r "$REQUIREMENTS"
	cp "$REQUIREMENTS" "${VENV:?}/requirements.txt"
fi
ln -sfn "$VENV/bin/qlever" "${BIN_DIR:?}/qlever"

echo
"$BIN_DIR/qlever-server" --version 2>&1 | head -1
echo "qlever-control $("$VENV/bin/python" -c 'from importlib.metadata import version; print(version("qlever"))')"
