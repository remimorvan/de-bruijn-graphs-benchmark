# Barley genomes

**Data:**
- Morex V3 (`MorexV3_pseudomolecules_assembly`, GCF_904849725.1) as a
  reference genome, annotated with its NCBI RefSeq GFF (exons only);
- 37 lines of the second barley pan-genome (BPGv2, IPK Gatersleben, NCBI
  assemblies named `Hvulgare_<line>_BPGv2`), not annotated: 27 domesticated
  and 10 wild (*H. vulgare* subsp. *spontaneum*), drawn from its 75 lines
  with fixed seeds, keeping the 21-in-75 share of wild lines. They are
  listed in `LINES_1H` in `build_graphs/build_barley_chr.sh`.

The graph `barley_chr<id>_k31_f1` holds chromosome `<id>` (1H to 7H; only 1H
is pinned) of every listed line, one colour each, named after the line
(`MorexV3`, `FT262`, `cv_Bonus`, `HOR_14121`, …).

**Download links:**
- [Morex V3 annotation](https://ftp.ncbi.nlm.nih.gov/genomes/all/GCF/904/849/725/GCF_904849725.1_MorexV3_pseudomolecules_assembly/GCF_904849725.1_MorexV3_pseudomolecules_assembly_genomic.gff.gz)
- each line's chromosome: `https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=nuccore&id=<accession>&rettype=fasta&retmode=text`,
  with the accession listed in `LINES_1H`.

`build_graphs/build_barley_chr.sh` downloads the files it needs (about
170 MB per line, gzipped, and 11 MB for the GFF) and checks each
chromosome's length and MD5, and the GFF's MD5.

**Source:** NCBI
