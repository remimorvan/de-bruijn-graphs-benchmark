import runpy, sys, resource
q = "/Users/rmorvan/research/de-bruijn-graphs-benchmark/code/queries/reachability_between_annotations/reachability_between_annotations.py"
sys.argv = [q] + sys.argv[1:]
g = runpy.run_path(q, run_name="__main__")
print("unitig cache:", g["unitig"].cache_info().currsize, "maxrss MB:", resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 2**20)
