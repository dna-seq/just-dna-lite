#!/bin/bash
# The writer's control (2026-12-23): October's release 0.3.25 and today's code, each with October's ten module
# versions, on the node that timed today's release (node54), so machine, release and modules can be told apart.
source ~/.bashrc >/dev/null 2>&1
export OMP_NUM_THREADS=$SLURM_CPUS_PER_TASK POLARS_MAX_THREADS=$SLURM_CPUS_PER_TASK MKL_NUM_THREADS=$SLURM_CPUS_PER_TASK OPENBLAS_NUM_THREADS=$SLURM_CPUS_PER_TASK
B=<data>/bench-0325
VCF=<checkout>/data/input/users/public/antonkulaga.vcf
export JUST_DNA_PIPELINES_ROOT=<checkout> JUST_DNA_MODULES_YAML=$B/modules.yaml
MODS="-m cancer -m cardio -m coronary -m lipidmetabolism -m longevitymap -m pathogenic -m pharmgkb -m superhuman -m thrombophilia -m vo2max"
echo "node $(hostname) cpus $SLURM_CPUS_PER_TASK cpu $(lscpu | grep 'Model name' | sed 's/.*: *//')"
for code in r0325:<checkout>/.worktrees/jdl-0325 today:<checkout>/.worktrees/lead-qc; do
  name=${code%%:*}; dir=${code#*:}; cd $dir
  echo "$name commit $(git rev-parse --short HEAD)"
  for rep in 1 2 3; do
    R=$B/$name-$rep; rm -rf $R; mkdir -p $R/input/bench $R/output $R/interim $R/dagster
    export JUST_DNA_PIPELINES_INPUT_DIR=$R/input JUST_DNA_PIPELINES_OUTPUT_DIR=$R/output JUST_DNA_PIPELINES_INTERIM_DIR=$R/interim DAGSTER_HOME=$R/dagster
    cp $VCF $R/input/bench/
    for mode in full warm; do
      /usr/bin/time -f "$name rep$rep $mode wall_s %e peak_rss_kb %M" uv run --no-sync pipelines annotate $R/input/bench/antonkulaga.vcf --user bench $MODS > $R/$mode.log 2> $R/$mode.time || echo "$name rep$rep $mode FAILED"
      tail -1 $R/$mode.time; grep -m1 "Variants annotated" $R/$mode.log
    done
  done
done
