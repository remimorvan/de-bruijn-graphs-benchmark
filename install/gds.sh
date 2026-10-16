#! /bin/bash
set -euo pipefail

# ---
# Installs into tools/ the Graph Data Science plugin of Neo4j (install/neo4j.sh),
# reachable as tools/gds, the plugin directory of utils/neo4j_server.py's servers.
# Checks the SHA-256 of the download, and skips it if already installed.
# ---

# The version for Neo4j 5.26.31 (https://graphdatascience.ninja/versions.json), and
# the SHA-256 of its download on 2026-10-12: none is published.
GDS_VERSION="2.13.13"
GDS_SHA256="17cfceb0c78e897baea3dfcdbd852dff779980bcc1eb444126338694bb053264"
GDS_JAR="neo4j-graph-data-science-$GDS_VERSION.jar"

HERE="$(cd "$(dirname "$0")" && pwd)"
TOOLS="$(cd "$HERE/.." && pwd)/tools"
DEST="$TOOLS/gds-$GDS_VERSION"

if [ -d "$TOOLS/bin" ]; then
	export PATH="$TOOLS/bin:$PATH"
fi
if ! command -v aria2c > /dev/null; then
	echo "$0: aria2c is needed for the download" >&2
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

if [ -d "$DEST" ]; then
	echo "$DEST already installed"
else
	TMP="$(mktemp -d "$TOOLS/.download.XXXXXX")"
	URL="https://graphdatascience.ninja/$GDS_JAR"
	echo "Downloading $URL..."
	aria2c -x 8 -s 8 -k 20M --file-allocation=none --allow-overwrite=true --auto-file-renaming=false \
		--max-tries=20 --retry-wait=10 \
		--console-log-level=warn --summary-interval=0 \
		-d "$TMP/gds" -o "$GDS_JAR" "$URL"
	GOT="$(sha256 "$TMP/gds/$GDS_JAR")"
	if [ "$GOT" != "$GDS_SHA256" ]; then
		echo "$0: SHA-256 mismatch for $URL: got $GOT, pinned $GDS_SHA256" >&2
		exit 1
	fi
	mv "${TMP:?}/gds" "${DEST:?}"
	rm -rf "${TMP:?}"
	echo "Installed $DEST"
fi

ln -sfn "gds-$GDS_VERSION" "${TOOLS:?}/gds"
