import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import json
from pathlib import Path
import statistics


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('directory', type=Path)
    parser.add_argument('--plot', action='store_true')
    args = parser.parse_args()
    root = args.directory.resolve()
    cases = json.loads((root / 'cases.json').read_text())
    groups = defaultdict(list)
    raw = []
    for case in cases:
        path = root / case['name'] / 'time.csv'
        if not path.exists():
            continue
        for original in csv.DictReader(path.open()):
            row = dict(original, source_time_csv=str(path.relative_to(root)))
            raw.append(row)
            if row['threshold']:
                groups[case['name'], int(row['threshold']), int(row['threads'])].append(row)
    summary = []
    for case in cases:
        for threshold in case['thresholds']:
            for threads in [1, 6]:
                rows = groups.get((case['name'], threshold, threads), [])
                failures = [r for r in rows if r['status'] != 'OK']
                measured = [r for r in rows if r['phase'] == 'measured' and r['status'] == 'OK']
                eligible = [r for r in measured if float(r['read_bytes']) == 0 and float(r['major_faults']) == 0]
                status = failures[0]['status'] if failures else 'OK' if len(measured) == 3 else 'INCOMPLETE' if rows else 'NOT_EXECUTED'
                values = [float(r['wall_s']) for r in eligible]
                valid = status == 'OK' and len(values) == 3
                q1, _, q3 = statistics.quantiles(values, n=4, method='inclusive') if valid else (None, None, None)
                summary.append(dict(case=case['name'], shape=case['shape'], nodes=rows[0]['nodes'] if rows else None, edges=rows[0]['edges'] if rows else None, depth=rows[0]['depth'] if rows else None, max_frontier=rows[0]['max_frontier'] if rows else None, threshold=threshold, threads=threads, status=status, failure_phase=failures[0]['phase'] if failures else '', measured_successes=len(measured), eligible_ram=len(eligible), excluded_io=len(measured)-len(eligible), median_s=statistics.median(values) if valid else None, q1_s=q1, q3_s=q3, cpu_per_wall=statistics.median(float(r['cpu_per_wall']) for r in eligible) if valid else None, speedup_1_to_6=None, timeout_s=case['timeout_s'], source_time_csv=case['name']+'/time.csv'))
    for row in summary:
        baseline = next(r for r in summary if (r['case'], r['threshold'], r['threads']) == (row['case'], row['threshold'], 1))
        if row['median_s'] is not None and baseline['median_s'] is not None:
            row['speedup_1_to_6'] = baseline['median_s'] / row['median_s']
    for row in raw:
        if row['status'] == 'OK':
            assert int(row['reached']) == int(row['expected'])
            assert row['sha256'] == hashlib.sha256((row['expected']+'\n').encode()).hexdigest()
    known_inputs = []
    source_root = Path(__file__).resolve().parents[1]
    for path in (source_root / 'experiments/results').glob('traversal-*/**/input.json'):
        data = json.loads(path.read_text())
        known_inputs.append((path, data))
    input_matches = {}
    for case in cases:
        path = root / case['name'] / 'input.json'
        if not path.exists():
            continue
        data = json.loads(path.read_text())
        keys = ['topology_sha256', 'nodes_csv_sha256', 'edges_csv_sha256', 'root_id']
        input_matches[case['name']] = [str(p.relative_to(source_root)) for p, previous in known_inputs if all(data.get(key) is not None and data.get(key) == previous.get(key) for key in keys)]
    for name, data in [('raw.csv', raw), ('summary.csv', summary)]:
        if data:
            with (root / name).open('w') as stream:
                writer = csv.DictWriter(stream, fieldnames=list(data[0]))
                writer.writeheader();writer.writerows(data)
    result = dict(complete=(root / 'complete.json').exists(), summary=summary, statuses=dict(Counter(r['status'] for r in raw)), raw_rows=len(raw), notes=['Measured medians exclude warmup, failed configurations and physical I/O intervals.', 'One warmup and three repetitions requested for each threshold/thread pair; native timeout 30 s for 73,711 nodes and 60 s for 2,104,831 nodes.', 'NOT_EXECUTED is distinct from a query failure. INCOMPLETE may indicate an ongoing run.', 'sparse_frontier_threshold=0 causes an early switch to dense, not necessarily a dense initial frontier.', 'No dense/sparse transition counter was collected; implementation explanations are based on the versioned source code.', 'All thresholds of one graph share the exact same imported in-memory database and original prepared SHORTEST query.'])
    result['identical_prior_inputs'] = input_matches
    result['source_files_sha256'] = {str(p.relative_to(source_root)): hashlib.sha256(p.read_bytes()).hexdigest() for p in [source_root/'experiments/traversal_ram.py', source_root/'experiments/topology_sparsity.py', source_root/'tools/ladybug-utils.cpp', source_root/'tools/ladybug-frontier.cpp', source_root/'tools/ladybug-frontier.h']}
    tree = json.loads((source_root / 'tools/ladybug-v0.21.0-tree.json').read_text())
    blobs = {item['path']: item.get('sha') for item in tree['tree']}
    files = {'ladybug-utils.cpp': 'src/function/gds/gds_utils.cpp', 'ladybug-frontier.cpp': 'src/function/gds/gds_frontier.cpp', 'ladybug-frontier.h': 'src/include/function/gds/gds_frontier.h', 'ladybug-task.cpp': 'src/function/gds/gds_task.cpp'}
    verified = {}
    for name, path in files.items():
        content = (source_root / 'tools' / name).read_bytes()
        blob = hashlib.sha1(b'blob '+str(len(content)).encode()+b'\0'+content).hexdigest()
        assert blob == blobs[path]
        verified[path] = {'git_blob_sha1': blob, 'source': 'https://github.com/LadybugDB/ladybug/blob/'+tree['sha']+'/'+path}
    result['versioned_source_evidence'] = dict(commit=tree['sha'], verified_files=verified, switch_condition='SPFrontierPair: sparseFrontier->size() > threshold; cumulative entries retained in this shortest-path frontier.', sparse_scheduling='scheduleFrontierTask calls task->runSparse() directly; dense execution uses the task scheduler.', sparse_active_lookup='SPFrontierPair::getActiveNodesOnCurrentFrontier iterates stored entries and filters their iteration number.')
    (root / 'summary.json').write_text(json.dumps(result, indent=2, allow_nan=False))
    if args.plot:
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
        fig, axes = plt.subplots(2, 3, figsize=(12, 7), sharey=True, constrained_layout=True)
        version = json.loads((root / cases[0]['name'] / 'engine.json').read_text())['version']
        fig.suptitle(f'LadybugDB {version} · seuil sparse · médianes de trois répétitions')
        for ax, case in zip(axes.flat, cases):
            for threads, color in [(1, '#3467cd'), (6, '#d76b28')]:
                selected = [r for r in summary if r['case'] == case['name'] and r['threads'] == threads]
                good = [(i, r['median_s']) for i, r in enumerate(selected) if r['median_s'] is not None]
                ax.scatter([r[0] for r in good], [r[1] for r in good], color=color, label=f'{threads} thread' + ('s' if threads > 1 else ''), marker='o' if threads == 1 else 's')
                failed = ['10⁹' if r['threshold'] == 1000000000 else str(r['threshold']) for r in selected if r['status'] not in ['OK', 'NOT_EXECUTED', 'INCOMPLETE']]
                if failed:
                    ax.text(.02, .13 if threads == 1 else .05, f'{threads} t : TIMEOUT ({case["timeout_s"]} s) · seuils ' + ', '.join(failed), transform=ax.transAxes, fontsize=7, va='top', color=color)
            ax.set_xticks(range(len(case['thresholds'])), ['10⁹' if t == 1000000000 else str(t) for t in case['thresholds']], rotation=30)
            title = {'chain': 'Chaîne', 'binary': 'Arbre binaire', 'grid': 'Grille'}[case['shape']]
            count = next((r['nodes'] for r in summary if r['case'] == case['name'] and r['nodes']), None)
            ax.set(title=title+' · '+(f'{int(count):,}'.replace(',', ' ') if count else 'non exécuté')+' sommets', xlabel='sparse_frontier_threshold', ylabel='Temps médian · s', yscale='log')
            ax.grid(alpha=.2)
        handles, labels = axes.flat[0].get_legend_handles_labels()
        fig.legend(handles, labels, loc='lower center', bbox_to_anchor=(.5, -.045), ncol=2, frameon=False)
        fig.savefig(root / 'thresholds.png', dpi=160, bbox_inches='tight')
        fig.savefig(root / 'thresholds.svg', bbox_inches='tight')
        plt.close(fig)
    print(json.dumps(dict(complete=result['complete'], statuses=result['statuses'], raw_rows=len(raw))))


if __name__ == '__main__':
    main()
