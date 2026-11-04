import argparse
import csv
import hashlib
import heapq
import io
import os
import random
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import duckdb
from export_dbs.export_duckpgq import export
from utils.duckpgq_runtime import PYTHON, WORKER, connect
from utils.execution import SQL_CSV_PREFIX, engine_failure, execute, run_spec, summarize
from utils.full_pipeline import ENGINE_STAGE, FullHooks, LocalRoot, selected_stages, stage_closure
from utils.config import FullConfig
from utils.query_specs import discover_queries, read_output_types, read_placeholders
from utils.run_state import STATE

CLASSES = ("tips", "simple_bubbles", "reachability_between_annotations", "bicoloured_bubbles")
PARAMETERS = {":LEFT": "'Gene(left)'", ":RIGHT": "'Gene(right)'", ":BLOCK": "'Gene'",
              ":COLORTOP": "'top'", ":COLORDOWN": "'down'", ":REGION": "'Region(r)'"}


def query_text(path: Path) -> str:
    text = path.read_text()
    for name, value in PARAMETERS.items():
        text = text.replace(name, value)
    return text


def fixture(directory: Path, seed: int):
    rng = random.Random(seed)
    count = 0 if seed == -2 else 8
    nodes = [(i * 13 + 7, "A" * rng.choice((3, 4, 5, 9, 20))) for i in range(count)]
    edges = [(a, b, rng.choice((-1, 1)), rng.choice((-1, 1)))
             for a, _ in nodes for b, _ in nodes if seed >= 0 and rng.random() < .15]
    if seed == -1:
        nodes = [(0, 'AAAA'), (1, 'AAAAA'), (2, 'AAAAA'), (3, 'AAAA')]
        edges = [(0, 1, 1, 1), (0, 2, 1, 1), (1, 3, 1, 1), (2, 3, 1, 1)]
        annotations = [(0, 1), (3, 2), (0, 3), (3, 3)]
        colors = [(0, 1, 1), (0, 2, 1), (1, 1, 1), (2, 2, 1), (3, 1, 1), (3, 2, 1)]
    else:
        annotations = [(n, a) for n, _ in nodes for a in range(1, 5) if rng.random() < .35]
        colors = [(n, c, 1) for n, _ in nodes for c in (1, 2) if rng.random() < .7]
    if seed == -3:
        annotations = [(nodes[0][0], 1), (nodes[-1][0], 2)]
    if seed == -4:
        annotations = [(n, a) for n, a in annotations if a != 1]
    if seed == -5:
        nodes = [(0, 'AAAA'), (1, 'A' * 20), (2, 'AAA'), (3, 'AAA'), (4, 'AAAA')]
        edges = [(0, 1, 1, 1), (1, 4, 1, 1), (0, 2, 1, 1), (2, 3, 1, 1), (3, 4, 1, 1)]
        annotations = [(0, 1), (4, 2)]
        colors = []
    source, target = directory / 'fixture.duckdb', directory / 'fixture.duckpgq'
    statements = '''CREATE TABLE nodes(node INTEGER PRIMARY KEY, sequence VARCHAR);
    CREATE TABLE edges(source INTEGER, target INTEGER, leftsign INTEGER, rightsign INTEGER, PRIMARY KEY(source,target));
    CREATE TABLE graph_info(name VARCHAR, k INTEGER); INSERT INTO graph_info VALUES ('fixture',3);
    CREATE TABLE annotation_names(id INTEGER, type VARCHAR, name VARCHAR, fullname VARCHAR);
    INSERT INTO annotation_names VALUES (1,'Gene','left','Gene(left)'),(2,'Gene','right','Gene(right)'),(3,'Region','r','Region(r)'),(4,'Gene','block','Gene(block)');
    CREATE TABLE annotations(node INTEGER, annotation INTEGER);
    CREATE TABLE color_names(id INTEGER, name VARCHAR); INSERT INTO color_names VALUES (1,'top'),(2,'down');
    CREATE TABLE colors(node INTEGER, colorid INTEGER, abundance INTEGER);'''
    with duckdb.connect(str(source)) as connection:
        connection.execute(statements)
        for table, rows, slots in [('nodes', nodes, 2), ('edges', edges, 4), ('annotations', annotations, 2), ('colors', colors, 3)]:
            if rows:
                connection.executemany(f"INSERT INTO {table} VALUES ({','.join('?' for _ in range(slots))})", rows)
    before = hashlib.sha256(source.read_bytes()).hexdigest()
    export(source, target)
    assert hashlib.sha256(source.read_bytes()).hexdigest() == before
    try:
        export(source, target)
        raise AssertionError('export overwrote existing database')
    except FileExistsError:
        pass
    return source, target, nodes, edges, annotations


