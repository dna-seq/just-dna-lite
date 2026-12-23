#!/bin/bash
# One chromosome of gnomAD's genome sites into ancestry markers (scripts/ancestry/gnomad_aims.py chromosome).
# The array index is the chromosome (1 to 22). Submit from the checkout that holds the script:
#
#   sbatch --array=21-22 --partition=... --account=... --cpus-per-task=4 --mem=16G \
#       scripts/ancestry/gnomad_aims.sbatch VCF_DIR OUT_DIR
#
# VCF_DIR holds gnomad.genomes.v4.1.sites.chr<N>.vcf.bgz, each with its <file>.ok marker once complete; a
# chromosome without the marker is not read and the task ends with status 75, to be submitted again.
# A finished chromosome is skipped, so the whole array can be resubmitted at any time.
# JUST_DNA_PIPELINES_ROOT names the checkout whose environment uv runs (default: the submit directory).
#SBATCH --job-name=rm23-gnomad-aims
#SBATCH --ntasks=1
#SBATCH --output=rm23-gnomad-aims-%A_%a.log
set -euo pipefail
VCF_DIR=$1
OUT_DIR=$2
CHECKOUT=${SLURM_SUBMIT_DIR:-$PWD}
export JUST_DNA_PIPELINES_ROOT=${JUST_DNA_PIPELINES_ROOT:-$CHECKOUT}
THREADS=${SLURM_CPUS_PER_TASK:-1}
export OMP_NUM_THREADS=$THREADS MKL_NUM_THREADS=$THREADS OPENBLAS_NUM_THREADS=$THREADS POLARS_MAX_THREADS=$THREADS
export PATH="$HOME/.local/bin:$PATH"
mkdir -p "$OUT_DIR"
uv run --no-sync --project "$JUST_DNA_PIPELINES_ROOT" python "$CHECKOUT/scripts/ancestry/gnomad_aims.py" chromosome \
    --vcf-dir "$VCF_DIR" --out-dir "$OUT_DIR" --chrom "$SLURM_ARRAY_TASK_ID" --workers "$THREADS"
