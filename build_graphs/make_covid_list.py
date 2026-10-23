"""Builds data/covid/genomes.tsv.gz, the ordered list of SARS-CoV-2 genomes
from which build_covid_pangenome.sh takes its first n - 1 genomes. Criteria
and format: data/covid/INFO.md.

Usage (from code/): python build_graphs/make_covid_list.py METADATA WORKDIR

METADATA is NCBI's AllNuclMetadata.csv.gz. WORKDIR holds the verdict on each
genome downloaded so far, so that an interrupted run resumes where it stopped.
"""

from __future__ import annotations

import concurrent.futures
import csv
import gzip
import hashlib
import http.client
import io
import json
import math
import os
import random
import re
import sys
import threading
import time
import urllib.error
import urllib.request
import zipfile
from collections import Counter
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "data" / "covid" / "genomes.tsv.gz"
DATASETS = "https://api.ncbi.nlm.nih.gov/datasets/v2/virus/genome/download"
SEED = "covid-2026-09-30"
SIZE = 999_998
MIN_LENGTH = 29_700
MAX_AMBIGUOUS = 0.005
LAST_MONTH = "2026-09"
REFERENCE = {"MN908947.3", "NC_045512.2"}
BATCH = 2_000
WORKERS = 2
DEMAND = 20_000
AHEAD = 1.6

csv.field_size_limit(sys.maxsize)


def pool(metadata: Path, workdir: Path) -> dict[str, list[str]]:
    """{collection month: accessions}, of the genomes the metadata admits."""
    cache = workdir / "pool.tsv"
    if not cache.exists():
        months: dict[str, list[str]] = {}
        with gzip.open(metadata, "rt", newline="") as f:
            rows = csv.reader(f)
            col = {h.lstrip("#"): i for i, h in enumerate(next(rows))}
            for row in rows:
                title = row[col["GenBank_Title"]]
                date = re.fullmatch(r"(\d{4}-(0[1-9]|1[0-2]))(-\d{2})?", row[col["Collection_Date"]])
                if (
                    row[col["Species"]] == "Betacoronavirus pandemicum"
                    and ("Severe acute respiratory syndrome coronavirus 2" in title or "SARS-CoV-2" in title)
                    and row[col["Nuc_Completeness"]] == "complete"
                    and row[col["Host"]] == "Homo sapiens"
                    and int(row[col["Length"]] or 0) >= MIN_LENGTH
                    and date is not None
                    and date.group(1) <= LAST_MONTH
                    and row[col["Accession"]] not in REFERENCE
                ):
                    months.setdefault(date.group(1), []).append(row[col["Accession"]])
        with open(cache.with_suffix(".part"), "w") as f:
            for month, accessions in sorted(months.items()):
                f.writelines(f"{month}\t{a}\n" for a in sorted(accessions))
        cache.with_suffix(".part").rename(cache)
    months = {}
    for line in open(cache):
        month, accession = line.split()
        months.setdefault(month, []).append(accession)
    return months


def verdict(sequence: str) -> tuple[str, str]:
    """(reason for rejecting the genome, or "", MD5 of its sequence)."""
    ambiguous = len(sequence) - sum(sequence.count(c) for c in "ACGT")
    if len(sequence) < MIN_LENGTH:
        reason = "short"
    elif ambiguous > MAX_AMBIGUOUS * len(sequence):
        reason = "ambiguous"
    else:
        reason = ""
    return reason, hashlib.md5(sequence.encode()).hexdigest()


class Fetcher:
    """NCBI Datasets' virus genome download, at most 5 requests per second."""

    def __init__(self) -> None:
        self.headers = {"Content-Type": "application/json"}
        if "NCBI_API_KEY" in os.environ:
            self.headers["api-key"] = os.environ["NCBI_API_KEY"]
        self.lock = threading.Lock()
        self.last = 0.0

    def request(self, accessions: list[str]) -> dict[str, str]:
        """{accession: uppercase sequence}, for those NCBI returns."""
        body = json.dumps({"accessions": accessions, "include_sequence": ["GENOME"]}).encode()
        for attempt in range(8):
            with self.lock:
                time.sleep(max(0.0, self.last + 0.2 - time.monotonic()))
                self.last = time.monotonic()
            try:
                request = urllib.request.Request(DATASETS, body, self.headers)
                with urllib.request.urlopen(request, timeout=900) as r:
                    archive = zipfile.ZipFile(io.BytesIO(r.read()))
                if "ncbi_dataset/data/genomic.fna" not in archive.namelist():
                    return {}
                text = archive.read("ncbi_dataset/data/genomic.fna").decode()
                break
            except (urllib.error.URLError, http.client.HTTPException, TimeoutError, ConnectionError, zipfile.BadZipFile) as e:
                print(f"download failed ({e!r}), retrying", flush=True)
                time.sleep(min(300, 5 * 2**attempt))
        else:
            sys.exit("downloads keep failing; rerun later to resume")
        sequences = {}
        for record in text.split(">")[1:]:
            header, _, body_ = record.partition("\n")
            sequences[header.split()[0]] = "".join(body_.split()).upper()
        return sequences

    def fetch(self, accessions: list[str]) -> dict[str, str]:
        """request(accessions), each one NCBI omits asked again on its own."""
        sequences = self.request(accessions)
        for a in accessions:
            if a not in sequences:
                sequences.update(self.request([a]))
        return sequences


