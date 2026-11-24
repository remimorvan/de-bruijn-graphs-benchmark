"""The queries of queries/: their .params files, the query files of each
class and the engines each one runs on, and the parameter values each graph
runs them with."""

import itertools
import re
from dataclasses import dataclass
from pathlib import Path

from utils.console import yellow
from utils.engines import (CYPHER_ENGINES, DUCKDB_VERSION_SUFFIX, DUCKPGQ_ENGINE, ENGINE_SUFFIX, PY_ENGINES,
                           SOUFFLE_ENGINES, SQL_ENGINES, RDF_VIRTUOSO_ENGINE, RDF_QLEVER_ENGINE)
from utils.run_state import CODE_DIR as HERE, QUERIESDIR


# --- .params parsing -------------------------------------------------------

# the placeholder bounding a class's recursions (see .agents/queries.md)
MAXDEPTH_PLACEHOLDER = ":MAXDEPTH"
# the comment line `# <group> NAME` starting a group of rows, and the names it allows
GROUP_MARKER = "<group>"
GROUP_NAME = re.compile(r"[a-z0-9_]+")
# the comment line `# <not_expressible> ENGINE ...` naming the engines whose language cannot express the class
NOT_EXPRESSIBLE_MARKER = "<not_expressible>"
# the comment line `# <symmetric> :A :B`: each row also runs with the values of :A and :B swapped
SYMMETRIC_MARKER = "<symmetric>"
# the comment line `# <qlever_view> NAME FILE`: a materialized view the qlever queries of the
# class need, named NAME, defined by the SPARQL SELECT in FILE (next to the class's files);
# the benchmark writes it before each timed query and deletes it after
QLEVER_VIEW_MARKER = "<qlever_view>"


def read_header_tokens(params_path: Path, marker: str) -> list[str] | None:
    """Tokens after `marker` on the comment line where it's the *first*
    token -- so prose elsewhere mentioning the marker isn't mistaken for the
    declaration. None if no such line exists."""
    for line in params_path.read_text().splitlines():
        if not line.startswith("#"):
            continue
        tokens = line[1:].split()
        if tokens and tokens[0] == marker:
            return tokens[1:]
    return None


def read_placeholders(params_path: Path) -> list[str]:
    """Header comment line containing <dbname> names the placeholders, in
    order. A class with no parameters simply omits this line."""
    return read_header_tokens(params_path, "<dbname>") or []


def read_output_types(params_path: Path) -> list[str]:
    """The <output> line's declared column types (e.g. "node:int dist:int"),
    used to sort numerically where declared int. Mandatory: raises if
    missing/malformed, so a misconfigured class fails fast."""
    tokens = read_header_tokens(params_path, "<output>")
    if tokens is None:
        raise ValueError(f"{params_path}: missing required '# <output> name:type ...' line")
    types = []
    for tok in tokens:
        _, _, t = tok.partition(":")
        if t not in ("int", "str"):
            raise ValueError(f"{params_path}: invalid output type '{tok}' (want name:int or name:str)")
        types.append(t)
    return types


def split_outside_quotes(s: str, delim: str | None = None) -> list[str]:
    """Split s on delim (or whitespace if delim is None), ignoring delimiters
    inside single quotes ('...')."""
    parts = []
    current = []
    in_quote = False
    for ch in s:
        if ch == "'":
            in_quote = not in_quote
            current.append(ch)
        elif not in_quote and (ch.isspace() if delim is None else ch == delim):
            if delim is None:
                if current:
                    parts.append("".join(current))
                    current = []
            else:
                parts.append("".join(current))
                current = []
        else:
            current.append(ch)
    if current or delim is not None:
        parts.append("".join(current))
    return parts


def group_marker(params_path: Path, line: str) -> str | None:
    """The group a `# <group> NAME` line starts; None for any other line."""
    stripped = line.lstrip()
    if not stripped.startswith("#"):
        return None
    tokens = stripped[1:].split()
    if not tokens or tokens[0] != GROUP_MARKER:
        return None
    if len(tokens) != 2 or not GROUP_NAME.fullmatch(tokens[1]):
        raise ValueError(f"{params_path}: '{line.strip()}': a group has one name, of a-z, 0-9 and _")
    return tokens[1]


