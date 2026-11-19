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

## `virtuoso.sh`

- Virtuoso Open Source 7.2.17, native rather than Docker (user decision,
  2026-10-23): Docker Desktop runs it in a VM on macOS, whose page cache
  `purge` does not empty, and `docker exec` adds to the timed span and
  escapes the process-group kill on timeout. Only
  `benchmark_test.py --docker` still runs the Docker image.
- Release assets of `openlink/virtuoso-opensource`, with the SHA-256 GitHub
  publishes for them: on Linux the x86_64 tarball (no aarch64 build: the
  script stops; `all.sh` warns and goes on, the Grid'5000 clusters used,
  grappe and gros, being x86_64), on macOS the `.dmg`, mounted with `hdiutil`, whose app
  bundle holds the tree (`Contents/virtuoso-opensource`, universal binaries).
- Into `tools/virtuoso-<version>/`, reachable as `tools/virtuoso`; the client
  is linked as `isql-vt` (Debian's name), not `isql`, which would shadow
  unixODBC's on `PATH`.
- On Linux, `isql` needs `libncurses.so.5` (and through it `libtinfo.so.5`),
  which Debian 13 does not package; `virtuoso-t` needs only glibc. The two libraries
  come from Debian 12's `libncurses5`/`libtinfo5` 6.4-4 on
  `snapshot.debian.org` (permanent URLs, SHA-256 pinned; they need glibc
  ≥ 2.34), unpacked with `dpkg-deb` (or `ar` and `xz`, not checked by `all.sh`) into
  `tools/virtuoso/lib-ncurses5/`, no root needed (user decision, replacing
  an `apt` fallback). `bin/isql-vt` is a wrapper that sets
  `LD_LIBRARY_PATH`, at the cost of one `sh` start; the benchmark should
  call `bin/isql` with `LD_LIBRARY_PATH` set itself. Checked 2026-10-23 in
  Debian 12 and 13 amd64 containers, as a non-root user: install, server
  start, `isql-vt` queries.
- `isql`'s `exec="…"` argument turns `+` into a space (`1+1` gives a syntax
  error), which would break SPARQL property paths (`p+`); a query read from
  stdin is kept as is.

## `qlever.sh`

- QLever 0.6.0, native (its packages, not Docker): `qlever-index` and
  `qlever-server` into `tools/qlever-0.6.0/` (`tools/qlever`), and
  qlever-control 0.6.0, the `qlever` command `export_qlever.sh` calls (the
  benchmark runs `qlever-server` itself), into `tools/qlever-venv` from `qlever-requirements.txt`
  (`--require-hashes`, made with `uv pip compile --generate-hashes --universal`),
  reinstalled when that file changes, as for `neo4j-venv`. All three are linked
  into `tools/bin`, where qlever-control finds the binaries (Qleverfile
  `SYSTEM = native`). `$PYTHON` defaults to `code/venv`'s, as for `scipy.sh`.
