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
