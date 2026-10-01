# Bread wheat genomes

**Data:**
- Chinese Spring (`IWGSC CS RefSeq v2.1`, GCF_018294505.1) as a reference
  genome, annotated with its NCBI RefSeq GFF (exons only);
- other cultivars, not annotated, listed in `ASSEMBLIES` in
  `build_graphs/build_wheat_chr.sh`.

Bread wheat is hexaploid (AABBDD): each cultivar's assembly holds 21
chromosomes, 1A to 7D. The graph `wheat_chr<id>_k31_f1` holds chromosome
`<id>` of every listed cultivar, one colour each.

**Download links:**
- [Chinese Spring](https://ftp.ncbi.nlm.nih.gov/genomes/all/GCF/018/294/505/GCF_018294505.1_IWGSC_CS_RefSeq_v2.1/GCF_018294505.1_IWGSC_CS_RefSeq_v2.1_genomic.fna.gz)
- [Chinese Spring annotation](https://ftp.ncbi.nlm.nih.gov/genomes/all/GCF/018/294/505/GCF_018294505.1_IWGSC_CS_RefSeq_v2.1/GCF_018294505.1_IWGSC_CS_RefSeq_v2.1_genomic.gff.gz)
- other cultivars: `https://ftp.ncbi.nlm.nih.gov/genomes/all/` followed by the
  assembly's directory, as listed in `ASSEMBLIES`.

`build_graphs/build_wheat_chr.sh` downloads the files it needs (about 4.3 GB
per cultivar) and checks their MD5. Chromosome accessions come from each
assembly's `assembly_report.txt`.

**Source:** NCBI
