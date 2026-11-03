import argparse
import base64
import csv
import json
import math
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from typing import Any


def result_rows(reply: dict[str, Any], columns: list[tuple[str, str]]) -> list[tuple[int | str, ...]]:
    """The rows of `reply`, whose columns are `columns`, as (name, int or str) pairs: a
    one-column query prints a list of values, others a list of tuples whose fields
    are the names prefixed with `out_` (so that no field is a GSQL reserved word)."""
    if not isinstance(reply, dict):
        raise ValueError("invalid TigerGraph response envelope")
    if reply.get("error") is not False:
        message = str(reply.get("message", "missing success flag"))
        if any(term in message.lower() for term in ("timeout", "timed out", "time out", "time-out")):
            message = "TigerGraph TIMEOUT: " + message
        raise ValueError(f"{reply.get('code', '')}: {message}")
    results = reply.get("results")
    if not isinstance(results, list) or len(results) != 1 or not isinstance(results[0], dict):
        raise ValueError("invalid TigerGraph results envelope")
    rows = results[0].get("rows")
    if not isinstance(rows, list):
        raise ValueError("TigerGraph response has no rows array")
    names = ["out_" + name for name, _ in columns]
    output: list[tuple[int | str, ...]] = []
    row: tuple[int | str, ...]
    for value in rows:
        if len(columns) == 1:
            row = (value,)
        elif isinstance(value, dict) and set(value) == set(names):
            row = tuple(value[name] for name in names)
        else:
            raise ValueError(f"invalid TigerGraph result tuple (columns {', '.join(names)}): {value!r}")
        for field, (name, kind) in zip(row, columns):
            if type(field) is not {"int": int, "str": str}[kind]:
                raise ValueError(f"TigerGraph result column {name} is not {kind}: {field!r}")
        output.append(row)
    return output


def request(uri: str, query: str, params: dict[str, Any], timeout: float,
            source: str | None = None) -> dict[str, Any]:
    headers = {"GSQL-TIMEOUT": str(max(1, math.ceil(timeout * 1000)))}
    if source is None:
        body = json.dumps(params).encode()
        url = uri + "/query/DBG/" + urllib.parse.quote(query, safe="")
        headers["Content-Type"] = "application/json"
    else:
        source, count = re.subn(r"\ACREATE QUERY\s+" + re.escape(query) + r"\s*\(",
                                "INTERPRET QUERY (", source, count=1)
        if count != 1:
            raise ValueError("invalid interpreted GSQL source")
        body = source.encode()
        url = uri + "/gsql/v1/queries/interpret?" + urllib.parse.urlencode({"graph": "DBG", **params})
        headers["Content-Type"] = "text/plain"
        headers["Authorization"] = "Basic " + base64.b64encode(b"tigergraph:tigergraph").decode()
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout + 5) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        text = exc.read().decode(errors="replace")
        try:
            reply = json.loads(text)
        except ValueError:
            raise ValueError(f"TigerGraph HTTP {exc.code}: {text}") from exc
        if not isinstance(reply, dict) or reply.get("error") is not True:
            raise ValueError(f"TigerGraph HTTP {exc.code}: {text}") from exc
        return reply


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("uri")
    parser.add_argument("--timeout", type=float, required=True)
    args = parser.parse_args()
    try:
        invocation = json.load(sys.stdin)
        query = invocation["query"]
        reply = request(args.uri, query, invocation["params"], args.timeout, invocation.get("source"))
        csv.writer(sys.stdout, lineterminator="\n").writerows(result_rows(reply, [tuple(c) for c in invocation["columns"]]))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"TigerGraph error: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
