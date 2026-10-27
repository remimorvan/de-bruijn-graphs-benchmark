import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import platform
import random
import signal
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace

import traversal_ram as base

ROOT = Path(__file__).resolve().parents[1]
FIELDS = ['case', 'shape', 'nodes', 'edges', 'depth', 'max_frontier', 'symmetric', 'cycle_nodes', 'threshold', 'threads', 'phase', 'repetition', 'order', 'status', 'wall_s', 'native_ms', 'cpu_s', 'cpu_per_wall', 'read_bytes', 'major_faults', 'rss_bytes', 'pswpin', 'pswpout', 'reached', 'expected', 'sha256', 'error']


def worker(out, case):
    cpus = base.core_cpus()
    assert len(cpus) >= 6
    os.sched_setaffinity(0, cpus[:6])
    out.mkdir()
    (out / 'memory-before.json').write_text(json.dumps(base.memory_status(), indent=2))
    n, m, depth, frontier, edges, reachable, cycle = base.case_graph(case['base_nodes'], case['shape'], case['fanout'], case.get('cycle', False), case.get('target_nodes'), case.get('symmetric', False))
    common = dict(case=case['name'], shape=case['shape'], nodes=n, edges=m, depth=depth, max_frontier=frontier, symmetric=case.get('symmetric', False), cycle_nodes=cycle, expected=reachable-1)
    with tempfile.TemporaryDirectory(prefix='topology-sparsity-', dir='/dev/shm') as temporary:
        work = Path(temporary)
        args = SimpleNamespace(work=work, output=out, ingest_seed=20261023, ingest_order='ordered', random_ids=False, disconnected_cycle=case.get('cycle', False), symmetric=case.get('symmetric', False))
        root_id = base.write_inputs(args, n, edges)
        settings = []
        with (out / 'time.csv').open('w', buffering=1) as stream:
            writer = csv.DictWriter(stream, fieldnames=FIELDS)
            writer.writeheader()
            try:
                with base.engine('lbug_shortest', work, n, depth, case['timeout_s'], root_id=root_id, expected=reachable-1, symmetric=case.get('symmetric', False)) as (execute, configure, pids, metadata):
                    connection = dict(zip(configure.__code__.co_freevars, (cell.cell_contents for cell in configure.__closure__)))['conn']
                    metadata.update(case=case, cpus=cpus[:6], setting_span='Threshold and thread configuration excluded from timing', statement_reused=True)
                    (out / 'engine.json').write_text(json.dumps(metadata, indent=2))
                    (out / 'query.cypher').write_text(metadata['query'] + ';\n')
                    combinations = [(threshold, threads) for threshold in case['thresholds'] for threads in [1, 6]]
                    active = set(combinations)
                    rng = random.Random(20261027)
                    order = 0
                    for phase, repetitions in [('warmup', 1), ('measured', 3)]:
                        for repetition in range(1, repetitions+1):
                            scheduled = sorted(active)
                            rng.shuffle(scheduled)
                            for threshold, threads in scheduled:
                                connection.execute(f'CALL sparse_frontier_threshold={threshold}').close()
                                result = connection.execute("CALL current_setting('sparse_frontier_threshold') RETURN *")
                                actual = int(result.get_all()[0][0]);result.close()
                                assert actual == threshold
                                configure(threads)
                                settings.append(dict(order=order, threshold=actual, threads=threads, phase=phase, repetition=repetition))
                                (out / 'effective-settings.json').write_text(json.dumps(settings, indent=2))
                                row = dict(common, threshold=threshold, threads=threads, phase=phase, repetition=repetition, order=order)
                                order += 1
                                before = base.snapshot(pids)
                                started = time.perf_counter()
                                try:
                                    value, native = execute()
                                    row.update(status='OK' if value == reachable-1 else 'MISMATCH', reached=value, sha256=base.digest(value), native_ms=native)
                                except Exception as exc:
                                    row.update(status=base.failure(exc), error=str(exc))
                                row['wall_s'] = time.perf_counter()-started
                                after = base.snapshot(pids)
                                for key in ['cpu_s', 'read_bytes', 'major_faults', 'pswpin', 'pswpout']:
                                    row[key] = after[key]-before[key]
                                row['rss_bytes'] = after['rss_bytes']
                                row['cpu_per_wall'] = row['cpu_s']/row['wall_s']
                                writer.writerow(row)
                                print(case['name'], threshold, threads, phase, repetition, row['status'], round(row['wall_s'], 4), flush=True)
                                if row['status'] != 'OK':
                                    active.discard((threshold, threads))
            except Exception as exc:
                writer.writerow(dict(common, phase='setup', status=base.failure(exc), error=str(exc)))
                raise
            finally:
                if (work / 'plan.txt').exists():
                    (out / 'plan.txt').write_text((work / 'plan.txt').read_text())
                (out / 'memory-after.json').write_text(json.dumps(base.memory_status(), indent=2))
    (out / 'complete.json').write_text(json.dumps({'timestamp': time.time()}))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--case-json')
    args = parser.parse_args()
    out = args.output.resolve()
    if args.case_json:
        worker(out, json.loads(args.case_json))
        return
    out.mkdir()
    cpus = base.core_cpus()
    os.sched_setaffinity(0, cpus[:6])
    metadata = dict(timestamp=time.time(), platform=platform.platform(), python=sys.version, cpus=cpus[:6], meminfo=Path('/proc/meminfo').read_text(), cgroup=Path('/proc/self/cgroup').read_text(), code_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), original_harness_sha256=hashlib.sha256((ROOT/'experiments/traversal_ram.py').read_bytes()).hexdigest(), warmup=1, repetitions=3, configuration_order='Seeded shuffle of threshold/thread pairs for warmup and each repetition', memory=base.memory_status(), topology='Original query_topo generator, ordered insertion, sequential identifiers, in-memory Ladybug database, 2 GiB buffer pool', timing='Original engine execute through scalar consumption, threshold/thread setup and warmup excluded. One imported database per graph shared by all thresholds; original query and prepared statement unchanged. Each failed configuration stops; other configurations continue.', sources={'old_sparse_comparison':'experiments/traversal_sparse_report.txt'})
    (out / 'protocol.json').write_text(json.dumps(metadata, indent=2))
    cases = []
    for shape in ['chain', 'binary', 'grid']:
        cases.append(dict(name='small-'+shape, shape=shape, base_nodes=4096 if shape=='grid' else 8191, fanout=8, target_nodes=73711 if shape=='grid' else None, thresholds=[0,64,1000,10000,1000000000], timeout_s=30))
    for shape in ['chain', 'binary', 'grid']:
        cases.append(dict(name='large-'+shape, shape=shape, base_nodes=4096 if shape=='grid' else 8191, fanout=260 if shape=='grid' else 256, target_nodes=2104831 if shape=='grid' else None, thresholds=[0,1000,10000,1000000000], timeout_s=60))
    (out / 'cases.json').write_text(json.dumps(cases, indent=2))
    for case in cases:
        command = [sys.executable, str(Path(__file__).resolve()), '--output', str(out/case['name']), '--case-json', json.dumps(case)]
        started = time.monotonic()
        with (out / (case['name']+'.log')).open('w') as log:
            process = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
            try:
                code = process.wait(timeout=1800)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait()
                code = -signal.SIGKILL
        with (out / 'case-status.jsonl').open('a') as stream:
            stream.write(json.dumps(dict(case=case['name'], returncode=code, wall_s=time.monotonic()-started, watchdog_s=1800))+'\n')
        print('Finished', case['name'], code, flush=True)
        if code:
            raise SystemExit(code)
    (out / 'complete.json').write_text(json.dumps({'timestamp': time.time()}))


if __name__ == '__main__':
    main()