def read_grouped_rows(params_path: Path) -> list[tuple[str, list[str]]]:
    """Whitespace-separated fields of every data row -- the lines that are
    neither blank nor a comment -- with its group ("" before the first
    `<group>` line). The one place a row is split into fields, so that every
    reader agrees on which rows exist, what they name and their group."""
    rows: list[tuple[str, list[str]]] = []
    group = ""
    for line in params_path.read_text().splitlines():
        marker = group_marker(params_path, line)
        if marker is not None:
            group = marker
        elif line.strip() and not line.lstrip().startswith("#"):
            rows.append((group, split_outside_quotes(line)))
    return rows


def read_data_rows(params_path: Path) -> list[list[str]]:
    """The fields of every data row (see read_grouped_rows)."""
    return [fields for _, fields in read_grouped_rows(params_path)]


def read_groups(params_path: Path) -> set[str]:
    """The groups the `<group>` lines name."""
    return {group for line in params_path.read_text().splitlines()
            if (group := group_marker(params_path, line)) is not None}


def seq_expand(start: str, step: str, stop: str) -> list[str]:
    """Inclusive-both-ends integer range, mirroring `seq FIRST INCREMENT LAST`;
    raises ValueError unless it is a non-empty integer range."""
    try:
        first, inc, last = int(start), int(step), int(stop)
    except ValueError:
        raise ValueError("not an integer range") from None
    if inc == 0:
        raise ValueError("a range with step 0")
    vals = [str(v) for v in range(first, last + (1 if inc > 0 else -1), inc)]
    if not vals:
        raise ValueError("an empty range")
    return vals


def expand_field(field: str) -> list[str]:
    """A field is a comma-separated union of single values and/or "start:stop:step"
    ranges. Colons or commas inside single quotes ('...') are treated as literal text
    rather than range or union delimiters. Returns the expanded values, deduped
    preserving first-seen order."""
    out = []
    for item in split_outside_quotes(field, ","):
        parts = split_outside_quotes(item, ":")
        if len(parts) > 1:
            start, stop = parts[0], parts[1]
            step = parts[2] if len(parts) > 2 else "1"
            try:
                out.extend(seq_expand(start, step, stop))
            except ValueError as exc:
                raise ValueError(f"'{item}': {exc}") from None
        else:
            out.append(item)
    return list(dict.fromkeys(out))


# --- query discovery --------------------------------------------------------

@dataclass
class QuerySpec:
    path: Path
    queryclass: str
    queryname: str
    qtype: str  # 'sql' | 'cypher' | 'py' | 'virtuoso.sparql' | 'qlever.sparql' | 'dl'
    params: Path  # one shared file per class: <queryclass>/<queryclass>.params
    engines: tuple[str, ...]  # <q>.<ENGINE_SUFFIX>.sql / .cypher: those engines only
    specific: bool  # whether the file names its engine, overriding <q>.sql / <q>.cypher there
    view_name: str | None = None  # the class's <qlever_view> name, for qlever.sparql queries
    view_file: Path | None = None  # the <qlever_view> file holding the view's defining SELECT


