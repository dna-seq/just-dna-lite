#!/bin/bash
# The reference folder for `pipelines ancestry build-european-model` (docs/ancestry/european_population.md).
# usage: prepare.sh PANEL_DIR COHORT_VCF ARRAY_SITES.parquet WORK_DIR [THREADS]
set -eo pipefail
PANEL=$(realpath "$1"); COHORT_VCF=$(realpath "$2"); ARRAY_SITES=$(realpath "$3"); W=$(realpath -m "$4"); T=${5:-8}
HERE=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$W"; cd "$W"
PAN="--pgen $PANEL/GRCh38_HGDP+1kGP_ALL.pgen --pvar $PANEL/GRCh38_HGDP+1kGP_ALL.pvar.zst --psam $PANEL/GRCh38_HGDP+1kGP_ALL.psam"

# 1. the cohort
plink2 --vcf "$COHORT_VCF" --chr 1-22 --snps-only just-acgt --max-alleles 2 --var-filter \
  --vcf-min-gq 20 --vcf-min-dp 8 --set-all-var-ids '@:#:$r:$a' --output-chr 26 --make-pgen --out cohort --threads "$T" --memory 48000
plink2 --pfile cohort --freq --missing variant-only --hardy midp --out cohort --threads "$T" --memory 48000

# 2. the panel's unrelated Europeans
awk 'NR>1{print $1}' "$PANEL/GRCh38_HGDP+1kGP.king.cutoff.out.id" | sort > related.ids
awk -F'\t' 'NR==FNR{r[$1]=1;next} FNR>1 && !($1 in r){print $1}' related.ids "$PANEL/GRCh38_HGDP+1kGP_ALL.psam" > unrelated.ids
awk -F'\t' 'NR==FNR{r[$1]=1;next} FNR>1 && !($1 in r) && $3=="EUR"{print $1}' related.ids "$PANEL/GRCh38_HGDP+1kGP_ALL.psam" > eur_unrelated.ids
plink2 $PAN --keep eur_unrelated.ids --chr 1-22 --snps-only just-acgt --max-alleles 2 --maf 0.05 --geno 0.02 \
  --freq --hardy midp --out panel_eur --threads "$T" --memory 48000

# 3. candidate sites, 4. pruning, 5. the matrices
uv run --script "$HERE/candidate_sites.py" "$W" "$ARRAY_SITES" "$(wc -l < eur_unrelated.ids)"
plink2 $PAN --keep eur_unrelated.ids --extract cand.snplist --make-pgen --out eur_cand --threads "$T" --memory 48000
plink2 --pfile eur_cand --indep-pairwise 1000kb 0.5 --indep-preferred preferred.snplist --out prune05 --threads "$T" --memory 48000
plink2 --pfile eur_cand --extract prune05.prune.in --indep-pairwise 1000kb 0.2 --indep-preferred preferred.snplist --out prune02 --threads "$T" --memory 48000
plink2 $PAN --extract prune05.prune.in --make-bed --out panel_sites --threads "$T" --memory 48000
plink2 --pfile cohort --extract prune05.prune.in --make-bed --out cohort_sites --threads "$T" --memory 48000
uv run --script "$HERE/genotype_matrices.py" "$W"
cp "$PANEL/GRCh38_HGDP+1kGP_ALL.psam" "$W/"
