import query_specs
from utils.run_state import QUERIESDIR, DBS_DIR


def discover_virtuoso_dbs() -> list[str]:
    """The names of all virtuoso dbs."""
    virtuoso_dbs_dir = DBS_DIR / "virtuoso_dbs"
    dirs = sorted(virtuoso_dbs_dir.glob("*"))
    return dirs

if __name__ == '__main__':
    dbs = discover_virtuoso_dbs()
    print(dbs)

    all_queries = query_specs.discover_queries()
    virtuoso_queries = list(filter(lambda x: x.qtype == "virtuoso.sparql", all_queries))
    print(virtuoso_queries)