def classify(path: Path) -> QuerySpec:
    name = path.name
    # .sql.sh generators, disabled: a script printing the SQL to run on both
    # SQL engines, given the parameter values as arguments.
    # if name.endswith(".sql.sh"):
    #     base, qtype = path.with_name(name[: -len(".sql.sh")]), "generator"
    # elif name.endswith(".py"):
    if name.endswith(".py"):
        base, qtype = path.with_name(name[: -len(".py")]), "py"
    elif name.endswith(".cypher"):
        base, qtype = path.with_name(name[: -len(".cypher")]), "cypher"
    elif name.endswith("virtuoso.sparql"):
        base, qtype = path.with_name(name[: -len(".virtuoso.sparql")]), "virtuoso.sparql"
    elif name.endswith(".qlever.sparql"):
        base, qtype = path.with_name(name[: -len(".qlever.sparql")]), "qlever.sparql"
    elif name.endswith(".sql"):
        base, qtype = path.with_name(name[: -len(".sql")]), "sql"
    elif name.endswith(".dl"):
        base, qtype = path.with_name(name[: -len(".dl")]), "dl"
    else:
        raise ValueError("Unknown query type for file '%s'" % name)
    language_engines = {"sql": (*SQL_ENGINES, DUCKPGQ_ENGINE), "cypher": CYPHER_ENGINES,
                        "virtuoso.sparql": RDF_VIRTUOSO_ENGINE,
                        "qlever.sparql": RDF_QLEVER_ENGINE, "dl": SOUFFLE_ENGINES}.get(qtype, tuple(PY_ENGINES))
    engines, specific = language_engines, False
    for engine in language_engines:
        suffix = ENGINE_SUFFIX.get(engine)
        if suffix is not None and base.name.endswith(suffix):
            base, specific = base.with_name(base.name[: -len(suffix)]), True
            engines = tuple(e for e in language_engines if ENGINE_SUFFIX.get(e) == suffix)
            break
    if not specific:
        engines = tuple(e for e in engines if e != DUCKPGQ_ENGINE)
    if set(engines) == set(DUCKDB_VERSION_SUFFIX.values()):
        version = next((v for v in DUCKDB_VERSION_SUFFIX if base.name.endswith(v)), None)
        if version is not None:
            base, engines = base.with_name(base.name[: -len(version)]), (DUCKDB_VERSION_SUFFIX[version],)
    queryclass = path.parent.name
    params = path.parent / f"{queryclass}.params"
    view_name = view_file = None
    if qtype == "qlever.sparql":
        tokens = read_header_tokens(params, QLEVER_VIEW_MARKER)
        if tokens is not None:
            if len(tokens) != 2:
                raise ValueError(f"{params}: '# {QLEVER_VIEW_MARKER} ...' takes the view's name and its "
                                 f"file, got: {' '.join(tokens)}")
            view_name, fname = tokens
            view_file = path.parent / fname
            if not view_file.is_file():
                raise ValueError(f"{params}: {QLEVER_VIEW_MARKER} names missing file {view_file}")
    return QuerySpec(
        path=path,
        queryclass=queryclass,
        queryname=base.name,
        qtype=qtype,
        params=params,
        engines=engines,
        specific=specific,
        view_name=view_name,
        view_file=view_file,
    )


def discover_queries() -> list[QuerySpec]:
    files = (
        sorted(QUERIESDIR.glob("*/*.sql"))
        # + sorted(QUERIESDIR.glob("*/*.sql.sh"))  # .sql.sh generators, disabled
        + sorted(QUERIESDIR.glob("*/*.cypher"))
        + sorted(QUERIESDIR.glob("*/*.py"))
        + sorted(QUERIESDIR.glob("*/*.virtuoso.sparql"))
        + sorted(QUERIESDIR.glob("*/*.qlever.sparql"))
        + sorted(QUERIESDIR.glob("*/*.dl"))
    )
    specs = [classify(p) for p in files if not p.parent.name.startswith("_")]
    overridden = {(s.queryclass, s.queryname, s.qtype, e) for s in specs if s.specific for e in s.engines}
    kept = []
    for spec in specs:
        if not spec.specific:
            spec.engines = tuple(e for e in spec.engines
                                 if (spec.queryclass, spec.queryname, spec.qtype, e) not in overridden)
        if spec.engines:
            kept.append(spec)
        else:
            print(yellow(f"! {spec.path.relative_to(HERE)} never runs: each of its engines has its own file"))
    files_of: dict[tuple[str, str, str], Path] = {}
    for spec in kept:
        for engine in spec.engines:
            other = files_of.setdefault((spec.queryclass, spec.queryname, engine), spec.path)
            if other != spec.path:
                raise ValueError(f"{other.relative_to(HERE)} and {spec.path.relative_to(HERE)} are both "
                                 f"query {spec.queryname} on {engine}")
    return kept


