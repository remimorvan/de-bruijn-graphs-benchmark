#! /bin/bash
set -euo pipefail

# ---
# Installs into tools/ Neo4j Community and the Java runtime it runs on,
# reachable as tools/neo4j and tools/java, and the Neo4j Python driver into
# tools/neo4j-venv (with $PYTHON, default python3, at least 3.10).
# Checks the SHA-256 of every download, and skips what is already installed.
# ---

NEO4J_VERSION="5.26.31"
NEO4J_SHA256="f8fc23340561405f1ff10ca6ac2d317d095d3c74509a616883c45d7a61f5cfec"
# Eclipse Temurin JDK, and the SHA-256 of each platform's tarball published by Adoptium on 2026-10-02.
JDK_RELEASE="jdk-21.0.12.1+1"
case "$(uname -s)-$(uname -m)" in
	Darwin-arm64)
		JDK_FILE="OpenJDK21U-jdk_aarch64_mac_hotspot_21.0.12.1_1.tar.gz"
		JDK_SHA256="3623232f33a9c3baadf304480b2535f9a3cba8a58d42ecbb438ba267315d9998" ;;
	Darwin-x86_64)
		JDK_FILE="OpenJDK21U-jdk_x64_mac_hotspot_21.0.12.1_1.tar.gz"
		JDK_SHA256="44db0f08196daf19a47f90d13388b0c943b67663cb537f998fe29e836fa842ce" ;;
	Linux-x86_64)
		JDK_FILE="OpenJDK21U-jdk_x64_linux_hotspot_21.0.12.1_1.tar.gz"
		JDK_SHA256="ce79869e1307ed8ee1e2baa86a412b1eb5b75d10a01006d788a6f968bcfaee94" ;;
	Linux-aarch64)
		JDK_FILE="OpenJDK21U-jdk_aarch64_linux_hotspot_21.0.12.1_1.tar.gz"
		JDK_SHA256="23e37e026f12f3e706f18938ff611db3032d075b09d0879a25d06718c773e223" ;;
	*)
		echo "$0: no Java runtime pinned for $(uname -s) $(uname -m)" >&2
		exit 1 ;;
esac

HERE="$(cd "$(dirname "$0")" && pwd)"
TOOLS="$(cd "$HERE/.." && pwd)/tools"
PYTHON="${PYTHON:-python3}"
REQUIREMENTS="$HERE/neo4j-requirements.txt"
VENV="$TOOLS/neo4j-venv"

if [ -d "$TOOLS/bin" ]; then
	export PATH="$TOOLS/bin:$PATH"
fi

if ! command -v aria2c > /dev/null; then
	echo "$0: aria2c is needed for the downloads" >&2
	exit 1
fi

mkdir -p "$TOOLS"
TMP=""
trap '[ -z "$TMP" ] || rm -rf "${TMP:?}"' EXIT

sha256() {
	if command -v sha256sum > /dev/null; then
		sha256sum "$1" | cut -d' ' -f1
	else
		shasum -a 256 "$1" | cut -d' ' -f1
	fi
}

# Downloads $1 and unpacks it into $TOOLS/$3, if missing; exits if its SHA-256 is not $2.
install_tarball() {
	local url="$1" expected="$2" dest="$TOOLS/$3"
	if [ -d "$dest" ]; then
		echo "$dest already installed"
		return
	fi
	TMP="$(mktemp -d "$TOOLS/.download.XXXXXX")"
	echo "Downloading $url..."
	aria2c -x 8 -s 8 -k 20M --file-allocation=none --allow-overwrite=true --auto-file-renaming=false \
		--max-tries=20 --retry-wait=10 \
		--console-log-level=warn --summary-interval=0 \
		-d "$TMP" -o archive.tar.gz "$url"
	local got
	got="$(sha256 "$TMP/archive.tar.gz")"
	if [ "$got" != "$expected" ]; then
		echo "$0: SHA-256 mismatch for $url: got $got, pinned $expected" >&2
		exit 1
	fi
	mkdir "$TMP/unpacked"
	tar -xzf "$TMP/archive.tar.gz" -C "$TMP/unpacked"
	mv "${TMP:?}/unpacked/${3:?}" "${dest:?}"
	rm -rf "${TMP:?}"
	echo "Installed $dest"
}

install_tarball "https://github.com/adoptium/temurin21-binaries/releases/download/${JDK_RELEASE/+/%2B}/$JDK_FILE" \
	"$JDK_SHA256" "$JDK_RELEASE"
install_tarball "https://dist.neo4j.org/neo4j-community-$NEO4J_VERSION-unix.tar.gz" \
	"$NEO4J_SHA256" "neo4j-community-$NEO4J_VERSION"

if [ -d "$TOOLS/$JDK_RELEASE/Contents/Home" ]; then
	ln -sfn "$JDK_RELEASE/Contents/Home" "${TOOLS:?}/java"
else
	ln -sfn "$JDK_RELEASE" "${TOOLS:?}/java"
fi
ln -sfn "neo4j-community-$NEO4J_VERSION" "${TOOLS:?}/neo4j"
mkdir -p "$TOOLS/bin"
ln -sfn "$TOOLS/neo4j/bin/neo4j" "$TOOLS/bin/neo4j"
ln -sfn "$TOOLS/neo4j/bin/cypher-shell" "$TOOLS/bin/cypher-shell"

if [ ! -x "$VENV/bin/python" ]; then
	if ! "$PYTHON" -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2> /dev/null; then
		echo "$0: the Neo4j driver needs Python 3.10 or later; set PYTHON to one ($PYTHON is not)" >&2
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

echo
JAVA_HOME="$TOOLS/java" "$TOOLS/java/bin/java" -version 2>&1 | head -1
JAVA_HOME="$TOOLS/java" "$TOOLS/neo4j/bin/neo4j" version
echo "neo4j driver $("$VENV/bin/python" -c 'import neo4j; print(neo4j.__version__)')"
