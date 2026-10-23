import argparse
import csv
import json
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from export_dbs.export_tigergraph import export
from utils.execution import summarize, engine_data_files, evict
from utils import execution_tigergraph as tg_runner
from utils.query_specs import classify
from utils.run import Selection, run
from utils.run_state import STATE
from utils.tigergraph import ROOT, TigerGraphServer, docker
from utils.tigergraph_query import request, result_rows


def fixture(root: Path) -> tuple[sqlite3.Connection, list[tuple[str, str, str, int]]]:
    graph = "synthetic"
    csv_dir = root / f"{graph}_csv"
    csv_dir.mkdir()
    tables: dict[str, tuple[list[str], list[tuple]]] = {
        "nodes": (["node", "sequence"], [(n, "A" * (3 if n in (0, 3, 4, 6, 9, 10) else 5))
                                         for n in range(12)]),
        "annotation_names": (["id", "type", "name", "fullname"], [
            (1, "Gene", "left", "Gene(left)"), (2, "Gene", "right", "Gene(right)"),
            (3, "Block", "wall", "Block(wall)"), (4, "Gene", "opposite", "Gene(opposite)"),
            (5, "Gene", "end", "Gene(end)"), (6, "Gene", "strange,\"\nname", "Gene(strange,\"\nname)"),
            (7, "Gene", "left2", "Gene(left2)")]),
        "annotations": (["node", "annotation"], [(0, 1), (3, 2), (1, 3), (2, 3),
                                                    (4, 4), (6, 5), (10, 6), (5, 7)]),
        "color_names": (["id", "name"], [(1, "red"), (2, "blue,\"\ncolour")]),
        "colors": (["node", "colorid", "abundance"], [(n, n % 2 + 1, -1) for n in range(12)]),
        "graph_info": (["name", "k"], [(graph, 3)]),
    }
    edges: dict[tuple[int, int], tuple[int, int]] = {}
    for u, v, left, right in [(0, 1, 1, 1), (0, 2, 1, 1), (1, 3, 1, 1), (2, 3, 1, 1),
                               (4, 5, 1, -1), (5, 6, -1, 1), (4, 7, 1, 1), (7, 6, 1, 1),
                               (6, 9, 1, 1), (8, 8, 1, -1), (10, 11, 1, 1)]:
        edges[u, v] = left, right
        edges[v, u] = -right, -left
    tables["edges"] = (["source", "target", "leftsign", "rightsign"],
                       [(u, v, l, r) for (u, v), (l, r) in edges.items()])
    states = [(2 * n + code, n, sign) for n in range(12) for code, sign in enumerate((1, -1))]
    tables["states"] = (["id", "node", "sign"], states)
    tables["state_unitigs"] = (["id", "node"], [(s, n) for s, n, _ in states])
    lengths = {n: len(s) for n, s in tables["nodes"][1]}
    tables["signed_edges"] = (["source", "target", "weight"],
                              [(2*u+(l == -1), 2*v+(r == -1), lengths[v]-2)
                               for (u, v), (l, r) in edges.items()])
    db = sqlite3.connect(root / f"{graph}.sqlite")
    for name, (header, rows) in tables.items():
        with (csv_dir / f"{name}.csv").open("w", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(header)
            writer.writerows(rows)
        definitions = ",".join(f'"{c}" {"TEXT" if c in ("sequence", "type", "name", "fullname") else "INTEGER"}'
                               for c in header)
        db.execute(f'CREATE TABLE "{name}" ({definitions})')
        db.executemany(f'INSERT INTO "{name}" VALUES ({",".join("?" for _ in header)})', rows)
    db.commit()
    cases = [("Gene(left)", "Gene(right)", "Nothing", 24),
             ("Gene(left)", "Gene(right)", "Block", 24),
             ("Gene(left)", "Gene(left)", "Gene", 24),
             ("Gene(opposite)", "Gene(end)", "Gene", 24),
             ("Gene(left2)", "Gene(end)", "Gene", 24),
             ("missing", "Gene(right)", "Gene", 24),
             ("Gene(right)", "missing", "Gene", 24),
             ("Gene(left)", "Gene(end)", "Gene", 24),
             ("Gene(strange,\"\nname)", "Gene(strange,\"\nname)", "Gene", 24)]
    return db, cases


def compare(db: sqlite3.Connection, server: TigerGraphServer,
            query: str, params: dict, expected: list[tuple]) -> None:
    source = (ROOT / "queries" / query / f"{query}.gsql").read_text()
    for interpreted in (False, True):
        reply = request(server.gsql_uri if interpreted else server.uri,
                        query, params, 30, source if interpreted else None)
        actual = result_rows(reply, query)
        if sorted(actual) != sorted(expected):
            raise AssertionError(f"{query}, interpreted={interpreted}, {params}:\n"
                                 f"expected {expected}\ngot {actual}")
        STATE.output_types[query] = ["int"] * (4 if query == "simple_bubbles" else 1)
        encode = lambda rows: "".join(",".join(map(str, row)) + "\n" for row in rows)
        assert summarize(encode(actual), "sql", query) == summarize(encode(expected), "sql", query)
        print(f"matched {query}, interpreted={interpreted}, {params}: {len(actual)} rows", flush=True)


def check_runner(root: Path, cases: list[tuple[str, str, str, int]]) -> None:
    specs = []
    classes = ["tips", "simple_bubbles", "reachability_between_annotations"]
    for query in classes:
        params = root / f"{query}.params"
        columns = "source:int target:int firstpath:int secondpath:int" if query == "simple_bubbles" else "n:int"
        text = f"# <output> {columns}\n"
        if query == "reachability_between_annotations":
            text += "# <dbname> :LEFT :RIGHT :BLOCK :MAXDEPTH\n"
            for left, right, block, depth in cases[:-1]:
                text += f"synthetic '{left}' '{right}' '{block}' {depth}\n"
        params.write_text(text)
        for suffix in ("gsql", "sqlite.sql" if query == "reachability_between_annotations" else "sql"):
            spec = classify(ROOT / "queries" / query / f"{query}.{suffix}")
            spec.params = params
            specs.append(spec)
    STATE.db_dir = root
    run_dir = root / f"run-{time.time_ns()}"
    run(Selection(graphs=["synthetic"], classes=classes,
                  engines=["sqlite3", "tigergraph", "tigergraph_interpreted"], specs=specs,
                  timeout_s=30, repeat=2, faster=False, evict=True, run_dir=run_dir,
                  scratch_dir=run_dir / ".scratch", no_commit=True, scratch_results=True,
                  known_graphs=["synthetic"]))
    rows = list(csv.DictReader((run_dir / "time.csv").open()))
    assert len(rows) == 60, len(rows)
    assert all(row["time (in ms)"].isdigit() for row in rows), rows
    assert not (run_dir / "mismatches.log").exists(), (run_dir / "mismatches.log").read_text()
    print("benchmark runner: 60 successful measurements, no mismatches", flush=True)


def fixture_cases() -> list[tuple[str, str, str, int]]:
    with tempfile.TemporaryDirectory(prefix="dbgbench-tigergraph-cases-") as directory:
        db, cases = fixture(Path(directory))
        db.close()
        return cases


def check_timeout(root: Path) -> None:
    work = root / f"timeout-{time.time_ns()}"
    work.mkdir()
    slow = work / "tips.gsql"
    slow.write_text("CREATE QUERY tips() FOR GRAPH DBG SYNTAX V2 {\n"
                    "INT i = 0; ListAccum<INT> @@rows;\n"
                    "WHILE i < 2147483647 DO i = i + 1; END;\n"
                    "PRINT @@rows AS rows;\n}\n")
    spec = classify(ROOT / "queries/tips/tips.gsql")
    spec.path = slow
    STATE.db_dir = root
    STATE.scratch_dir = work / "scratch"
    STATE.query_dir = work / "query"
    STATE.env_log = work / "environment.log"
    STATE.timeout_s, STATE.repeat = 0.5, 2
    STATE.progress = None
    STATE.errlog = sys.stderr
    with tg_runner.tigergraph_server("synthetic"):
        assert STATE.tigergraph_server is not None
        name = STATE.tigergraph_server.name
        STATE.eviction = "fadvise"
        files = engine_data_files("tigergraph", "synthetic")
        assert files
        evict("tigergraph", "synthetic")
        assert "cache eviction failed" not in STATE.env_log.read_text()
        print(f"cache eviction: {len(files)} regular graph files, no errors", flush=True)
        before = len(STATE.rows)
        tg_runner.run_tigergraph("synthetic", "tigergraph_interpreted", spec, (), "slow-tips", None)
        assert len(STATE.rows) == before + 1
        assert STATE.rows[-1].value == "TIMEOUT", STATE.rows[-1]
        assert STATE.tigergraph_server is None
        assert not docker("ps", "--all", "--filter", f"name=^{name}$", "--format", "{{.Names}}")
    print("live timeout: recorded TIMEOUT, stopped repetitions, removed server container", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--work-dir", type=Path)
    parser.add_argument("--runner", action="store_true")
    parser.add_argument("--reuse", action="store_true")
    parser.add_argument("--timeout-check", action="store_true")
    args = parser.parse_args()
    root = args.work_dir or Path(tempfile.mkdtemp(prefix="dbgbench-tigergraph-check-"))
    root.mkdir(exist_ok=True)
    print(f"Synthetic fixtures and results: {root}", flush=True)
    if not (root / "synthetic.sqlite").exists():
        db, cases = fixture(root)
    elif args.reuse:
        db, cases = sqlite3.connect(root / "synthetic.sqlite"), fixture_cases()
    else:
        raise SystemExit("use a fresh work directory or --reuse")
    destination = root / "synthetic.tigergraph"
    if not destination.exists():
        destination = export("synthetic", root)
    with TigerGraphServer(destination) as server:
        for query in ("tips", "simple_bubbles"):
            sql = (ROOT / "queries" / query / f"{query}.sql").read_text()
            compare(db, server, query, {}, db.execute(sql).fetchall())
        sql = (ROOT / "queries/reachability_between_annotations/reachability_between_annotations.sqlite.sql").read_text()
        for left, right, block, depth in cases:
            expected = db.execute(sql, {"LEFT": left, "RIGHT": right, "BLOCK": block, "MAXDEPTH": depth}).fetchall()
            compare(db, server, "reachability_between_annotations",
                    {"left_label": left, "right_label": right, "block_type": block, "maxdepth": depth}, expected)
    db.close()
    if args.runner:
        check_runner(root, cases)
    if args.timeout_check:
        check_timeout(root)


if __name__ == "__main__":
    main()
