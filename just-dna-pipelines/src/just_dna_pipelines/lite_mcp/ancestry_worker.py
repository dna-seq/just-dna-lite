"""The process that runs one ancestry job: ``python -m just_dna_pipelines.lite_mcp.ancestry_worker <job_dir>``.

An ancestry job runs the named models (`ancestry.run_models`, RM23) for one sample or for each of a cohort's
people, each a Dagster run of ``compute_ancestry_job`` (``annotation.ancestry_assets``) whose id is on that person's
entry. A genome takes about a minute for the three models and many minutes with a mixture's bootstrap
intervals, hence a worker. It is also the process that downloads a model's published files when they are not on
this machine yet (`run_models(fetch_missing=True)`); the HTTP API's process never does. Like the other workers it
owns ``job.json``; each person is an entry, so one that fails names its reason and the rest go on. A model that gave
no answer for a person (``not_assessed``) is named in that person's entry with why, and makes the job ``partial``: it
did not compute everything it was asked for.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Optional

from dagster import DagsterInstance
from eliot import start_action

from just_dna_pipelines.annotation.ancestry_assets import ANCESTRY_ASSET, ANCESTRY_JOB, ancestry_run_config
from just_dna_pipelines.lite_mcp.dagster_run import end_job, open_instance, run_each_sample
from just_dna_pipelines.lite_mcp.jobs import JobRecord, read_job_at
from just_dna_pipelines.runtime import load_env


def run_ancestry(job_dir: Path, instance: Optional[DagsterInstance] = None) -> JobRecord:
    """Run the job's models for each of its samples, recording each state change in its ``job.json``."""
    record = read_job_at(job_dir)
    if record.kind != "ancestry" or record.ancestry is None:
        raise ValueError(f"job {record.job_id} is not an ancestry job")
    request = record.ancestry
    run_configs = [
        ancestry_run_config(request.model_ids, folder, intervals=request.intervals, species=species, declared_build=declared)
        for folder, species, declared in zip(request.sample_dirs, request.species, request.declared_builds, strict=True)
    ]
    with start_action(action_type="ancestry_worker:run", job_id=record.job_id, models=request.model_ids):
        run_each_sample(record, instance or open_instance(), job=ANCESTRY_JOB, asset=ANCESTRY_ASSET,
                        run_configs=run_configs, read_first=True)
        return end_job(record)


def main(job_dir: Path) -> int:
    load_env()
    run_ancestry(job_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
