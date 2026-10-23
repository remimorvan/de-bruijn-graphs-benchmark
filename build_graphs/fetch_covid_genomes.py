"""Downloads into data/covid/genomes/ those of the first M genomes of
data/covid/genomes.tsv.gz it lacks, checks the MD5 of all M, and writes
MANIFEST: one line per genome, its file, a tab, its accession.

Usage (from code/): python build_graphs/fetch_covid_genomes.py M MANIFEST
"""

from __future__ import annotations

import concurrent.futures
import gzip
import hashlib
import http.client
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from make_covid_list import BATCH, OUT, WORKERS, Fetcher

GENOMES = OUT.parent / "genomes"
EFETCH = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"


def sequence(path: Path) -> str:
    """The sequence of the one-record FASTA file `path`."""
    return "".join(path.read_text().split("\n")[1:])


def efetch(fetcher: Fetcher, accession: str) -> str:
    """The uppercase sequence of `accession`, at that version, from E-utilities;
    "" if it returns another record. At most 3 requests per second."""
    query = {"db": "nuccore", "id": accession, "rettype": "fasta", "retmode": "text"}
    if "NCBI_API_KEY" in os.environ:
        query["api_key"] = os.environ["NCBI_API_KEY"]
    url = f"{EFETCH}?{urllib.parse.urlencode(query)}"
    for attempt in range(8):
        with fetcher.lock:
            time.sleep(max(0.0, fetcher.last + 0.34 - time.monotonic()))
            fetcher.last = time.monotonic()
        try:
            with urllib.request.urlopen(url, timeout=300) as r:
                text = r.read().decode()
            break
        except (urllib.error.URLError, http.client.HTTPException, TimeoutError, ConnectionError) as e:
            if isinstance(e, urllib.error.HTTPError) and 400 <= e.code < 500 and e.code != 429:
                return ""
            print(f"efetch of {accession} failed ({e!r}), retrying", flush=True)
            time.sleep(min(300, 5 * 2**attempt))
    else:
        sys.exit("efetch keeps failing; rerun later to resume")
    header, _, body = text.partition("\n")
    if header.split()[:1] != [f">{accession}"]:
        return ""
    return "".join(body.split()).upper()


def fetch(fetcher: Fetcher, accessions: list[str]) -> dict[str, str]:
    """fetcher.fetch(accessions), plus those NCBI Datasets omits (an old version
    of a replaced record) from E-utilities."""
    sequences = fetcher.fetch(accessions)
    for a in accessions:
        if a not in sequences and (s := efetch(fetcher, a)):
            sequences[a] = s
    return sequences


def main() -> None:
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    m, manifest = int(sys.argv[1]), Path(sys.argv[2])
    with gzip.open(OUT, "rt") as f:
        next(f)
        listed = [line.split("\t") for line, _ in zip(f, range(m))]
    if len(listed) < m:
        sys.exit(f"{OUT} lists {len(listed)} genomes, not {m}")
    md5 = {accession: digest.strip() for _, accession, _, digest in listed}
    path = {accession: GENOMES / f"{accession}.fa" for accession in md5}

    GENOMES.mkdir(parents=True, exist_ok=True)
    missing = [a for a in md5 if not path[a].exists()]
    if missing:
        print(f"Downloading {len(missing)} genomes...", flush=True)
    fetcher = Fetcher()
    batches = [missing[i : i + BATCH] for i in range(0, len(missing), BATCH)]
    with concurrent.futures.ThreadPoolExecutor(WORKERS) as pool:
        for batch, sequences in zip(batches, pool.map(lambda b: fetch(fetcher, b), batches)):
            for a in batch:
                if a not in sequences:
                    sys.exit(f"NCBI returned no sequence for {a}")
                part = path[a].with_suffix(".part")
                part.write_text(f">{a}\n{sequences[a]}\n")
                part.rename(path[a])

    print(f"Checking {m} genomes...", flush=True)
    got = {a: hashlib.md5(sequence(path[a]).encode()).hexdigest() for a in md5}
    wrong = [a for a in md5 if got[a] != md5[a]]
    if wrong:
        sys.exit(
            f"MD5 mismatch for {len(wrong)} genomes, e.g. {path[wrong[0]]}: "
            f"local {got[wrong[0]]}, listed {md5[wrong[0]]}"
        )
    manifest.write_text("".join(f"{path[a]}\t{a}\n" for a in md5))


if __name__ == "__main__":
    main()
