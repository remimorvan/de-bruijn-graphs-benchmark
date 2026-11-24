#! /bin/bash
set -euo pipefail

# ---
# Builds Soufflé from source into tools/souffle-2.5, reachable as
# tools/souffle, and symlinks the binary into tools/bin/souffle.
# 64-bit numbers, OpenMP; no SQLite, zlib, ncurses or libffi.
# Checks the SHA-256 of the download, and skips what is already installed.
# Needs cmake, bison >= 3.0.4, flex and a C++17 compiler with OpenMP
# (on macOS: Homebrew's bison, flex and libomp).
# ---

VERSION="2.5"
URL="https://github.com/souffle-lang/souffle/archive/refs/tags/$VERSION.tar.gz"
SHA256="5d009ad6c74ccec10207d865c059716afac625759bff7c8070e529bd80385067"

HERE="$(cd "$(dirname "$0")" && pwd)"
TOOLS="$(cd "$HERE/.." && pwd)/tools"
BIN_DIR="$TOOLS/bin"
DEST="$TOOLS/souffle-$VERSION"

mkdir -p "$TOOLS" "$BIN_DIR"
# tools/ may be a link shared by worktrees: souffle-compile.py keeps absolute paths
TOOLS="$(cd "$TOOLS" && pwd -P)"
BIN_DIR="$TOOLS/bin"
DEST="$TOOLS/souffle-$VERSION"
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

fail() {
	echo "$0: $1" >&2
	exit 1
}

CMAKE_EXTRA=()
if [ "$(uname -s)" = Darwin ]; then
	# the system bison (2.3) is too old
	command -v brew > /dev/null || fail "Homebrew not found (needed for bison, flex and libomp)"
	for formula in bison flex libomp; do
		[ -d "$(brew --prefix "$formula")" ] || fail "missing Homebrew formula $formula: brew install $formula"
	done
	PATH="$(brew --prefix bison)/bin:$(brew --prefix flex)/bin:$PATH"
	LIBOMP="$(brew --prefix libomp)"
	CMAKE_EXTRA=(
		"-DOpenMP_CXX_FLAGS=-Xpreprocessor -fopenmp -I$LIBOMP/include"
		"-DOpenMP_CXX_LIB_NAMES=omp"
		"-DOpenMP_omp_LIBRARY=$LIBOMP/lib/libomp.dylib"
	)
fi

for tool in cmake bison flex c++; do
	command -v "$tool" > /dev/null || fail "$tool not found"
done
BISON_VERSION="$(bison --version | head -1 | sed 's/.* //')"
IFS=. read -r major minor patch <<< "$BISON_VERSION"
if [ "$major" -lt 3 ] || { [ "$major" -eq 3 ] && [ "$minor" -eq 0 ] && [ "${patch:-0}" -lt 4 ]; }; then
	fail "bison $BISON_VERSION found, 3.0.4 or later needed"
fi

if [ -d "$DEST" ]; then
	echo "$DEST already installed"
else
	TMP="$(mktemp -d "$TOOLS/.download.XXXXXX")"
	echo "Downloading $URL..."
	download "$URL" "${TMP:?}/source.tar.gz"
	got="$(sha256 "$TMP/source.tar.gz")"
	if [ "$got" != "$SHA256" ]; then
		echo "$0: SHA-256 mismatch for $URL: got $got, pinned $SHA256" >&2
		exit 1
	fi
	tar -xzf "$TMP/source.tar.gz" -C "${TMP:?}"
	# no git repository in a tarball: the version is given
	cmake -S "$TMP/souffle-$VERSION" -B "$TMP/build" \
		-DCMAKE_BUILD_TYPE=Release \
		-DCMAKE_INSTALL_PREFIX="$DEST" \
		-DSOUFFLE_GIT=OFF -DPACKAGE_VERSION="$VERSION" -DGIT_PACKAGE_VERSION="$VERSION" \
		-DSOUFFLE_DOMAIN_64BIT=ON \
		-DSOUFFLE_USE_OPENMP=ON \
		-DSOUFFLE_USE_SQLITE=OFF -DSOUFFLE_USE_ZLIB=OFF -DSOUFFLE_USE_CURSES=OFF -DSOUFFLE_USE_LIBFFI=OFF \
		-DSOUFFLE_ENABLE_TESTING=OFF -DSOUFFLE_BASH_COMPLETION=OFF \
		"${CMAKE_EXTRA[@]+"${CMAKE_EXTRA[@]}"}"
	JOBS="$(getconf _NPROCESSORS_ONLN 2> /dev/null || echo 4)"
	cmake --build "$TMP/build" -j "$JOBS"
	cmake --install "$TMP/build" --prefix "${TMP:?}/install"
	mv "${TMP:?}/install" "${DEST:?}"
	rm -rf "${TMP:?}"
	echo "Installed $DEST"
fi

# souffle-compile.py, which builds each program, looks for the headers in the
# deleted source tree, and on macOS does not link libomp: point it at the
# installed headers and at libomp (idempotent)
python3 - "${DEST:?}/bin/souffle-compile.py" "$DEST" "${LIBOMP:-}" <<'EOF'
import json, sys
path, dest, libomp = sys.argv[1:]
text = open(path).read()
marker = 'JSON_DATA_TEXT = """'
start = text.index(marker) + len(marker)
end = text.index('"""', start)
conf = json.loads(text[start:end])
include = f"{dest}/include"
if conf["source_include_dir"] != include:
    conf["includes"] = conf["includes"].replace(f"-I{conf['source_include_dir']}", f"-I{include}")
    conf["source_include_dir"] = include
if libomp and f"{libomp}/lib" not in conf["rpaths"].split(":"):
    conf["link_options"] += f" -L{libomp}/lib -lomp"
    conf["rpaths"] = ":".join(filter(None, [conf["rpaths"], f"{libomp}/lib"]))
open(path, "w").write(text[:start] + json.dumps(conf, indent=2) + text[end:])
EOF

ln -sfn "souffle-$VERSION" "${TOOLS:?}/souffle"
ln -sfn "$DEST/bin/souffle" "${BIN_DIR:?}/souffle"
# souffle looks for it beside the path it was started as, links not followed
ln -sfn "$DEST/bin/souffle-compile.py" "${BIN_DIR:?}/souffle-compile.py"

# the version, 64-bit numbers, and OpenMP in the programs it compiles
"$DEST/bin/souffle" --version | grep -q "Version: $VERSION " || fail "souffle --version does not report $VERSION"
"$DEST/bin/souffle" --version | grep -q "Word size: 64 bits" || fail "souffle was not built with 64-bit numbers"
CHECK="$(mktemp -d "$TOOLS/.check.XXXXXX")"
TMP="$CHECK"
printf '.decl a(x:number)\na(1).\n.output a\n' > "${CHECK:?}/a.dl"
"$DEST/bin/souffle" -o "${CHECK:?}/a" "$CHECK/a.dl"
if [ "$(uname -s)" = Darwin ]; then
	otool -L "$CHECK/a" | grep -q libomp || fail "the programs souffle compiles do not link OpenMP (libomp)"
else
	ldd "$CHECK/a" | grep -q libgomp || fail "the programs souffle compiles do not link OpenMP (libgomp)"
fi
echo "souffle $VERSION: 64-bit numbers, compiled programs use OpenMP"
