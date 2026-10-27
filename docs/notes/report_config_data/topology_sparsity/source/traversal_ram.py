import argparse
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import random
import resource
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter
from contextlib import contextmanager
from itertools import chain, islice

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def tree(n, shape):
    stretch = {"chain": n, "binary": 1, "stretched": 32}[shape]
    edges = []
    depths = [0] * n
    for v in range(1, n):
        segment, offset = divmod(v - 1, stretch)
        parent = v - 1 if offset else (0 if segment < 2 else ((segment - 2) // 2 + 1) * stretch)
        assert 0 <= parent < v
        depths[v] = depths[parent] + 1
        edges.append((parent, v))
    return edges, max(depths), max(Counter(depths).values())


def grid(n):
    columns = math.isqrt(n - 1) + 1
    edges = []
    levels = []
    for u in range(n):
        row, column = divmod(u, columns)
        levels.append(row + column)
        if column + 1 < columns and u + 1 < n:
            edges.append((u, u + 1))
        if u + columns < n:
            edges.append((u, u + columns))
    return edges, max(levels), max(Counter(levels).values())


def graph(base_nodes, shape, fanout, target_nodes=None):
    skeleton, depth, frontier = grid(base_nodes) if shape == "grid" else tree(base_nodes, shape)
    if fanout == 0:
        if target_nodes is not None:
            raise ValueError("target-nodes requires positive gadget fanout")
        return base_nodes, len(skeleton), depth, frontier, iter(skeleton)
    extra = 0
    if target_nodes is not None:
        minimum, extra = divmod(target_nodes - base_nodes, len(skeleton))
        if minimum < 1 or fanout != minimum:
            raise ValueError(f"target-nodes requires fanout={minimum} >= 1")
    levels = [0] * base_nodes
    for u, v in skeleton:
        levels[v] = max(levels[v], levels[u] + 1)
    widths = Counter(2 * level for level in levels)
    for index, (u, v) in enumerate(skeleton):
        widths[2 * levels[u] + 1] += fanout + (index < extra)

    def expanded_edges():
        start = base_nodes
        for j, (u, v) in enumerate(skeleton):
            edge_fanout = fanout + (j < extra)
            for middle in range(start, start + edge_fanout):
                yield u, middle
                yield middle, v
            start += edge_fanout

    intermediate_nodes = fanout * len(skeleton) + extra
    return (base_nodes + intermediate_nodes, 2 * intermediate_nodes,
            2 * depth, max(widths.values()), expanded_edges())


def core_cpus():
    cores = {}
    for cpu in sorted(os.sched_getaffinity(0)):
        base = Path(f"/sys/devices/system/cpu/cpu{cpu}/topology")
        key = (base.joinpath("physical_package_id").read_text(), base.joinpath("core_id").read_text())
        cores.setdefault(key, cpu)
    return list(cores.values())


def symmetric_edges(edges):
    for u, v in edges:
        yield u, v
        yield v, u


def case_graph(base_nodes, shape, fanout, disconnected_cycle=False, target_nodes=None, symmetric=False):
    n, m, depth, frontier, edges = graph(base_nodes, shape, fanout, target_nodes)
    reachable_nodes = n
    cycle_nodes = 2 * n if disconnected_cycle else 0
    if disconnected_cycle:
        cycle = ((v, reachable_nodes + (v - reachable_nodes + 1) % cycle_nodes)
                 for v in range(reachable_nodes, reachable_nodes + cycle_nodes))
        edges = chain(edges, cycle)
        n += cycle_nodes
        m += cycle_nodes
    if symmetric:
        edges = symmetric_edges(edges)
        m *= 2
    return n, m, depth, frontier, edges, reachable_nodes, cycle_nodes


def descendants(pid):
    found = [pid]
    for parent in found:
        for task in Path(f"/proc/{parent}/task").glob("*/children"):
            try:
                children = task.read_text().split()
                found.extend(int(p) for p in children if int(p) not in found)
            except FileNotFoundError:
                pass
    return found


def snapshot(pids):
    cpu = 0.0
    reads = faults = rss = 0
    for pid in pids:
        try:
            stat = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
            if pid == os.getpid():
                usage = resource.getrusage(resource.RUSAGE_SELF)
                cpu += usage.ru_utime + usage.ru_stime
            else:
                cpu += (int(stat[11]) + int(stat[12])) / os.sysconf("SC_CLK_TCK")
            faults += int(stat[9])
            rss += int(stat[21]) * os.sysconf("SC_PAGE_SIZE")
            io = dict(line.split(": ") for line in Path(f"/proc/{pid}/io").read_text().splitlines())
            reads += int(io["read_bytes"])
        except FileNotFoundError:
            pass
    vm = dict(line.split() for line in Path("/proc/vmstat").read_text().splitlines())
    return dict(cpu_s=cpu, read_bytes=reads, major_faults=faults,
                rss_bytes=rss, pswpin=int(vm["pswpin"]), pswpout=int(vm["pswpout"]))


def digest(value):
    return hashlib.sha256(f"{value}\n".encode()).hexdigest()


def memory_status():
    path = Path("/proc/self/cgroup").read_text().strip().split(":")[-1]
    base = Path("/sys/fs/cgroup") / path.lstrip("/")
    result = dict(cgroup=path)
    for key in ("memory.high", "memory.max", "memory.current", "memory.peak", "memory.swap.max", "memory.swap.current"):
        if (base / key).exists():
            result[key] = (base / key).read_text().strip()
    if (base / "memory.events").exists():
        result["memory.events"] = {k: int(v) for k, v in (line.split() for line in (base / "memory.events").read_text().splitlines())}
    return result


def shuffled_extension(rows, original_count, seed):
    if original_count == len(rows):
        random.Random(seed).shuffle(rows)
        yield from rows
        return
    original, extension = rows[:original_count], rows[original_count:]
    random.Random(seed).shuffle(original)
    random.Random(seed + ":cycle").shuffle(extension)
    rng = random.Random(seed + ":mix")
    i = j = 0
    while i < len(original) and j < len(extension):
        if rng.randrange(len(original) - i + len(extension) - j) < len(original) - i:
            yield original[i]
            i += 1
        else:
            yield extension[j]
            j += 1
    yield from islice(original, i, None)
    yield from islice(extension, j, None)


def interleave_rows(first, first_count, second, second_count, rng):
    first, second = iter(first), iter(second)
    while first_count and second_count:
        if rng.randrange(first_count + second_count) < first_count:
            yield next(first)
            first_count -= 1
        else:
            yield next(second)
            second_count -= 1
    yield from first
    yield from second


def shuffled_symmetric_rows(rows, reachable_count, seed):
    forward = [row for row in rows if row[3]]
    backward = [row for row in rows if not row[3]]
    yield from interleave_rows(shuffled_extension(forward, reachable_count // 2, seed), len(forward),
                               shuffled_extension(backward, reachable_count // 2, seed + ":returns"), len(backward),
                               random.Random(seed + ":returns_mix"))


def write_inputs(args, n, edges):
    seed = args.ingest_seed
    symmetric = getattr(args, "symmetric", False)
    reachable_nodes = n // 3 if getattr(args, "disconnected_cycle", False) else n
    if args.random_ids:
        ids = random.Random(f"{seed}:ids").sample(range(1, 1 << 63), reachable_nodes)
        occupied = set(ids) if n > reachable_nodes else None
        cycle_rng = random.Random(f"{seed}:cycle_ids")
        for _ in range(n - reachable_nodes):
            value = cycle_rng.randrange(1, 1 << 63)
            while value in occupied:
                value = cycle_rng.randrange(1, 1 << 63)
            occupied.add(value)
            ids.append(value)
        del occupied
    else:
        ids = range(n)
    order = list(range(n)) if args.ingest_order == "random" else range(n)
    if args.ingest_order == "random":
        order = shuffled_extension(order, reachable_nodes, f"{seed}:nodes")
    reachable_nodes_csv = hashlib.sha256(b"id\n")
    with (args.work / "nodes.csv").open("w") as f:
        f.write("id\n")
        for position, i in enumerate(order):
            line = f"{ids[i]}\n"
            f.write(line)
            if i < reachable_nodes:
                reachable_nodes_csv.update(line.encode())
            if i == 0:
                root_position = position
    topology = hashlib.sha256(f"nodes={n}\n".encode())
    reachable_topology = hashlib.sha256(f"nodes={reachable_nodes}\n".encode())
    reachable_mapped = hashlib.sha256()
    reachable_edges_csv = hashlib.sha256(b"source,target\n")
    mapped = hashlib.sha256()
    forward_topology = hashlib.sha256(f"nodes={n}\n".encode())
    forward_mapped = hashlib.sha256()
    forward_edges_csv = hashlib.sha256(b"source,target\n")
    shuffled = [] if args.ingest_order == "random" else None
    edge_count = 0
    reachable_edge_count = 0
    with (args.work / "edges.csv").open("w") as f:
        f.write("source,target\n")
        for edge_index, (u, v) in enumerate(edges):
            is_forward = not symmetric or edge_index % 2 == 0
            topology.update(f"{u},{v}\n".encode())
            a, b = ids[u], ids[v]
            line = f"{a},{b}\n"
            mapped.update(line.encode())
            if is_forward:
                forward_topology.update(f"{u},{v}\n".encode())
                forward_mapped.update(line.encode())
                if shuffled is None:
                    forward_edges_csv.update(line.encode())
            if u < reachable_nodes and v < reachable_nodes:
                reachable_edge_count += 1
                reachable_topology.update(f"{u},{v}\n".encode())
                reachable_mapped.update(line.encode())
                if shuffled is None:
                    reachable_edges_csv.update(line.encode())
            edge_count += 1
            if shuffled is None:
                f.write(line)
            else:
                shuffled.append((a, b, u < reachable_nodes, is_forward))
        if shuffled is not None:
            ordered_rows = shuffled_symmetric_rows(shuffled, reachable_edge_count, f"{seed}:edges") if symmetric else shuffled_extension(shuffled, reachable_edge_count, f"{seed}:edges")
            for a, b, is_reachable, is_forward in ordered_rows:
                line = f"{a},{b}\n"
                f.write(line)
                if is_forward:
                    forward_edges_csv.update(line.encode())
                if is_reachable:
                    reachable_edges_csv.update(line.encode())
    id_map = hashlib.sha256()
    reachable_id_map = hashlib.sha256()
    for index, value in enumerate(ids):
        id_map.update(f"{value}\n".encode())
        if index < reachable_nodes:
            reachable_id_map.update(f"{value}\n".encode())
    manifest = dict(ingest_order=args.ingest_order, random_ids=args.random_ids, ingest_seed=seed,
                    nodes=n, edges=edge_count, root_id=ids[0], root_ingest_position=root_position,
                    topology_sha256=topology.hexdigest(), id_map_sha256=id_map.hexdigest(),
                    canonical_mapped_edges_sha256=mapped.hexdigest(), id_prefix=list(ids[:8]),
                    reachable_nodes=reachable_nodes, expected_reached=reachable_nodes - 1,
                    cycle_nodes=n-reachable_nodes, reachable_topology_sha256=reachable_topology.hexdigest(),
                    reachable_id_map_sha256=reachable_id_map.hexdigest(),
                    reachable_mapped_edges_sha256=reachable_mapped.hexdigest(),
                    reachable_nodes_csv_sha256=reachable_nodes_csv.hexdigest(),
                    reachable_edges_csv_sha256=reachable_edges_csv.hexdigest(),
                    symmetric=symmetric, forward_topology_sha256=forward_topology.hexdigest(),
                    forward_canonical_mapped_edges_sha256=forward_mapped.hexdigest(),
                    forward_edges_csv_sha256=forward_edges_csv.hexdigest())
    for filename in ("nodes.csv", "edges.csv"):
        with (args.work / filename).open("rb") as f:
            manifest[filename.replace(".", "_") + "_sha256"] = hashlib.file_digest(f, "sha256").hexdigest()
    (args.output / "input.json").write_text(json.dumps(manifest, indent=2))
    return ids[0]


@contextmanager
def engine(name, work, n, depth, timeout, neo4j_profiles=0, root_id=0, duckdb_profiles=0, expected=None, symmetric=False, duckdb_memory_gib=2):
    expected = n - 1 if expected is None else expected
    if name == "duckdb":
        import duckdb
        conn = duckdb.connect(":memory:", config={"threads": 1, "memory_limit": f"{duckdb_memory_gib}GiB",
                                                 "temp_directory": "", "max_temp_directory_size": "0B",
                                                 "preserve_insertion_order": True})
        try:
            for query in ("CREATE TABLE Vertex(id BIGINT PRIMARY KEY)",
                          "CREATE TABLE Edge(source BIGINT, target BIGINT)",
                          f"COPY Vertex FROM '{work / 'nodes.csv'}' (HEADER true)",
                          f"COPY Edge FROM '{work / 'edges.csv'}' (HEADER true)",
                          "CREATE INDEX edge_source ON Edge(source)", "ANALYZE"):
                conn.execute(query)
            query = (f"WITH RECURSIVE reached(id) AS (SELECT id FROM Vertex WHERE id = {root_id} "
                     "UNION SELECT e.target FROM Edge e JOIN reached r ON e.source = r.id) "
                     f"SELECT count(*) AS reached FROM reached WHERE id <> {root_id}")
            (work / "plan.txt").write_text("\n".join(row[1] for row in conn.execute("EXPLAIN " + query).fetchall()))
            settings = dict(conn.execute("SELECT name, value FROM duckdb_settings() WHERE name IN "
                                         "('threads', 'memory_limit', 'temp_directory', 'max_temp_directory_size', "
                                         "'preserve_insertion_order', 'index_scan_percentage', 'index_scan_max_count')").fetchall())
            successful_threads = set()
            current_threads = 1

            def execute():
                timer = threading.Timer(timeout, conn.interrupt)
                timer.daemon = True
                timer.start()
                try:
                    value = int(conn.execute(query).fetchall()[0][0])
                    if value == expected:
                        successful_threads.add(current_threads)
                    return value, None
                finally:
                    timer.cancel()
                    timer.join()

            def configure(threads):
                nonlocal current_threads
                conn.execute(f"SET threads={threads}")
                current_threads = threads

            yield execute, configure, [os.getpid()], {"version": duckdb.__version__, "query": query,
                                                      "settings": settings, "in_memory": True,
                                                      "root_id": root_id, "strategy": "recursive_union",
                                                      "indexes": ["Vertex.id PRIMARY KEY", "Edge.source ART"],
                                                      "import_threads": 1, "spill_disabled": True}
            for threads in sorted(successful_threads):
                configure(threads)
                for index in range(1, duckdb_profiles + 1):
                    path = work / f"profile-t{threads}-{index}.json"
                    conn.execute("SET enable_profiling='json'")
                    conn.execute(f"SET profiling_output='{path}'")
                    metrics = dict(index=index, threads=threads, query=query, expected=expected)
                    before = snapshot([os.getpid()])
                    start = time.perf_counter()
                    try:
                        value, _ = execute()
                        metrics.update(status="OK" if value == expected else "MISMATCH", reached=value,
                                       sha256=digest(value))
                    except Exception as exc:
                        metrics.update(status=failure(exc), error=str(exc))
                    metrics["profile_wall_s"] = time.perf_counter() - start
                    after = snapshot([os.getpid()])
                    conn.execute("PRAGMA disable_profiling")
                    for key in ("cpu_s", "read_bytes", "major_faults", "pswpin", "pswpout"):
                        metrics[key] = after[key] - before[key]
                    metrics["rss_bytes"] = after["rss_bytes"]
                    (work / f"profile-t{threads}-{index}-metrics.json").write_text(json.dumps(metrics, indent=2))
                    print(f"PROFILE t={threads} {index}: {metrics['status']} {metrics['profile_wall_s']:.4f}s", flush=True)
                    if metrics["status"] != "OK":
                        break
        finally:
            conn.close()
    elif name in {"lbug", "lbug_shortest", "lbug_shortest_sparse"}:
        import ladybug
        db = ladybug.Database(":memory:", buffer_pool_size=2 << 30, max_num_threads=len(core_cpus()))
        conn = ladybug.Connection(db)
        try:
            for q in ("CREATE NODE TABLE Vertex(id INT64, PRIMARY KEY(id))",
                      "CREATE REL TABLE Edge(FROM Vertex TO Vertex)",
                      f"COPY Vertex FROM '{work / 'nodes.csv'}' (HEADER=true)",
                      f"COPY Edge FROM '{work / 'edges.csv'}' (HEADER=true)",
                      f"CALL var_length_extend_max_depth={depth}"):
                conn.execute(q).close()
            conn.set_query_timeout(round(timeout * 1000))
            if name == "lbug_shortest_sparse":
                conn.execute("CALL sparse_frontier_threshold=1000000000").close()
            setting = conn.execute("CALL current_setting('sparse_frontier_threshold') RETURN *")
            threshold = int(setting.get_all()[0][0])
            setting.close()
            mode = " SHORTEST " if name != "lbug" else ""
            query = f"MATCH (s:Vertex {{id: {root_id}}})-[:Edge*{mode}1..{depth}]->(t:Vertex) RETURN count(DISTINCT t) AS reached"
            plan = conn.execute("EXPLAIN " + query)
            (work / "plan.txt").write_text("\n".join(str(row[0]) for row in plan.get_all()))
            plan.close()
            prepared = conn.prepare(query)
            root_result = conn.execute(f"MATCH (s:Vertex {{id: {root_id}}}) RETURN id(s)")
            internal_root = root_result.get_all()[0][0]
            root_result.close()

            def execute():
                result = conn.execute(prepared)
                try:
                    rows = result.get_all()
                    return int(rows[0][0]), result.get_execution_time()
                finally:
                    result.close()

            def configure(threads):
                conn.execute(f"CALL THREADS={threads}").close()

            yield execute, configure, [os.getpid()], {"version": ladybug.__version__, "query": query,
                                                    "buffer_pool_bytes": 2 << 30, "in_memory": True,
                                                    "sparse_frontier_threshold": threshold,
                                                    "root_id": root_id, "root_internal_id": internal_root,
                                                    "strategy": "shortest" if mode else "variable_length"}
        finally:
            conn.close()
            db.close()
    else:
        import neo4j
        from utils.neo4j_server import Neo4jMemory, Neo4jServer

        class LocalServer(Neo4jServer):
            def settings(self, port):
                settings = super().settings(port)
                settings.pop("server.directories.plugins")
                settings.pop("dbms.security.procedures.unrestricted")
                settings["server.jvm.additional"] += " -XX:ActiveProcessorCount=" + str(len(core_cpus()))
                return settings

        store = work / "store"
        store.mkdir()
        with LocalServer(store, memory=Neo4jMemory("1g", "2g"), writable=True,
                         work_parent=work, transaction_timeout_s=timeout) as server:
            with neo4j.GraphDatabase.driver(server.uri, auth=None) as driver, driver.session() as session:
                session.run("CREATE CONSTRAINT vertex_id FOR (v:Vertex) REQUIRE v.id IS UNIQUE").consume()
                batch = 2000
                with (work / "nodes.csv").open() as source:
                    reader = csv.reader(source)
                    next(reader)
                    while ids := list(islice(reader, batch)):
                        session.run("UNWIND $ids AS id CREATE (:Vertex {id:id})", ids=[int(row[0]) for row in ids]).consume()
                with (work / "edges.csv").open() as source:
                    reader = csv.reader(source)
                    next(reader)
                    while pairs := list(islice(reader, batch)):
                        session.run("UNWIND $pairs AS p MATCH (a:Vertex {id:p[0]}), (b:Vertex {id:p[1]}) CREATE (a)-[:Edge]->(b)",
                                    pairs=[[int(a), int(b)] for a, b in pairs]).consume()
                session.run("CALL db.prepareForReplanning()").consume()
                query = f"MATCH (s:Vertex {{id: {root_id}}})-[:Edge*1..{depth}]->(t:Vertex) RETURN count(DISTINCT t) AS reached"
                if symmetric:
                    query = query.replace(" RETURN", " WHERE t <> s RETURN")
                plan = session.run("EXPLAIN " + query).consume().plan
                (work / "plan.txt").write_text(json.dumps(plan, indent=2))
                version = session.run("CALL dbms.components() YIELD versions, edition RETURN versions[0], edition").single()
                internal_root = session.run("MATCH (s:Vertex {id:$root}) RETURN id(s) AS internal_id", root=root_id).single()[0]

                def execute():
                    result = session.run(neo4j.Query(query, timeout=timeout))
                    rows = list(result)
                    summary = result.consume()
                    return int(rows[0][0]), summary.result_available_after + summary.result_consumed_after

                pids = [os.getpid()] + descendants(server.process.pid)
                yield execute, lambda threads: None, pids, {
                    "version": list(version), "query": query, "runtime": "slotted", "pids": pids,
                    "root_id": root_id, "root_internal_id": internal_root,
                    "heap_bytes": 1 << 30, "pagecache_bytes": 2 << 30, "store": "tmpfs"}
                for index in range(1, neo4j_profiles + 1):
                    metrics = dict(index=index, query=query, expected=expected)
                    before = snapshot(pids)
                    start = time.perf_counter()
                    try:
                        result = session.run(neo4j.Query("PROFILE " + query, timeout=timeout))
                        records = list(result)
                        summary = result.consume()
                        value = int(records[0][0])
                        metrics.update(status="OK" if value == expected else "MISMATCH", reached=value,
                                       sha256=digest(value), result_available_after_ms=summary.result_available_after,
                                       result_consumed_after_ms=summary.result_consumed_after)
                        profile = summary.profile
                        (work / f"profile-{index}.json").write_text(json.dumps(profile, indent=2))
                        (work / f"profile-{index}.txt").write_text(profile.get("args", {}).get("string-representation", ""))
                    except Exception as exc:
                        metrics.update(status=failure(exc), error=str(exc))
                    metrics["profile_wall_s"] = time.perf_counter() - start
                    after = snapshot(pids)
                    for key in ("cpu_s", "read_bytes", "major_faults", "pswpin", "pswpout"):
                        metrics[key] = after[key] - before[key]
                    metrics["rss_bytes"] = after["rss_bytes"]
                    (work / f"profile-{index}-metrics.json").write_text(json.dumps(metrics, indent=2))
                    print(f"PROFILE {index}: {metrics['status']} {metrics['profile_wall_s']:.4f}s", flush=True)
                    if metrics["status"] != "OK":
                        break


FIELDS = ["engine", "shape", "nodes", "edges", "base_nodes", "fanout", "depth", "max_frontier", "reachable_nodes", "cycle_nodes", "expected_reached", "symmetric", "threads", "repetition",
          "status", "wall_s", "cpu_s", "cpu_per_wall", "native_ms", "read_bytes", "major_faults",
          "pswpin", "pswpout", "rss_bytes", "reached", "sha256", "error"]


def failure(exc):
    if isinstance(exc, AssertionError):
        return "MISMATCH"
    msg = str(exc).lower()
    if "timeout" in msg or "timed out" in msg or "interrupted" in msg:
        return "TIMEOUT"
    if isinstance(exc, MemoryError) or "outofmemory" in msg or "out of memory" in msg or "buffer manager" in msg:
        return "OOM"
    return "ERROR"


def worker(args):
    work = args.work
    (args.output / "memory-before.json").write_text(json.dumps(memory_status(), indent=2))
    n, edge_count, depth, frontier, edges, reachable_nodes, cycle_nodes = case_graph(args.nodes[0], args.shapes[0], args.fanouts[0], args.disconnected_cycle, args.target_nodes, args.symmetric)
    expected = reachable_nodes - 1
    root_id = write_inputs(args, n, edges)
    if args.shapes[0] == "grid":
        manifest_path = args.output / "input.json"
        manifest = json.loads(manifest_path.read_text())
        columns = math.isqrt(args.nodes[0] - 1) + 1
        skeleton_edges = len(grid(args.nodes[0])[0])
        minimum, remainder = divmod(reachable_nodes - args.nodes[0], skeleton_edges)
        manifest.update(grid_columns=columns, grid_rows=math.ceil(args.nodes[0] / columns),
                        skeleton_nodes=args.nodes[0], skeleton_edges=skeleton_edges,
                        fanout_min=minimum, fanout_max=minimum + bool(remainder),
                        target_nodes=args.target_nodes, reachable_depth=depth, max_frontier=frontier)
        manifest_path.write_text(json.dumps(manifest, indent=2))
    base = dict(engine=args.engines[0], shape=args.shapes[0], nodes=n, edges=edge_count,
                base_nodes=args.nodes[0], fanout=args.fanouts[0],
                depth=depth, max_frontier=frontier, reachable_nodes=reachable_nodes, cycle_nodes=cycle_nodes, expected_reached=expected, symmetric=args.symmetric)
    path = args.output / "time.csv"
    threads = args.threads if args.engines[0].startswith("lbug") or args.engines[0] == "duckdb" else [1]
    with path.open("w", buffering=1) as out:
        writer = csv.DictWriter(out, FIELDS)
        writer.writeheader()
        try:
            with engine(args.engines[0], work, n, depth, args.timeout, args.neo4j_profiles, root_id, args.duckdb_profiles, expected, args.symmetric, args.duckdb_memory_gib) as (execute, configure, pids, meta):
                meta.update(symmetric=args.symmetric, excludes_root=True)
                (args.output / "engine.json").write_text(json.dumps(meta, indent=2))
                active = set(threads)
                for t in threads:
                    configure(t)
                    for warmup in range(args.warmup):
                        try:
                            value, native = execute()
                            if value != expected:
                                raise AssertionError(f"warmup expected {expected}, got {value}")
                            if warmup == args.warmup - 1:
                                print(f"warmup complete: {base['engine']} {base['shape']} n={n} threads={t} native_ms={native}", flush=True)
                        except Exception as exc:
                            writer.writerow(dict(base, threads=t, repetition=0, status=failure(exc), error=str(exc)))
                            print(f"warmup failed: threads={t} {failure(exc)} {exc}", flush=True)
                            active.discard(t)
                            break
                if args.profile_only:
                    return
                rng = random.Random(args.seed)
                for rep in range(1, args.repeat + 1):
                    order = sorted(active)
                    rng.shuffle(order)
                    for t in order:
                        configure(t)
                        row = dict(base, threads=t, repetition=rep)
                        before = snapshot(pids)
                        start = time.perf_counter()
                        try:
                            value, native = execute()
                            row.update(status="OK" if value == expected else "MISMATCH", reached=value,
                                       sha256=digest(value), native_ms=native)
                        except Exception as exc:
                            row.update(status=failure(exc), error=str(exc))
                        row["wall_s"] = time.perf_counter() - start
                        after = snapshot(pids)
                        for key in ("cpu_s", "read_bytes", "major_faults", "pswpin", "pswpout"):
                            row[key] = after[key] - before[key]
                        row["rss_bytes"] = after["rss_bytes"]
                        row["cpu_per_wall"] = row["cpu_s"] / row["wall_s"]
                        writer.writerow(row)
                        print(f"{base['engine']} {base['shape']} n={n} threads={t} rep={rep}: {row['status']} {row['wall_s']:.4f}s", flush=True)
                        if row["status"] != "OK":
                            active.discard(t)
        except Exception as exc:
            writer.writerow(dict(base, status=failure(exc), error=str(exc)))
        finally:
            plan = work / "plan.txt"
            if plan.exists():
                (args.output / "plan.txt").write_text(plan.read_text())
            for profile in work.glob("profile-*"):
                (args.output / profile.name).write_text(profile.read_text())
            (args.output / "memory-after.json").write_text(json.dumps(memory_status(), indent=2))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--nodes", type=int, nargs="+", default=[16383, 65535])
    parser.add_argument("--fanouts", type=int, nargs="+", default=[0])
    parser.add_argument("--shapes", nargs="+", choices=["chain", "binary", "stretched", "grid"], default=["chain", "binary", "stretched"])
    parser.add_argument("--target-nodes", type=int)
    parser.add_argument("--engines", nargs="+", choices=["lbug", "lbug_shortest", "lbug_shortest_sparse", "neo4j", "duckdb"], default=["lbug", "neo4j"])
    parser.add_argument("--threads", type=int, nargs="+", default=[1, 2, 4, 6])
    parser.add_argument("--warmup", type=int, default=10)
    parser.add_argument("--repeat", type=int, default=15)
    parser.add_argument("--timeout", type=float, default=15)
    parser.add_argument("--block-timeout", type=float, default=300)
    parser.add_argument("--seed", type=int, default=20261023)
    parser.add_argument("--work", type=Path)
    parser.add_argument("--neo4j-profiles", type=int, default=0)
    parser.add_argument("--duckdb-profiles", type=int, default=0)
    parser.add_argument("--duckdb-memory-gib", type=int, default=2)
    parser.add_argument("--profile-only", action="store_true")
    parser.add_argument("--ingest-order", choices=["ordered", "random"], default="ordered")
    parser.add_argument("--ingest-seed", type=int, default=20261023)
    parser.add_argument("--random-ids", action="store_true")
    parser.add_argument("--disconnected-cycle", action="store_true")
    parser.add_argument("--symmetric", action="store_true")
    args = parser.parse_args()
    if args.neo4j_profiles < 0 or (args.profile_only and (args.engines != ["neo4j"] or args.neo4j_profiles < 1)):
        parser.error("profile-only requires --engines neo4j and --neo4j-profiles >= 1")
    if args.duckdb_memory_gib < 1:
        parser.error("duckdb-memory-gib must be positive")
    if args.duckdb_profiles < 0:
        parser.error("duckdb-profiles must be nonnegative")
    if args.target_nodes is not None and (args.shapes != ["grid"] or min(args.fanouts) < 1):
        parser.error("target-nodes requires --shapes grid and positive fanout")
    if min(args.nodes) < 2 or min(args.fanouts) < 0 or min(args.threads) < 1 or args.warmup < 1 or args.repeat < 1 or args.timeout <= 0:
        parser.error("nodes >= 2, threads/warmup/repeat >= 1 and timeout > 0 required")
    cpus = core_cpus()
    if max(args.threads) > len(cpus):
        parser.error(f"only {len(cpus)} physical cores available")
    os.sched_setaffinity(0, cpus)
    args.output.mkdir(parents=True, exist_ok=True)
    if args.work:
        worker(args)
        return
    if list(args.output.iterdir()):
        parser.error("output must be empty")
    meta = dict(command=sys.argv, platform=platform.platform(), cpus=cpus,
                python=sys.version, timestamp=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                meminfo=Path("/proc/meminfo").read_text(), cpuinfo=Path("/proc/cpuinfo").read_text())
    (args.output / "environment.json").write_text(json.dumps(meta, indent=2))
    with tempfile.TemporaryDirectory(prefix="dbg-traversal-", dir="/dev/shm") as tmp:
        for n, fanout in ((n, k) for n in args.nodes for k in args.fanouts):
            for shape in args.shapes:
                for name in args.engines:
                    label = f"{name}-{shape}-{n}" + (f"-k{fanout}" if fanout else "")
                    if args.target_nodes is not None:
                        label += f"-n{args.target_nodes}"
                    if args.symmetric:
                        label += "-sym"
                    work = Path(tmp) / label
                    work.mkdir()
                    output = args.output / label
                    actual_n, edge_count, depth, frontier, _, reachable_nodes, cycle_nodes = case_graph(n, shape, fanout, args.disconnected_cycle, args.target_nodes, args.symmetric)
                    failure_base = dict(engine=name, shape=shape, nodes=actual_n, edges=edge_count,
                                        base_nodes=n, fanout=fanout, depth=depth, max_frontier=frontier,
                                        reachable_nodes=reachable_nodes, cycle_nodes=cycle_nodes, expected_reached=reachable_nodes - 1, symmetric=args.symmetric)
                    command = [sys.executable, str(Path(__file__).resolve()), "--work", str(work), "--output", str(output),
                               "--nodes", str(n), "--fanouts", str(fanout), "--shapes", shape, "--engines", name, "--threads", *map(str, args.threads),
                               "--repeat", str(args.repeat), "--warmup", str(args.warmup), "--timeout", str(args.timeout), "--seed", str(args.seed)]
                    command.extend(["--neo4j-profiles", str(args.neo4j_profiles)])
                    command.extend(["--duckdb-profiles", str(args.duckdb_profiles)])
                    command.extend(["--duckdb-memory-gib", str(args.duckdb_memory_gib)])
                    command.extend(["--ingest-order", args.ingest_order, "--ingest-seed", str(args.ingest_seed)])
                    if args.target_nodes is not None:
                        command.extend(["--target-nodes", str(args.target_nodes)])
                    if args.random_ids:
                        command.append("--random-ids")
                    if args.disconnected_cycle:
                        command.append("--disconnected-cycle")
                    if args.symmetric:
                        command.append("--symmetric")
                    if args.profile_only:
                        command.append("--profile-only")
                    with (args.output / f"{label}.log").open("w") as log:
                        process = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
                        try:
                            code = process.wait(timeout=args.block_timeout)
                            print(f"{label}: exit {code}", flush=True)
                            if code:
                                output.mkdir(exist_ok=True)
                                with (output / "time.csv").open("a") as out:
                                    writer = csv.DictWriter(out, FIELDS)
                                    if out.tell() == 0:
                                        writer.writeheader()
                                    writer.writerow(dict(failure_base, status="ERROR", error=f"worker exit {code}; see {label}.log"))
                        except (subprocess.TimeoutExpired, KeyboardInterrupt) as exc:
                            pids = descendants(process.pid)
                            for pid in reversed(pids):
                                try:
                                    os.kill(pid, signal.SIGKILL)
                                except ProcessLookupError:
                                    pass
                            process.wait()
                            output.mkdir(exist_ok=True)
                            with (output / "time.csv").open("a") as out:
                                writer = csv.DictWriter(out, FIELDS)
                                if out.tell() == 0:
                                    writer.writeheader()
                                writer.writerow(dict(failure_base, status="TIMEOUT" if isinstance(exc, subprocess.TimeoutExpired) else "INTERRUPTED", error=str(exc)))
                            print(f"{label}: watchdog/interruption", flush=True)
                            if isinstance(exc, KeyboardInterrupt):
                                raise
                    shutil.rmtree(work)
    with (args.output / "time.csv").open("w") as out:
        writer = csv.DictWriter(out, FIELDS)
        writer.writeheader()
        for path in sorted(args.output.glob("*/time.csv")):
            with path.open() as source:
                writer.writerows(csv.DictReader(source))


if __name__ == "__main__":
    main()
