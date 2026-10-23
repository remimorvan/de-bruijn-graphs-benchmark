import sys
import tomllib
from pathlib import Path

from utils.engines import ALL_ENGINES


def required_paths(engines: list[str], code: Path) -> list[Path]:
    tools = code / "tools"
    paths = [code / "venv/bin/python", tools / "bin/sqlite3", tools / "bin/duckdb"]
    if "lbug" in engines:
        paths.append(tools / "bin/lbug")
    if "neo4j" in engines:
        paths.extend(tools / name for name in ("neo4j/bin/neo4j", "gds", "java/bin/java", "neo4j-venv/bin/python"))
    return paths


def main() -> None:
    code = Path(__file__).resolve().parent.parent
    with Path(sys.argv[1]).open("rb") as stream:
        engines = tomllib.load(stream).get("engines", list(ALL_ENGINES))
    if not isinstance(engines, list) or not engines or any(e not in ALL_ENGINES for e in engines):
        sys.exit("benchmark: invalid engines in config")
    for path in required_paths(engines, code):
        print(path)


if __name__ == "__main__":
    main()
