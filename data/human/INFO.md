# Human assembly genomes

**Data:**
- `GRCh38_no_alt` as a reference genome, annotated;
- the two haplotypes of the `HG002` individual, not annotated.

**Download links:**
- [GRCh38_no_alt](https://ftp.ncbi.nlm.nih.gov/genomes/all/GCA/000/001/405/GCA_000001405.15_GRCh38/seqs_for_alignment_pipelines.ucsc_ids/GCA_000001405.15_GRCh38_no_alt_analysis_set.fna.gz)
- [GRCh38_no_alt annotation](https://ftp.ncbi.nlm.nih.gov/genomes/all/GCA/000/001/405/GCA_000001405.15_GRCh38/seqs_for_alignment_pipelines.ucsc_ids/GCA_000001405.15_GRCh38_full_analysis_set.refseq_annotation.gff.gz)
- [HG002's paternal haplotype](https://human-pangenomics.s3.amazonaws.com/working/HPRC_PLUS/HG002/assemblies/Q100/pansn/hg002v1.1.pat.PanSN.fa.gz)
- [HG002's maternal haplotype](https://human-pangenomics.s3.amazonaws.com/working/HPRC_PLUS/HG002/assemblies/Q100/pansn/hg002v1.1.mat_MT.PanSN.fa.gz)

`build_graphs/build_human_chr.sh` downloads the files it needs and checks their MD5.

**Source:** NCBI & HPRC 