def distance_oracle(nodes, edges, annotations, left=1, right=2):
    lengths = dict((n, len(s)) for n, s in nodes)
    tagged = {a: {n for n, tag in annotations if tag == a} for a in range(1, 5)}
    adjacency = {}
    for a, b, sa, sb in edges:
        adjacency.setdefault((a, sa), []).append((b, sb))
    queue = [(lengths[n], n, s) for n in tagged[left] for s in (-1, 1)]
    heapq.heapify(queue)
    best = {(n, s): lengths[n] for n in tagged[left] for s in (-1, 1)}
    while queue:
        distance, n, sign = heapq.heappop(queue)
        if best[(n, sign)] != distance:
            continue
        if n in tagged[right]:
            return [(distance,)]
        for neighbor, orientation in adjacency.get((n, sign), []):
            if neighbor not in tagged[right] and neighbor in tagged[1] | tagged[2] | tagged[4]:
                continue
            value = distance + lengths[neighbor] - 2
            if value < best.get((neighbor, orientation), float('inf')):
                best[(neighbor, orientation)] = value
                heapq.heappush(queue, (value, neighbor, orientation))
    return []


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runner-only", action="store_true")
    args = parser.parse_args()
    specs = discover_queries()
    pgq = {spec.queryclass: spec for spec in specs if spec.engines == ('duckpgq',)}
    assert set(pgq) == set(CLASSES)
    assert all(spec.path.name.endswith('.duckpgq.sql') for spec in specs if 'duckpgq' in spec.engines)
    assert ENGINE_STAGE['duckpgq'] == 'duckpgq'
    assert stage_closure('duckpgq') == {'sqlite', 'duckdb', 'duckpgq'}
    assert selected_stages(['duckpgq']) == ['sqlite', 'csv', 'duckdb', 'duckpgq']
    STATE.output_types = {c: read_output_types(ROOT / 'queries' / c / f'{c}.params') for c in CLASSES}
    comparisons = 0
    with tempfile.TemporaryDirectory(prefix='check-duckpgq-') as work:
        root = Path(work)
        for seed in ([-1] if args.runner_only else range(-5, 16)):
            directory = root / str(seed)
            directory.mkdir()
            source, target, nodes, edges, annotations = fixture(directory, seed)
            checksum = hashlib.sha256(target.read_bytes()).hexdigest()
            for cls in CLASSES:
                spec = pgq[cls]
                reference = next(s for s in specs if s.queryclass == cls and 'duckdb' in s.engines)
                text = query_text(spec.path)
                raw = subprocess.run([str(PYTHON), str(WORKER), str(target)], input=text, text=True,
                                     capture_output=True, check=True, timeout=20).stdout
                reference_raw = subprocess.run([str(ROOT / 'tools/bin/duckdb-2.0'), '-no-agent', '-readonly', str(source)],
                                               input=SQL_CSV_PREFIX + query_text(reference.path), text=True,
                                               capture_output=True, check=True, timeout=20).stdout
                assert summarize(raw, 'sql', cls) == summarize(reference_raw, 'sql', cls), (seed, cls, raw, reference_raw)
                if cls == 'reachability_between_annotations':
                    actual = [tuple(map(int, row)) for row in csv.reader(io.StringIO(raw))]
                    assert actual == distance_oracle(nodes, edges, annotations), (seed, actual)
                    if seed == -5:
                        assert actual == [(8,)]
                if seed == -1:
                    expected = {'tips': 2, 'simple_bubbles': 1, 'reachability_between_annotations': 1, 'bicoloured_bubbles': 2}
                    assert summarize(raw, 'sql', cls)[0] == expected[cls]
                comparisons += 1
            with connect(str(target)) as c:
                same = query_text(pgq['reachability_between_annotations'].path).replace("'Gene(right)'", "'Gene(left)'")
                assert c.execute(same).fetchall() == distance_oracle(nodes, edges, annotations, right=1)
            assert hashlib.sha256(target.read_bytes()).hexdigest() == checksum
        STATE.db_dir, STATE.scratch_dir, STATE.query_dir = directory, root / 'scratch', root / 'queries'
        STATE.scratch_dir.mkdir()
        STATE.timeout_s, STATE.repeat = 10, 2
        STATE.placeholders = {c: read_placeholders(pgq[c].params) for c in CLASSES}
        STATE.rows.clear()
        with (root / 'errors.log').open('w') as log:
            STATE.errlog = log
            for cls in CLASSES:
                combo = tuple(PARAMETERS.get(p, str(2 * len(nodes))) for p in STATE.placeholders[cls])
                run_spec('fixture', 'duckpgq', pgq[cls], combo)
        assert len(STATE.rows) == 8 and all(r.sha is not None for r in STATE.rows), STATE.rows
        assert all(STATE.rows[i].sha == STATE.rows[i+1].sha for i in range(0, 8, 2))
        query_directory = root / 'query-fixtures'
        for cls in CLASSES:
            class_dir = query_directory / cls
            class_dir.mkdir(parents=True)
            for spec in specs:
                if spec.queryclass == cls and any(e in spec.engines for e in ('duckdb', 'duckpgq')):
                    shutil.copyfile(spec.path, class_dir / spec.path.name)
            params = STATE.placeholders[cls]
            values = [PARAMETERS.get(p, str(2 * len(nodes))) for p in params]
            header = ' '.join(f'column{i}:{t}' for i, t in enumerate(STATE.output_types[cls]))
            (class_dir / f'{cls}.params').write_text('# <output> ' + header + '\n' +
                ('# <dbname> ' + ' '.join(params) + '\nfixture ' + ' '.join(values) + '\n' if params else ''))
        with duckdb.connect(str(source), read_only=True) as reader, sqlite3.connect(directory / 'fixture.sqlite') as sql:
            for (table,) in reader.execute('SHOW TABLES').fetchall():
                columns = reader.execute(f'DESCRIBE {table}').fetchall()
                sql.execute(f"CREATE TABLE {table} (" + ','.join(row[0] for row in columns) + ')')
                sql.executemany(f"INSERT INTO {table} VALUES (" + ','.join('?' for _ in columns) + ')',
                                reader.execute(f'SELECT * FROM {table}').fetchall())
        configuration = root / 'benchmark.toml'
        configuration.write_text('engines=["duckdb", "duckpgq"]\ntimeout_min=1\nrepeat=2\nevict=true\n')
        result_dir = root / 'benchmark-results'
        bootstrap = ("import runpy,sys; from pathlib import Path; import utils.run_state as state; "
                     f"state.QUERIESDIR=Path({str(query_directory)!r}); "
                     f"sys.argv=['benchmark_test.py','--config',{str(configuration)!r},'fixture',"
                     f"'--results-dir',{str(result_dir)!r},'--no-commit']; "
                     "runpy.run_path('benchmark_test.py',run_name='__main__')")
        result = subprocess.run([str(PYTHON), '-c', bootstrap], cwd=ROOT,
                                env={**os.environ, 'DBG_DBS_DIR': str(directory),
                                     'PATH': str(ROOT / 'tools/bin') + os.pathsep + os.environ.get('PATH', '')},
                                capture_output=True, text=True, timeout=120)
        assert result.returncode == 0, (result.stdout, result.stderr)
        result_dir = next(result_dir.iterdir())
        with (result_dir / 'time.csv').open() as data:
            rows = list(csv.DictReader(data))
        assert len(rows) == 16 and all(row['time (in ms)'].isdigit() for row in rows), rows
        mismatch = result_dir / 'mismatches.log'
        assert not mismatch.exists() or not mismatch.read_text().strip()
        environment = (result_dir / 'environment.log').read_text()
        assert 'extension_sha256' in environment and '9c11bc192a' in environment
        hooks = FullHooks(FullConfig('export', root, str(root / 'local'), None), LocalRoot(root / 'local'), {})
        assert hooks._needed('duckdb', ['duckpgq'])
        hooks.done.add('duckpgq')
        assert not hooks._needed('duckdb', ['duckpgq'])
        assert hooks._needed('duckpgq', ['duckpgq'])
        raw_path = root / 'timeout.raw'
        STATE.timeout_s = .4
        kind, _, _ = execute([str(PYTHON), str(WORKER), str(target)],
                             'SELECT sum(i::HUGEINT * j) FROM range(10000000) t(i), range(10000000) u(j);', raw_path)
        assert kind == 'timeout', kind
        STATE.timeout_s = 10
        kind, _, error = execute([str(PYTHON), str(WORKER), str(target)], 'SELECT * FROM missing_table;', raw_path)
        assert engine_failure(kind, error) == 'error'
        kind, _, error = execute([str(PYTHON), str(WORKER), str(target)], 'CREATE TABLE forbidden(i INT);', raw_path)
        assert engine_failure(kind, error) == 'error'
        kind, _, error = execute([str(PYTHON), str(WORKER), str(target)],
                                 "SET memory_limit='1MB'; SELECT list(i) FROM range(10000000) t(i);", raw_path)
        assert engine_failure(kind, error) == 'oom', (kind, error)
    print(f'OK: {comparisons} cross-engine comparisons; weighted oracle, identical endpoints, repeat hashes, read-only, export dependencies, timeout, error, OOM and full runner checks')


if __name__ == '__main__':
    main()
