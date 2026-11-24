import json, sys, urllib.request, urllib.parse
port, token = sys.argv[1], sys.argv[2]
base = f"http://127.0.0.1:{port}/"
for f in sys.argv[3:]:
    urllib.request.urlopen(base + f"?cmd=clear-cache-complete&access-token={token}").read()
    data = urllib.parse.urlencode({"query": open(f).read()}).encode()
    r = urllib.request.Request(base, data=data, headers={"Accept": "application/qlever-results+json", "Authorization": f"Bearer {token}"})
    j = json.loads(urllib.request.urlopen(r).read())
    ri = j["runtimeInformation"]
    q = ri.get("query_execution_tree", ri)
    def walk(n, d=0):
        print("  "*d + f"{n.get('description','')[:90]} | rows={n.get('result_rows')}")
        for c in n.get("children", []): walk(c, d+1)
    print("==", f.split("/")[-1], list(ri.keys())); walk(q)
