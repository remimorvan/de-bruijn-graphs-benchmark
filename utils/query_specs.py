"""The queries of queries/: their .params files, the query files of each
class and the engines each one runs on, and the parameter values each graph
runs them with."""

import itertools
import re
from dataclasses import dataclass
from pathlib import Path

from utils.console import yellow
from utils.engines import (CYPHER_ENGINES, ENGINE_SUFFIX, PY_ENGINES, QUERY_SUFFIX, SQL_ENGINES,
                           RDF_VIRTUOSO_ENGINE, TIGERGRAPH_ENGINES)
from utils.run_state import CODE_DIR as HERE, QUERIESDIR


# --- .params parsing -------------------------------------------------------

# the placeholder bounding a class's recursions (see .agents/queries.md)
MAXDEPTH_PLACEHOLDER = ":MAXDEPTH"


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


# <digest-exclude>, disabled: output columns left out of the cross-engine comparison.
# def read_output_names(params_path: Path) -> list[str]:
#     """Column names from <output> (part before the colon) -- used only to
#     resolve <digest-exclude> references by name."""
#     tokens = read_header_tokens(params_path, "<output>") or []
#     return [tok.partition(":")[0] for tok in tokens]
#
#
# def read_digest_exclude(params_path: Path) -> set[int]:
#     """Column indices named by <digest-exclude> -- columns that may
#     legitimately differ across engines (e.g. one of several equally valid
#     shortest paths) and so are left out of the cross-engine mismatch digest.
#     Empty if the class doesn't declare it."""
#     names = read_output_names(params_path)
#     excluded = read_header_tokens(params_path, "<digest-exclude>") or []
#     indices = set()
#     for name in excluded:
#         if name not in names:
#             raise ValueError(f"{params_path}: <digest-exclude> names unknown output column '{name}'")
#         indices.add(names.index(name))
#     return indices


def read_faster_monotonic(params_path: Path) -> bool:
    """Whether the class opts in to --faster's skip-ahead grouping via a
    "# <faster-monotonic>" header line, asserting its last placeholder is a
    genuine cost knob (larger => at least as expensive). See .agents/queries.md."""
    return read_header_tokens(params_path, "<faster-monotonic>") is not None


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


def read_data_rows(params_path: Path) -> list[list[str]]:
    """Whitespace-separated fields of every data row -- the lines that are
    neither blank nor a comment. The one place a row is split into fields, so
    that every reader agrees on which rows exist and what they name."""
    return [split_outside_quotes(line) for line in params_path.read_text().splitlines()
            if line.strip() and not line.lstrip().startswith("#")]


def read_matching_rows(params_path: Path, dbname: str) -> list[list[str]]:
    """Raw parameter fields (unexpanded) for each row whose first field is dbname."""
    return [fields[1:] for fields in read_data_rows(params_path) if fields[0] == dbname]


def seq_expand(start: str, step: str, stop: str) -> list[str]:
    """Inclusive-both-ends range, mirroring `seq FIRST INCREMENT LAST`."""
    start_f, step_f, stop_f = float(start), float(step), float(stop)
    is_int = all(re.fullmatch(r"[+-]?\d+", s) for s in (start, step, stop))
    if step_f == 0:
        return [start]
    eps = 1e-9
    vals, i = [], 0
    while True:
        v = start_f + i * step_f
        if (step_f > 0 and v > stop_f + eps) or (step_f < 0 and v < stop_f - eps):
            break
        vals.append(v)
        i += 1
    if is_int:
        return [str(int(round(v))) for v in vals]
    return [f"{v:g}" for v in vals]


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
            out.extend(seq_expand(start, step, stop))
        else:
            out.append(item)
    if not out:
        out = [field]
    return list(dict.fromkeys(out))


# --- query discovery --------------------------------------------------------

