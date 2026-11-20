import json, sys, urllib.request, urllib.parse, hashlib, time
port, token = sys.argv[1], sys.argv[2]
base = f"http://127.0.0.1:{port}/"
def req(params, accept):
    data = urllib.parse.urlencode(params).encode()
    r = urllib.request.Request(base, data=data, headers={"Accept": accept, "Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(r, timeout=300) as resp: return resp.read()
    except urllib.error.HTTPError as e: return e.read()
def maxrows(n):
    best = (n.get("result_rows") or 0, n.get("description","")[:70])
    for c in n.get("children", []): best = max(best, maxrows(c))
    return best
for f in sys.argv[3:]:
    q = open(f).read()
    urllib.request.urlopen(base + f"?cmd=clear-cache-complete&access-token={token}").read()
    t = time.time(); csv = req({"query": q, "timeout": "200s"}, "text/csv"); dt = time.time() - t
    rows = csv.decode().strip().split("\n")[1:]
    urllib.request.urlopen(base + f"?cmd=clear-cache-complete&access-token={token}").read()
    j = json.loads(req({"query": q, "timeout": "200s"}, "application/qlever-results+json"))
    ri = j.get("runtimeInformation", {})
    print(f.split("/")[-1], f"{dt:.2f}s", len(rows), hashlib.sha1("\n".join(sorted(rows)).encode()).hexdigest()[:10], "max-rows-node:", maxrows(ri), j.get("exception","")[:200])
