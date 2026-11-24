"""Loads one .nt into a fresh Virtuoso db in the scratch dir; prints load time and peak RSS of virtuoso-t."""
import sys, time, threading, subprocess, shutil
from pathlib import Path
sys.path.insert(0, "/Users/rmorvan/research/de-bruijn-graphs-benchmark/code")
from utils.virtuoso_server import VirtuosoServer, memory_for

nt = Path(sys.argv[1]).resolve()
buffers_mb = int(sys.argv[2])
work = nt.parent / f"w_{nt.stem}"
shutil.rmtree(work, ignore_errors=True)
work.mkdir()
data = work / "db"; data.mkdir()
mem = memory_for(buffers_mb * 8000 // 2**20 * 100 // 66 + 1)  # buffers ~ buffers_mb
srv = VirtuosoServer(data, memory=mem, dirs_allowed=(nt.parent,), work_parent=work)
peak = [0]; stop = [False]
def poll():
    while not stop[0]:
        if srv.process is not None:
            out = subprocess.run(["ps", "-o", "rss=", "-p", str(srv.process.pid)], capture_output=True, text=True).stdout.strip()
            if out: peak[0] = max(peak[0], int(out))
        time.sleep(0.2)
with srv:
    th = threading.Thread(target=poll); th.start()
    t0 = time.monotonic()
    r = srv.query(f"ld_dir('{nt.parent}', '{nt.name}', 'http://dbgbench/graph');\nrdf_loader_run();\ncheckpoint;\n", timeout_s=900)
    t1 = time.monotonic()
    cnt = srv.query("sparql select count(*) from <http://dbgbench/graph> where {?s ?p ?o};").stdout.strip()
    join = srv.query("sparql select count(*) where { ?u a <http://dbgbench/Unitig> . ?u <http://dbgbench/colour> ?r . ?r <http://dbgbench/colour> ?c };").stdout.strip()
    err = srv.query("select ll_error from DB.DBA.LOAD_LIST where ll_error is not null;").stdout.strip()
    stop[0] = True; th.join()
print(f"{nt.name}: buffers={mem.buffers} load={t1-t0:.1f}s rc={r.returncode} triples={cnt} join={join} err={err!r} peakRSS={peak[0]//1024}MB")
shutil.rmtree(work, ignore_errors=True)
