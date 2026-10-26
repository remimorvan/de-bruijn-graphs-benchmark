# Barley genomes

**Data:** the 76 genomes of the barley pangenome (Jayakodi et al.,
*Structural variation in the pangenome of wild and domesticated barley*,
Nature 636, 2024, [doi:10.1038/s41586-024-08187-1](https://doi.org/10.1038/s41586-024-08187-1)):
- Morex V3 (`MorexV3_pseudomolecules_assembly`, GCF_904849725.1) as a
  reference genome, annotated with its NCBI RefSeq GFF (exons only);
- the 75 lines of the second barley pan-genome (BPGv2, IPK Gatersleben, NCBI
  assemblies named `Hvulgare_<line>_BPGv2`, BioProjects PRJEB57567 and
  PRJEB58554), not annotated. NCBI names 21 of them *H. vulgare* subsp.
  *spontaneum* (wild) and 1 *H. vulgare* f. *agriocrithon*; the paper counts
  23 wild and 53 domesticated genomes among its 76.

They are listed in `LINES_1H` in `build_graphs/build_barley_chr.sh`. The graph
`barley_chr<id>_k31_f1` holds chromosome `<id>` (1H to 7H; only 1H is pinned)
of every listed line, one colour each, named after the line (`MorexV3`,
`FT262`, `cv_Bonus`, `HOR_14121`, …).

**Download links:**
- [Morex V3 annotation](https://ftp.ncbi.nlm.nih.gov/genomes/all/GCF/904/849/725/GCF_904849725.1_MorexV3_pseudomolecules_assembly/GCF_904849725.1_MorexV3_pseudomolecules_assembly_genomic.gff.gz)
- each line's chromosome: `https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=nuccore&id=<accession>&rettype=fasta&retmode=text`,
  with the accession listed in `LINES_1H`.

`build_graphs/build_barley_chr.sh` downloads the files it needs (about
170 MB per line, gzipped, and 11 MB for the GFF) into its temporary
directory, not into this folder, and checks each chromosome's length and MD5,
and the GFF's MD5.

**Source:** NCBI