@dataclass
class QuerySpec:
    path: Path
    queryclass: str
    queryname: str
    qtype: str  # 'sql' | 'cypher' | 'py' | 'gsql' | 'virtuoso.sparql'
    params: Path  # one shared file per class: <queryclass>/<queryclass>.params
    engines: tuple[str, ...]  # <q>.<QUERY_SUFFIX>.sql / .cypher: those engines only
    specific: bool  # whether the file names its engine, overriding <q>.sql / <q>.cypher there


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
    elif name.endswith(".sql"):
        base, qtype = path.with_name(name[: -len(".sql")]), "sql"
    elif name.endswith(".gsql"):
        base, qtype = path.with_suffix(""), "gsql"
    else:
        raise ValueError("Unknown query type for file '%s'" % name)
    language_engines = {"sql": SQL_ENGINES, "cypher": CYPHER_ENGINES, "gsql": TIGERGRAPH_ENGINES,
                        "virtuoso.sparql": RDF_VIRTUOSO_ENGINE}.get(qtype, tuple(PY_ENGINES))
    engines, specific = language_engines, False
    for engine in language_engines:
        suffix = QUERY_SUFFIX.get(engine)
        if suffix is not None and base.name.endswith(suffix):
            base, specific = base.with_name(base.name[: -len(suffix)]), True
            engines = tuple(e for e in language_engines if QUERY_SUFFIX.get(e) == suffix)
            break
    queryclass = path.parent.name
    return QuerySpec(
        path=path,
        queryclass=queryclass,
        queryname=base.name,
        qtype=qtype,
        params=path.parent / f"{queryclass}.params",
        engines=engines,
        specific=specific,
    )


def discover_queries() -> list[QuerySpec]:
    files = (
        sorted(QUERIESDIR.glob("*/*.sql"))
        # + sorted(QUERIESDIR.glob("*/*.sql.sh"))  # .sql.sh generators, disabled
        + sorted(QUERIESDIR.glob("*/*.cypher"))
        + sorted(QUERIESDIR.glob("*/*.py"))
        + sorted(QUERIESDIR.glob("*/*.virtuoso.sparql"))
        + sorted(QUERIESDIR.glob("*/*.gsql"))
    )
    specs = [classify(p) for p in files if not p.parent.name.startswith("_")]
    overridden = {(s.queryclass, s.queryname, s.qtype, e) for s in specs if s.specific for e in s.engines}
    kept = []
    for spec in specs:
        retired = None if spec.specific else next(
            (e for e in spec.engines
             if ENGINE_SUFFIX.get(e) != QUERY_SUFFIX.get(e) and spec.queryname.endswith(ENGINE_SUFFIX[e])), None)
        if retired is not None:
            name = spec.queryname[: -len(ENGINE_SUFFIX[retired])]
            print(yellow(f"! {spec.path.relative_to(HERE)} never runs: "
                         f"{retired}'s file is {name}{QUERY_SUFFIX[retired]}.{spec.qtype}"))
            continue
        if not spec.specific:
            spec.engines = tuple(e for e in spec.engines
                                 if (spec.queryclass, spec.queryname, spec.qtype, e) not in overridden)
        if spec.engines:
            kept.append(spec)
        else:
            print(yellow(f"! {spec.path.relative_to(HERE)} never runs: each of its engines has its own file"))
    return kept


def combos_for_class(params_path: Path, placeholders: list[str], dbname: str) -> list[tuple[str, ...]]:
    """The parameter-value tuples every query file in this class should run
    with for this graph -- a single empty tuple if the class takes no
    parameters, else every matching row's expanded (ranges/unions) Cartesian
    product, deduped (a shared file could have overlapping rows)."""
    if not placeholders:
        return [()]
    combos: list[tuple[str, ...]] = []
    for rawvals in read_matching_rows(params_path, dbname):
        if len(rawvals) != len(placeholders):
            continue
        expanded = [expand_field(f) for f in rawvals]
        combos.extend(itertools.product(*expanded))
    return list(dict.fromkeys(combos))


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


def combo_group_key(combo: tuple[str, ...]) -> tuple[str, ...]:
    """All fields except the last -- the "other parameters" that must match
    for two combos to belong to the same increasing-difficulty series. "Last"
    is positional, decided purely by field order in the params file's
    <dbname> header line, not by name or any validated property -- see the
    "Skipping ahead" note in the module docstring."""
    return combo[:-1] if combo else ()


def ordered_combos_for_faster(combos: list[tuple[str, ...]]) -> list[tuple[str, ...]]:
    """Combos grouped by combo_group_key, each group sorted ascending by its
    last field (numeric if parseable, else string); groups themselves in a
    stable, deterministic order. Only used when --faster is set, so that
    "run this, and if it times out, skip everything later in its group" is
    well-defined."""
    groups: dict[tuple[str, ...], list[tuple[str, ...]]] = {}
    for combo in combos:
        groups.setdefault(combo_group_key(combo), []).append(combo)
    ordered = []
    for key in sorted(groups):
        ordered.extend(sorted(groups[key], key=lambda c: to_int_safe(c[-1]) if c else (0, "")))
    return ordered


def combo_dirname(combo: tuple[str, ...]) -> str:
    """The directory naming one parameter instance."""
    return ",".join(combo).replace("/", "_")
