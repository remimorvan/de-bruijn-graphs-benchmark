import sys, time
from neo4j import GraphDatabase
uri = sys.argv[1]
L, R, B = sys.argv[2:5]
orig = open(sys.argv[5]).read().replace(':LEFT', f"'{L}'").replace(':RIGHT', f"'{R}'").replace(':BLOCK', f"'{B}'")
proj_only = orig[:orig.index('OPTIONAL CALL gds.shortestPath')] + "CALL gds.graph.drop('reachability_between_annotations') YIELD graphName RETURN projection.relationshipCount AS rels, projection.projectMillis AS ms"
filt_free = """MATCH (state:States) WITH max(state.id) + 1 AS source
MATCH (a:States)-[e:To]->(n:States)
WITH gds.graph.project('u', a.id, n.id, {relationshipProperties: {weight: e.weight}}) AS p
CALL gds.graph.drop('u') YIELD graphName RETURN p.relationshipCount AS rels"""
native = """CALL gds.graph.project('nat', 'States', {To: {properties: 'weight'}}) YIELD relationshipCount, projectMillis
CALL gds.graph.drop('nat') YIELD graphName RETURN relationshipCount, projectMillis"""
blocked_count = f"""MATCH (s:States)-[:Of]->(:Unitigs)-[:HasAnnotation]->(b:Annotations) WHERE b.type = '{B}' RETURN count(DISTINCT s) AS blocked_states"""
tests = [("show indexes", "SHOW INDEXES YIELD name, labelsOrTypes, properties, state RETURN name, labelsOrTypes, properties, state"),
         ("blocked count", blocked_count),
         ("orig full", orig), ("projection only (filtered cypher agg)", proj_only),
         ("cypher agg, no filter", filt_free), ("native projection", native), ("orig full again", orig)]
with GraphDatabase.driver(uri) as d:
    for name, q in tests:
        t = time.time()
        try:
            with d.session() as s:
                rows = [r.data() for r in s.run(q)]
        except Exception as e:
            rows = f"ERROR {e}"[:300]
        print(f"{name}: {round(time.time()-t,2)} s -> {str(rows)[:400]}", flush=True)