def read_symmetric(params_path: Path, placeholders: list[str]) -> tuple[int, int] | None:
    """The positions of the two placeholders the `<symmetric>` line names; None without one."""
    tokens = read_header_tokens(params_path, SYMMETRIC_MARKER)
    if tokens is None:
        return None
    if len(tokens) != 2 or tokens[0] == tokens[1] or not set(tokens) <= set(placeholders):
        raise ValueError(f"{params_path}: '# {SYMMETRIC_MARKER} {' '.join(tokens)}': "
                         f"two distinct placeholders of the <dbname> line")
    return placeholders.index(tokens[0]), placeholders.index(tokens[1])


def combo_swaps(params_path: Path, placeholders: list[str], dbname: str) -> dict[tuple[str, ...], tuple[str, ...]]:
    """Each tuple the `<symmetric>` line adds for this graph -> the row's tuple it swaps;
    a swap that is already a row's tuple, or another swap, is not added."""
    return _swaps(params_path, placeholders, _row_combo_groups(params_path, placeholders, dbname))


def _swaps(params_path: Path, placeholders: list[str],
           originals: dict[tuple[str, ...], str]) -> dict[tuple[str, ...], tuple[str, ...]]:
    """combo_swaps, given the rows' tuples."""
    positions = read_symmetric(params_path, placeholders)
    if positions is None:
        return {}
    i, j = positions
    swaps: dict[tuple[str, ...], tuple[str, ...]] = {}
    for combo in originals:
        swapped = list(combo)
        swapped[i], swapped[j] = combo[j], combo[i]
        if tuple(swapped) not in originals:
            swaps.setdefault(tuple(swapped), combo)
    return swaps


def combo_groups(params_path: Path, placeholders: list[str], dbname: str) -> dict[tuple[str, ...], str]:
    """The parameter-value tuples every query file in this class should run
    with for this graph, each with its row's group -- a single empty tuple,
    in no group, if the class takes no parameters, else every matching row's
    expanded (ranges/unions) Cartesian product, deduped (a shared file could
    have overlapping rows), and their swaps (combo_swaps), in the group of the
    tuple they swap. Raises ValueError if rows of two groups give one tuple."""
    if not placeholders:
        return {(): ""}
    groups = _row_combo_groups(params_path, placeholders, dbname)
    for swapped, combo in _swaps(params_path, placeholders, groups).items():
        groups[swapped] = groups[combo]
    return groups


def _row_combo_groups(params_path: Path, placeholders: list[str], dbname: str) -> dict[tuple[str, ...], str]:
    """combo_groups without the swaps."""
    groups: dict[tuple[str, ...], str] = {}
    for group, fields in read_grouped_rows(params_path):
        if fields[0] != dbname or len(fields) != len(placeholders) + 1:
            continue
        try:
            values = [expand_field(f) for f in fields[1:]]
        except ValueError as exc:
            raise ValueError(f"{params_path}: {dbname}: {exc}") from None
        for combo in itertools.product(*values):
            if groups.setdefault(combo, group) != group:
                raise ValueError(f"{params_path}: {dbname} [{','.join(combo)}] is in two groups, "
                                 f"'{groups[combo]}' and '{group}'")
    return groups


def maxdepth_value(placeholders: list[str], combo: tuple[str, ...]) -> str | None:
    """The combo's `:MAXDEPTH` value; None if its class has no such placeholder."""
    if MAXDEPTH_PLACEHOLDER not in placeholders:
        return None
    return combo[placeholders.index(MAXDEPTH_PLACEHOLDER)]


def to_int_safe(field: str) -> tuple[int, int | str]:
    """(0, int) if parseable, else (1, field) -- an unparseable value sorts
    after every valid int instead of raising."""
    try:
        return (0, int(field))
    except ValueError:
        return (1, field)


def combo_dirname(combo: tuple[str, ...]) -> str:
    """The directory naming one parameter instance."""
    return ",".join(combo).replace("/", "_")
