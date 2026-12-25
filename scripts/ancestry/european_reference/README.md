# The reference genotypes behind `european_population`

`pipelines ancestry build-european-model DATA_DIR` fits the model from a folder of genotype matrices. These three
files make that folder from the raw reference data with plink2 (about an hour of 8 cores, 48 GB). They are the
research run's own scripts of 2026-12-25 with its folders turned into arguments. **In this form they have not been
run again**; the registered model file was built from the folder the research run left.

Inputs:

- the HGDP + 1000 Genomes panel as the PGS Catalog releases it (`pgsc_HGDP+1kGP_v1`, unpacked: the `.pgen`,
  `.pvar.zst`, `.psam` and `.king.cutoff.out.id` files named `GRCh38_HGDP+1kGP_ALL` / `GRCh38_HGDP+1kGP`);
- the joint VCF of the 97 public Ukrainian genomes (GigaDB dataset 100835, `Ukraine_bgi_all_ann_GWAS_Clinvar.vcf.gz`);
- a parquet of the sites the AADR's 1240K genotyping arrays hold, on GRCh38 (`chrom`, `pos`, `ref`, `alt`): pruning
  prefers these, so that array-genotyped people can be read at as many of the model's sites as possible (75,898 of
  185,292 in the registered model). Another table gives another pruned set and so another model.

```bash
bash prepare.sh PANEL_DIR COHORT_VCF ARRAY_SITES.parquet WORK_DIR [THREADS]
uv run pipelines ancestry build-european-model WORK_DIR
```

What `prepare.sh` does, with the research run's counts:

1. The cohort's VCF to plink2 files: autosomes, biallelic SNPs, FILTER pass, a genotype with GQ under 20 or DP
   under 8 unknown: 12,667,283 sites.
2. The panel's unrelated Europeans (667): sites with a minor allele frequency of 5 % or more, read in 98 % of them.
3. `candidate_sites.py`: 5,880,673 such sites, 5,849,212 after the panel's Hardy-Weinberg test, 5,563,932 also in
   the cohort, 5,451,144 unknown in at most 10 % of it, less 35,108 with too few and 308 with too many
   heterozygotes there, 5,355,404 after six long stretches of linked sites are masked.
4. Pruning in the panel's Europeans, array sites preferred: 462,590 sites at r2 under 0.5, 185,309 at r2 under 0.2.
5. `genotype_matrices.py`: both sets' genotypes at the 462,590 sites as `G_panel.npy` and `G_cohort.npy`, with
   `sites.parquet`, `panel.ids` and `cohort.ids`.

The builder then keeps 96 of the 97 cohort genomes (one pair of first-degree relatives) and drops 17 of the
185,309 sites as outliers of the joint call, which leaves the model's 185,292.
