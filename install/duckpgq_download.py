import gzip
import hashlib
import os
import sys
import tempfile
import subprocess
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from utils.duckpgq_runtime import ARTIFACTS, DUCKDB_VERSION, EXTENSION, binary_hash, platform_name


def main() -> None:
    name = platform_name()
    compressed_hash, expected_hash = ARTIFACTS[name]
    if EXTENSION.exists() and binary_hash() == expected_hash:
        return
    url = f"https://community-extensions.duckdb.org/v{DUCKDB_VERSION}/{name}/duckpgq.duckdb_extension.gz"
    archive = subprocess.run(["curl", "--fail", "--location", "--silent", "--show-error",
                              "--max-time", "120", url], check=True, capture_output=True).stdout
    if hashlib.sha256(archive).hexdigest() != compressed_hash:
        raise RuntimeError(f"DuckPGQ download checksum mismatch: {url}")
    binary = gzip.decompress(archive)
    if hashlib.sha256(binary).hexdigest() != expected_hash:
        raise RuntimeError("DuckPGQ decompressed checksum mismatch")
    EXTENSION.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=EXTENSION.parent, delete=False) as output:
        temp = Path(output.name)
        try:
            output.write(binary)
            output.flush()
            os.replace(temp, EXTENSION)
        finally:
            temp.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
