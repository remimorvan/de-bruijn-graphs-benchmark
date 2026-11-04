import hashlib
import platform
from pathlib import Path

DUCKDB_VERSION = "2.0.0"
EXTENSION_VERSION = "9c11bc192a"
ROOT = Path(__file__).resolve().parent.parent
PYTHON = ROOT / "tools" / "duckpgq-venv" / "bin" / "python"
WORKER = ROOT / "utils" / "duckpgq_query.py"
EXPORTER = ROOT / "export_dbs" / "export_duckpgq.py"
EXTENSION = ROOT / "tools" / f"duckpgq-{EXTENSION_VERSION}" / "duckpgq.duckdb_extension"
ARTIFACTS = {
    "linux_amd64": ("62bcf9563e04b7740e52dda2c17d77e87f646a21cec1af0c5938cca7eca7b2c9", "4bcbed6acaf0cba2abbce90ece60198911fcb6229fae07d7263d7f60a2badc59"),
    "linux_arm64": ("052fd6d69eed34dbd7c9b82f2290c0f336aca514df608cc1a255febe5183b6ab", "d01ddb39dc519c765386a39891805bbbc3afee829a55015b2adec153a769b916"),
    "osx_amd64": ("5bedf804c695150cfe5a61cce67048bc43a68069032fbbd82136a597d17081a6", "35d02af0e8cd1cf8779d3b134c60db7bef396414a73cca032130ce383dbcc229"),
    "osx_arm64": ("c6968007f568c3688f0ec33e2a465d58d4d2727f2532c52d7cfcd645fb744258", "4ebefd0fe88d4b31ca6ca89a6fcb77b2343dd8dda032ee7df74310cedddc5faf"),
}


def platform_name() -> str:
    system = {"Linux": "linux", "Darwin": "osx"}.get(platform.system())
    machine = {"x86_64": "amd64", "AMD64": "amd64", "aarch64": "arm64", "arm64": "arm64"}.get(platform.machine())
    name = f"{system}_{machine}"
    if name not in ARTIFACTS:
        raise RuntimeError(f"unsupported DuckPGQ platform: {platform.system()} {platform.machine()}")
    return name


def binary_hash() -> str:
    with EXTENSION.open("rb") as binary:
        return hashlib.file_digest(binary, "sha256").hexdigest()


def connect(database: str = ":memory:", read_only: bool = True):
    import duckdb

    if duckdb.__version__ != DUCKDB_VERSION:
        raise RuntimeError(f"DuckPGQ requires DuckDB {DUCKDB_VERSION}, got {duckdb.__version__}")
    if binary_hash() != ARTIFACTS[platform_name()][1]:
        raise RuntimeError(f"DuckPGQ extension checksum mismatch: {EXTENSION}")
    connection = duckdb.connect(database, read_only=read_only and database != ":memory:",
                                config={"allow_unsigned_extensions": True})
    try:
        connection.execute("LOAD '" + str(EXTENSION).replace("'", "''") + "'")
        connection.execute("SET active_grammar_extensions = ['duckpgq']")
        version = connection.execute("SELECT extension_version FROM duckdb_extensions() WHERE extension_name = 'duckpgq'").fetchone()
        if version != (EXTENSION_VERSION,):
            raise RuntimeError(f"unexpected DuckPGQ extension version: {version}")
        return connection
    except BaseException:
        connection.close()
        raise