- macOS: arm64 only, the tarball of the `qlever-dev/qlever` Homebrew formula
  (`packages.qlever.dev/mac/…`, its SHA-256 the formula's). Its binaries link
  to Homebrew's `jemalloc`, `openssl@3`, `icu4c@78`, `xz` and `zstd` by
  absolute path; the script `brew install`s any missing (jemalloc was, on
  2026-10-31). System libraries are in the dyld cache, so only the
  `/opt/homebrew` ones are checked.
- Linux: x86_64, Debian 12 or 13 (`VERSION_CODENAME`; anything else stops
  the script). `qlever-bin` from `packages.qlever.dev` (also bookworm's boost
  1.83 backports), and boost 1.83 iostreams/program-options/url, jemalloc,
  ICU and libgomp from `snapshot.debian.org` (permanent URLs), SHA-256 from
  the repositories' `Packages` indexes, unpacked with `dpkg-deb` into
  `libexec/` and `lib/`, no root. `bin/qlever-index` and `bin/qlever-server`
  are bash wrappers setting `LD_LIBRARY_PATH` and `exec -a <name>`, so that
  the process's command line still starts with `qlever-server`, which
  `qlever stop`, `qlever status` and `orphaned_servers()` match. `packages.qlever.dev` keeps only
  current versions: a new release may remove the pinned `.deb` files.
- Checked 2026-10-31 on the Mac (arm64) and in Debian 12 and 13 amd64
  containers as a non-root user: install, rerun, and on Debian 13 `qlever
  index`, `start`, `query`, `status`, `stop` on a two-triple graph.

## `scipy.sh`

- numpy 2.4.4 and scipy 1.17.1 into `tools/scipy-venv`, from
  `scipy-requirements.txt` with `--require-hashes --only-binary :all:` (the
  hashes of the CPython 3.11 to 3.14 wheels for macOS and manylinux), for
  `utils/diameter.py`; reinstalled whenever that file differs from its copy
  in the venv, as for `neo4j-venv`. scipy 1.18 needs Python ≥ 3.12, and
  `venv.sh` accepts 3.11. `$PYTHON` creates the venv, by default `code/venv`'s
  Python (so `all.sh` runs it after `venv.sh`), which `venv.sh` found or installed.

## `souffle.sh`

- Soufflé 2.5, built from the tag's source tarball (SHA-256 pinned from the
  2026-11-12 download; GitHub publishes none for it) with CMake into
  `tools/souffle-2.5/` (`tools/souffle`), with 64-bit `number`s, OpenMP, and
  no SQLite, zlib, ncurses or libffi (user decision: none is needed by the
  compiled programs reading `.facts` files). `SOUFFLE_GIT=OFF` and the version
  passed as `PACKAGE_VERSION`/`GIT_PACKAGE_VERSION`, since a tarball has no git
  history (`--version` would print `UNKNOWN`).
- Not the release's `.deb`: only x86_64 Ubuntu/Fedora packages exist, and
  their `souffle-compile.py` hard-codes `/usr/include` and the dev `.so`
  files, so it needs root. No macOS binary; Homebrew's is a HEAD build with
  32-bit numbers.
- Needs `cmake`, `bison` ≥ 3.0.4, `flex` and a C++17 compiler with OpenMP;
  on macOS, Homebrew's `bison`, `flex` and `libomp` (Apple clang with
  `-Xpreprocessor -fopenmp`), put first on `PATH` / passed as
  `OpenMP_CXX_*`. At query time, the C++ compiler, Python 3 (for
  `souffle-compile.py`) and `mcpp` or `gcc`.
- Grid'5000 (2026-11-19, grvingt-4, Debian 13, g++ 14.2, job 7055266): the
  nodes have every build tool (bison 3.8.2, cmake 3.31) but no `mcpp`, so
  Soufflé preprocesses with `gcc -E`. Built in 3 min 14 s into the shared
  `tools/`, all checks passed (`libgomp`). A transitive closure on a
  2,001-node path compiled in 10.4 s (vs ~3.7 s for the laptop's warm-up
  program) and ran in 3.1 s on 64 threads, using 3 min 19 s of CPU time
  (probably OpenMP threads busy-waiting; not checked). No `-march` among the
  compile flags.
- `souffle-compile.py`, which builds each program, is not relocatable: its
  JSON holds the source tree's include directory, and on macOS it leaves
  out libomp's library (upstream appends OpenMP's flags, not its library).
  The script patches it after installing (idempotent): the installed
  `include/`, and `-L<libomp>/lib -lomp` with its rpath. `tools/` is resolved
  with `pwd -P` first, as it is a link shared by the worktrees.
- Checks: `--version` reports 2.5 and 64 bits, and a compiled program links
  OpenMP (`otool -L` libomp, `ldd` libgomp).
- `tools/bin/souffle` and `tools/bin/souffle-compile.py` are links: `souffle`
  looks for `souffle-compile.py` beside the path it was started as.

## `tools/bin`

