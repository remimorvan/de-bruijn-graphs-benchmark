"""
Builds <db_name>_signed_data.graphdb, the signed data graph of the vizitig
graph <db_name>.db (utils/signed_export.py), next to it, or at <output_path>
if given. export_all.sh then moves it into dbs/, where the .py queries read it
(utils/graph_backend.py).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from utils.engines import SIGNED_DATA_GRAPH_SUFFIX
from utils.signed_export import export_signed

from vizitig.env_var import VIZITIG_DIR  # type: ignore[import-untyped]

if len(sys.argv) not in (2, 3):
    raise SyntaxError(f"Usage: python3 {sys.argv[0]} <database_name> [<output_path>]")
db_name = sys.argv[1]
data_dir = VIZITIG_DIR / "data"
output_path = Path(sys.argv[2]) if len(sys.argv) == 3 else data_dir / f"{db_name}{SIGNED_DATA_GRAPH_SUFFIX}"
export_signed(data_dir / f"{db_name}.db", output_path)
