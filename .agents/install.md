# Installing dependencies

Read before changing `install/`. Each script installs one dependency into
`tools/` (gitignored, next to `install/`), from pinned downloads whose
SHA-256 is checked, and skips what is already there, so it can be rerun.
The aim is a setup that works the same on the Mac and on Grid'5000 (Linux,
no root); the tools still installed with Homebrew (`sqlite3`, `duckdb`,
`kuzu`, `lbug`, `aria2c`) are to move here too.

## `neo4j.sh`

- Neo4j Community from `dist.neo4j.org` (one tarball for every platform,
  SHA-256 published next to it as `.sha256`), and an Eclipse Temurin JDK
  per platform (`uname -s`-`uname -m`), pinned from Adoptium's API:
  `https://api.adoptium.net/v3/assets/latest/21/hotspot?os=<mac|linux>&architecture=<aarch64|x64>&image_type=jdk`
  gives each tarball's link and SHA-256. Neo4j 5.26 runs on Java 17 or 21.
- `tools/java` and `tools/neo4j` are symlinks to the versioned directories,
  so callers need not know the versions; on macOS the JDK's home is its
  `Contents/Home`. Run Neo4j with `JAVA_HOME=tools/java`.
- The driver goes into `tools/neo4j-venv`, not the vizitig venv, from
  `neo4j-requirements.txt` with `--require-hashes` (every dependency needs a
  pinned hash, `pytz` included); the venv is reinstalled whenever that file
  differs from its copy in the venv. Driver 6.x needs Python ≥ 3.10 (macOS's
  `/usr/bin/python3` is 3.9: pass `PYTHON=`); it supports Neo4j 4.4, 5.x,
  2025.x and 2026.x servers.
- Downloads use `aria2c`, with the build scripts' flags (it is required by
  them already). A download is unpacked in `tools/.download.*` and moved into place only
  once complete, so an interrupted install is not mistaken for an installed
  one; the temporary directory is removed on exit, failure included.
- macOS bash is 3.2: no associative arrays, hence the `case` on the platform.

## `gds.sh`

- Neo4j's Graph Data Science plugin (Community Edition, GPLv3), the
  version `https://graphdatascience.ninja/versions.json` gives for our
  Neo4j (2.13.13 for 5.26.31), downloaded from `graphdatascience.ninja`.
  No checksum is published: the pinned SHA-256 is that of the 2026-10-12
  download.
- Into `tools/gds-<version>/`, reachable as `tools/gds`, which
  `utils/neo4j_server.py` sets as the servers' plugin directory, rather than
  `tools/neo4j/plugins`: `tools/` is shared by the worktrees, and a branch
  without GDS then runs the same Neo4j install unchanged.

## `tools/bin`

All standalone executables are symlinked into `tools/bin` (`aria2c`, `sqlite3`,
`duckdb`, `kuzu`, `lbug`, `neo4j`, `cypher-shell`). Setting
`export PATH="tools/bin:$PATH"` or activating `venv` puts them on `PATH`.

## Other scripts

`bash install/tigergraph.sh` installs the optional TigerGraph Community
4.2.4 Docker image. Its version, platform and immutable digest are pinned
in `install/tigergraph.json`, and the resolved identity is recorded in
`tools/tigergraph-image.json`. Unlike the other installers, this requires
native Linux x86-64 and a local Docker daemon; remote Docker and Desktop
cannot provide the benchmark's local disk/cache semantics. It is not
included in `all.sh`, since Docker access is optional.

- `aria2.sh`: static `aria2c` on Linux (musl static binary from
  `abcfy2/aria2-static-build` 1.37.0); on macOS, symlinks existing `aria2c`
  or installs via Homebrew.
- `sqlite.sh`: official SQLite CLI 3.53.4 (`sqlite-tools-*`) from `sqlite.org`.
- `duckdb.sh`: official DuckDB CLI v1.5.5 from `duckdb/duckdb`.
- `kuzu.sh`: official Kùzu CLI 0.11.3 from `kuzudb/kuzu`; Kùzu is disabled,
  and `all.sh` no longer runs it.
- `lbug.sh`: official LadybugDB CLI 0.21.0 from `LadybugDB/ladybug`.
- `venv.sh`: sets up the main benchmark virtual environment at `code/venv`
  (Python ≥ 3.11), installing vizitig at commit `c9ae844` (from gitlab.inria.fr), `vizibridge>=0.6.2`,
  `networkdisk>=1.1.9`, `networkx>=2.8`, `mypy>=1.14`, and `types-networkx`.
  If base Python tools are missing on Grid'5000, attempts `sudo-g5k apt install`.
- `all.sh`: runs all installer scripts in dependency order, ensures base tools
  (`curl`, `unzip`, `tar`, `gzip`) are present (installing via `sudo-g5k` on
  Grid'5000 if missing), and prints a summary of all installed tool versions.

