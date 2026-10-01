"""Downloads into data/covid/genomes/ those of the first M genomes of
data/covid/genomes.tsv.gz it lacks, checks the MD5 of all M, and writes
MANIFEST: one line per genome, its file, a tab, its accession.

Usage (from code/): python build_graphs/fetch_covid_genomes.py M MANIFEST
"""

from __future__ import annotations

import concurrent.futures
import gzip
import hashlib
import sys
from pathlib import Path

from make_covid_list import BATCH, OUT, WORKERS, Fetcher

GENOMES = OUT.parent / "genomes"


def sequence(path: Path) -> str:
    """The sequence of the one-record FASTA file `path`."""
    return "".join(path.read_text().split("\n")[1:])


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
        for batch, sequences in zip(batches, pool.map(fetcher.fetch, batches)):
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