def main() -> None:
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    metadata, workdir = Path(sys.argv[1]), Path(sys.argv[2])
    workdir.mkdir(parents=True, exist_ok=True)
    months = pool(metadata, workdir)
    queues = {m: sorted(accessions) for m, accessions in months.items()}
    for m, queue in queues.items():
        random.Random(f"{SEED}-{m}").shuffle(queue)
    print(f"pool: {sum(map(len, queues.values()))} genomes over {len(queues)} months", flush=True)

    # accession -> (reason for rejecting it, or "", MD5)
    verdicts: dict[str, tuple[str, str]] = {}
    log = workdir / "verdicts.tsv"
    if log.exists():
        for line in open(log):
            accession, reason, md5 = line.rstrip("\n").split("\t")
            verdicts[accession] = (reason, md5)
    fetcher = Fetcher()

    def resolve(todo: list[str]) -> None:
        batches = [todo[i : i + BATCH] for i in range(0, len(todo), BATCH)]
        with concurrent.futures.ThreadPoolExecutor(WORKERS) as pool_, open(log, "a") as out:
            for batch, sequences in zip(batches, pool_.map(fetcher.fetch, batches)):
                for a in batch:
                    verdicts[a] = verdict(sequences[a]) if a in sequences else ("missing", "")
                    out.write(f"{a}\t{verdicts[a][0]}\t{verdicts[a][1]}\n")
                out.flush()

    # Round r lists the r-th passing genome of each month, months in order.
    passing: dict[str, list[str]] = {m: [] for m in queues}
    cursor = {m: 0 for m in queues}
    listed: list[tuple[str, str]] = []
    r = 0
    while len(listed) < SIZE:
        active = [m for m in queues if len(passing[m]) > r or cursor[m] < len(queues[m])]
        if not active:
            break
        need = r + max(1, DEMAND // len(active))
        while True:
            todo = []
            for m, queue in queues.items():
                while len(passing[m]) < need and cursor[m] < len(queue) and queue[cursor[m]] in verdicts:
                    if verdicts[queue[cursor[m]]][0] == "":
                        passing[m].append(queue[cursor[m]])
                    cursor[m] += 1
                ahead = math.ceil(AHEAD * (need - len(passing[m])))
                todo += [a for a in queue[cursor[m] : cursor[m] + ahead] if a not in verdicts]
            if not todo:
                break
            resolve(todo)
        for rr in range(r, need):
            listed += [(passing[m][rr], m) for m in queues if rr < len(passing[m])]
        r = need
        print(f"round {r}: {min(len(listed), SIZE)} listed, {len(verdicts)} genomes checked", flush=True)
    listed = listed[:SIZE]

    OUT.parent.mkdir(parents=True, exist_ok=True)
    part = OUT.with_suffix(".part")
    with open(part, "wb") as raw, gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as f:
        f.write(b"rank\taccession\tmonth\tmd5\n")
        for rank, (accession, month) in enumerate(listed, start=1):
            f.write(f"{rank}\t{accession}\t{month}\t{verdicts[accession][1]}\n".encode())
    part.rename(OUT)
    summary = {
        "pool": sum(map(len, queues.values())),
        "months": len(queues),
        "listed": len(listed),
        "checked": len(verdicts),
        "verdicts": Counter(reason or "pass" for reason, _ in verdicts.values()),
        "all_months_up_to_rank": min(
            [r] + [len(passing[m]) for m in queues if cursor[m] == len(queues[m])]
        ) * len(queues),
    }
    (workdir / "summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
