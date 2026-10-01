# SARS-CoV-2 genomes

**Data:**
- Wuhan-Hu-1 (`NC_045512.2`) as a reference genome, annotated;
- up to 999,998 other complete genomes from GenBank, not annotated, listed
  in a fixed order in `genomes.tsv.gz`.

The graph `covid_<n>g_k31_f1` (`<n>` padded to six digits) has `n` colours:
the reference, then the first `n - 1` genomes of the list. The genomes of a
graph are therefore a subset of those of every larger one.

**Download links:**
- [Wuhan-Hu-1](https://ftp.ncbi.nlm.nih.gov/genomes/all/GCF/009/858/895/GCF_009858895.2_ASM985889v3/GCF_009858895.2_ASM985889v3_genomic.fna.gz)
- [Wuhan-Hu-1 annotation](https://ftp.ncbi.nlm.nih.gov/genomes/all/GCF/009/858/895/GCF_009858895.2_ASM985889v3/GCF_009858895.2_ASM985889v3_genomic.gff.gz)
- other genomes: [NCBI Datasets](https://www.ncbi.nlm.nih.gov/datasets/docs/v2/api/rest-api/),
  `POST /virus/genome/download` by accession

**Annotation:** every feature of the reference's GFF except `region`, which
spans the whole genome: genes, CDS, mature peptides, UTRs and stem loops.

**Which genomes are listed:** those of NCBI's virus metadata snapshot
[`AllNuclMetadata.csv.gz`](https://ftp.ncbi.nlm.nih.gov/genomes/Viruses/AllNuclMetadata/AllNuclMetadata.csv.gz)
(last modified 2026-09-30 03:44 GMT, MD5 `3dbe73add846ade544254b73cb4a0a81`)
with:
- species `Betacoronavirus pandemicum` and `Severe acute respiratory syndrome
  coronavirus 2` or `SARS-CoV-2` in the GenBank title (the species also
  covers SARS-CoV-1 and bat viruses);
- completeness `complete`;
- host `Homo sapiens`;
- length at least 29,700 bases;
- a collection date with at least a month, no later than 2026-09 (this
  drops genomes dated by year only or undated, and `OZ224239.1`, dated
  2027-07-29);
- not Wuhan-Hu-1 itself (`MN908947.3`, `NC_045512.2`);

and whose sequence, once downloaded:
- is at least 29,700 bases long;
- has at most 0.5% ambiguous bases (anything but `A`, `C`, `G`, `T`).

Genomes with the same sequence as another, or as the reference, are kept:
they are distinct samples.

**Order:** genomes are binned by collection month. Each month's genomes that
pass the metadata criteria are shuffled, before any sequence is checked
(Python's `random.Random("covid-2026-09-30-<month>")`, over the accessions
sorted). The list then takes, in round r, the r-th genome of each month's
shuffled genomes that passes the sequence criteria, months in chronological
order, skipping the months already used up. Every prefix of the list is thus
spread as evenly over the months as they allow.

**Counts:** 2,863,533 genomes over 82 months (2019-12 to 2026-09) pass the
metadata criteria. Of the 1,577,473 downloaded, 1,009,253 pass the sequence
criteria and 568,220 have too many ambiguous bases; none was too short or
missing. 2019-12 runs out after 15 rounds, so every month is in every round
up to rank 1,230. The first 10,000 genomes hold about 1,500 per year from
2020 to 2025; the whole list mostly 2020–2022 (857,000).

**Colours:** each colour is named after its genome's accession
(`NC_045512.2` for the reference), so the exports number colours in
alphabetical order of accession, not in the list's order.

**Format of `genomes.tsv.gz`:** a header line, then one line per genome:
rank (from 1), `accession.version`, collection month, MD5 of the sequence
(uppercase, without header or line breaks).

The metadata snapshot changes daily, so the list cannot be regenerated
identically later: `genomes.tsv.gz` is the reference.
`build_graphs/make_covid_list.py` made it; `build_graphs/build_covid_pangenome.sh`
downloads the genomes it needs into `genomes/` and checks their MD5.

**Source:** NCBI