All standalone executables are symlinked into `tools/bin` (`aria2c`, `sqlite3`,
`duckdb-1.5`, `duckdb-2.0`, `duckdb`, `kuzu`, `lbug`, `neo4j`, `cypher-shell`, `virtuoso-t`, `isql-vt`,
`qlever`, `qlever-index`, `qlever-server`, `souffle`, `souffle-compile.py`). Setting
`export PATH="tools/bin:$PATH"` or activating `venv` puts them on `PATH`.

## Other scripts

- `aria2.sh`: static `aria2c` on Linux (musl static binary from
  `abcfy2/aria2-static-build` 1.37.0); on macOS, symlinks existing `aria2c`
  or installs via Homebrew.
- `sqlite.sh`: official SQLite CLI 3.53.4 (`sqlite-tools-*`) from `sqlite.org`.
- `duckdb.sh`: official DuckDB CLIs v1.5.5 and v2.0.0 from `duckdb/duckdb`,
  as `tools/bin/duckdb-1.5` and `duckdb-2.0` (the `duckdb15` and `duckdb20`
  engines; exports call `duckdb-1.5`, see `.agents/export.md`);
  `tools/bin/duckdb` is 2.0.0, for people only. 2.0's assets are
  `duckdb-cli-<platform>.tar.gz`, no longer `duckdb_cli-<platform>.zip`; their
  SHA-256 are GitHub's published digests. `tools/` is shared by the
  worktrees: a checkout from before 2026-10-25 runs 2.0 as `duckdb`.
  2.0's CLI is built for x86-64-v3 (AVX2, BMI2, FMA; duckdb PR #24391): on
  the nancy frontend, a QEMU VM without AVX, it dies with `Illegal
  instruction` (so `all.sh` prints no version for it there); grappe and gros
  (Cascade Lake-SP) have these instructions (2026-10-25).
- `kuzu.sh`: official Kùzu CLI 0.11.3 from `kuzudb/kuzu`; Kùzu is disabled,
  and `all.sh` no longer runs it.
- `lbug.sh`: official LadybugDB CLI 0.22.0 from `LadybugDB/ladybug`. Its
  databases (storage version 49) cannot be read by earlier versions.
- `venv.sh`: sets up the main benchmark virtual environment at `code/venv`
  (Python ≥ 3.11), installing vizitig at commit `c9ae844` (from gitlab.inria.fr), `vizibridge>=0.6.2`,
  `networkdisk>=1.1.9`, `networkx>=2.8`, `mypy>=1.14`, and `types-networkx`.
  If base Python tools are missing on Grid'5000, attempts `sudo-g5k apt install`.
- `all.sh`: runs all installer scripts in dependency order, ensures base tools
  (`curl`, `unzip`, `tar`, `gzip`) are present (installing via `sudo-g5k` on
  Grid'5000 if missing), and prints a summary of all installed tool versions.

## `duckpgq.sh`

- DuckPGQ `9c11bc192a` for DuckDB 2.0.0, from DuckDB's community repository
  (`INSTALL duckpgq FROM community`) into a temporary extension directory,
  moved to `tools/duckpgq-<version>/` once its SHA-256 matches
  `install/duckpgq.sha256` (one line per DuckDB platform; only `osx_arm64`
  checked here, the others from Charles Paperman's branch, where Linux
  amd64 ran) and it loads as that version. Rerun: checks, installs nothing.
  If the repository ever serves another build, the script stops: update
  `DUCKPGQ_VERSION` (`utils/engines.py`), the script and the pins together.
- Loaded by name (`SET extension_directories=[…]; LOAD duckpgq`), never by
  path: the binary is signed with the community key, which DuckDB 2.0
  accepts only for an extension installed from the community repository.
  `LOAD '<path>'`, or `INSTALL '<path>'`, of the very same bytes fails the
  signature check (tested 2026-11-07), and the branch had resorted to
  `allow_unsigned_extensions`. `allow_community_extensions=false` makes the
  by-name load fail too.
- `extension_directory` is deprecated in 2.0 (a warning on stdout);
  `extension_directories` is not.
