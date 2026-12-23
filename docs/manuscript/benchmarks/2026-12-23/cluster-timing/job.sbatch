#!/bin/bash
# The writer's item 4 (2026-12-23): the current release timed on a cluster node, its own row, never set beside OakVar.
source ~/.bashrc >/dev/null 2>&1
export OMP_NUM_THREADS=$SLURM_CPUS_PER_TASK POLARS_MAX_THREADS=$SLURM_CPUS_PER_TASK MKL_NUM_THREADS=$SLURM_CPUS_PER_TASK OPENBLAS_NUM_THREADS=$SLURM_CPUS_PER_TASK
cd <checkout>/.worktrees/lead-qc
export JUST_DNA_PIPELINES_ROOT=<checkout>
B=<data>/bench-1223
VCF=<checkout>/data/input/users/public/antonkulaga.vcf
TEN="coronary lipidmetabolism vo2max superhuman thrombophilia cardio cancer pathogenic pharmgkb longevitymap"
NINETEEN="big_five_personality_snps bodybuilding cancer cardio coronary drug_response eyes_ears gut_liver_teeth lactose_tolerance lipidmetabolism longevitymap pathogenic pharmgkb skin_looks sleep_rhythm_quirks statin_response superhuman thrombophilia vo2max"
echo "commit $(git rev-parse --short HEAD) node $(hostname) cpus $SLURM_CPUS_PER_TASK cpu $(lscpu | grep 'Model name' | sed 's/.*: *//')"
uv run python -c "import just_dna_lite" >/dev/null 2>&1   # sync once, outside the timings
for set in ten nineteen; do
  [ $set = ten ] && mods=$TEN || mods=$NINETEEN
  args=""; for m in $mods; do args="$args -m just_dna_seq__$m"; done
  for rep in 1 2 3; do
    R=$B/$set-$rep; rm -rf $R; mkdir -p $R/input/bench $R/output $R/interim $R/dagster
    export JUST_DNA_PIPELINES_INPUT_DIR=$R/input JUST_DNA_PIPELINES_OUTPUT_DIR=$R/output JUST_DNA_PIPELINES_INTERIM_DIR=$R/interim DAGSTER_HOME=$R/dagster
    cp $VCF $R/input/bench/
    uv run pipelines install-defaults > $R/install.log 2>&1
    for mode in full warm; do
      /usr/bin/time -f "$set rep$rep $mode wall_s %e peak_rss_kb %M" uv run pipelines annotate $R/input/bench/antonkulaga.vcf --user bench $args > $R/$mode.log 2> $R/$mode.time || echo "$set rep$rep $mode FAILED"
      tail -1 $R/$mode.time
    done
  done
done
