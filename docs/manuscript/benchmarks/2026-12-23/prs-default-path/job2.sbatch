#!/bin/bash
source ~/.bashrc >/dev/null 2>&1
export OMP_NUM_THREADS=$SLURM_CPUS_PER_TASK POLARS_MAX_THREADS=$SLURM_CPUS_PER_TASK MKL_NUM_THREADS=$SLURM_CPUS_PER_TASK OPENBLAS_NUM_THREADS=$SLURM_CPUS_PER_TASK
cd <checkout>/.worktrees/lead-qc
export JUST_DNA_PIPELINES_ROOT=<checkout>
uv run python <data>/prs-default-test/run2.py
