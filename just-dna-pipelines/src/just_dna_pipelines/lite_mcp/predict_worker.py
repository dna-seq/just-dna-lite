"""The process that runs one prediction job: ``python -m just_dna_pipelines.lite_mcp.predict_worker <job_dir>``.

It executes ``predict_variant_effects_job`` for the job's sample in this process, as ``pipelines predict run``
does, under the run id the job recorded, so the run shows in the Dagster UI and ``/api/jobs/{id}`` follows its
steps. Like the annotation worker it waits while an earlier job is running (a prediction holds a CPU for many
minutes) and owns ``job.json`` from start to end. The report lands in the sample's ``reports/`` folder, where the
sample's report listing finds it; the job keeps its path as ``output_path``.
"""

from __future__ import annotations

import os
import sys
import traceback
from pathlib import Path

from dagster import DagsterInstance

from just_dna_pipelines.annotation.annotation_runner import ensure_dagster_home
from just_dna_pipelines.annotation.assets import user_vcf_partitions
from just_dna_pipelines.annotation.definitions import defs
from just_dna_pipelines.lite_mcp.jobs import JobRecord, read_job_at, save_job, utc_now
from just_dna_pipelines.lite_mcp.worker import _wait_for_turn
from just_dna_pipelines.predictions.run_config import (
    PREDICTION_ASSET,
    PREDICTION_JOB,
    prediction_run_config,
)
from just_dna_pipelines.runtime import load_env


def run_prediction(job_dir: Path, instance: DagsterInstance) -> JobRecord:
    """Run the job's prediction, recording each state change in its ``job.json``."""
    record = read_job_at(job_dir)
    if record.kind != "prediction" or record.prediction is None:
        raise ValueError(f"job {record.job_id} is not a prediction job")
    request = record.prediction
    sample = record.samples[0]
    record.status = "running"
    record.started_at = utc_now()
    sample.status = "running"
    sample.started_at = record.started_at
    save_job(record)

    if request.sample_id not in instance.get_dynamic_partitions(user_vcf_partitions.name):
        instance.add_dynamic_partitions(user_vcf_partitions.name, [request.sample_id])
    run_config = prediction_run_config(model_id=request.model_id, variant_set=request.variant_set,
                                       region=request.region, max_variants=request.max_variants)
    try:
        result = defs.resolve_job_def(PREDICTION_JOB).execute_in_process(
            run_config=run_config,
            instance=instance,
            run_id=sample.run_id,
            raise_on_error=False,
            tags={"dagster/partition": request.sample_id, "source": "api"},
        )
    except Exception as exc:  # noqa: BLE001 - config errors raise before a run exists; the job says why
        traceback.print_exc()
        sample.status = "failed"
        sample.error = f"{type(exc).__name__}: {exc}"
    else:
        if result.success:
            metadata = result.asset_materializations_for_node(PREDICTION_ASSET)[-1].metadata
            sample.status = "succeeded"
            record.output_path = str(metadata["report_path"].value)
        else:
            failures = [
                f"{event.step_key}: {event.event_specific_data.error.message.strip()}"
                for event in result.all_events
                if event.is_step_failure and event.event_specific_data is not None
            ]
            sample.status = "failed"
            sample.error = "; ".join(failures) or "run failed without a step failure event"
    sample.finished_at = utc_now()
    record.status = "succeeded" if sample.status == "succeeded" else "failed"
    record.error = sample.error
    record.finished_at = sample.finished_at
    save_job(record)
    return record


def main(job_dir: Path) -> int:
    load_env()
    ensure_dagster_home()
    record = read_job_at(job_dir)
    record.pid = os.getpid()
    save_job(record)
    if not _wait_for_turn(record, job_dir):
        record.status = "canceled"
        record.samples[0].status = "canceled"
        record.finished_at = utc_now()
        save_job(record)
        return 0
    run_prediction(job_dir, DagsterInstance.get())
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
