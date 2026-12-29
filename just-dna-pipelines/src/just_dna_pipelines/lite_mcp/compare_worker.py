"""The process that runs one comparison job: ``python -m just_dna_pipelines.lite_mcp.compare_worker <job_dir>``.

It executes ``compare_samples_job`` (RM20, ``annotation.compare_assets``) in this process under the run id the job
recorded, as the prediction worker does, so the comparison is a run in the Dagster UI with its asset, its log and its
resource use. A comparison is one run for all its samples: the run id is the job's own, not a sample's.

It builds each member's report view model with Polars, minutes on real genomes, so it never runs in the process that
started it (the API or the MCP server). It waits its turn like every heavy job (``lite_mcp.turn``) and owns
``job.json`` from start to end.

A member nothing was run on yet is annotated first. Members annotated with different versions of a module are brought to the installed ones first
(``lite_mcp.version_settling``): each outdated one is annotated again in this process, a Dagster run of its own on its
sample's entry. A difference that cannot be settled that way (the genome's file or a module is gone) never fails the
job: the members are compared as they are, the entry's ``note`` says why, and the page marks the module.
"""

from __future__ import annotations

import sys
import traceback
import uuid
from pathlib import Path
from typing import Optional

from dagster import DagsterInstance

from just_dna_pipelines.annotation.annotation_runner import ensure_dagster_home
from just_dna_pipelines.annotation.compare_assets import (
    COMPARISON_ASSET,
    COMPARISON_JOB,
    comparison_partition_key,
    comparison_run_config,
    user_comparison_partitions,
)
from just_dna_pipelines.annotation.definitions import defs
from just_dna_pipelines.annotation.run_progress import listen_to_progress, step_stats
from just_dna_pipelines.lite_mcp.dagster_run import failure_words
from just_dna_pipelines.lite_mcp.jobs import JobRecord, SampleRun, progress_of, read_job_at, save_job, utc_now
from just_dna_pipelines.lite_mcp.version_settling import Settled, settle_versions
from just_dna_pipelines.runtime import load_env


def update_samples(record: JobRecord, instance: DagsterInstance) -> Optional[str]:
    """Bring everyone to the same module versions, noting on each sample's entry what was done. Returns why the
    comparison cannot go on (an annotation that failed), else None."""
    annotated: Optional[SampleRun] = None     # whose annotation is going on: what it reports is about them

    def note(i: int, entry: Settled) -> None:
        nonlocal annotated
        annotated = sample = record.samples[i]
        which = f" ({entry.place} of {entry.needed} people)" if entry.needed > 1 else ""
        record.step = f"Annotating {record.comparison.labels[i]} first{which}"
        sample.note, sample.run_id, sample.error = entry.note, entry.run_id, entry.error
        if entry.outcome is not None:
            sample.outcome, sample.steps, sample.progress = entry.outcome, entry.outcome.steps, None
        save_job(record)

    def heard(done: int, total: int, unit: str, doing: Optional[str] = None) -> None:
        if annotated is not None:
            progress_of(record, annotated)(done, total, unit, doing)

    request = record.comparison
    with listen_to_progress(heard):
        settled = settle_versions([s.sample_id or s.requested for s in record.samples],
                                  [Path(d) for d in request.sample_dirs], request.user, instance, note)
    failed = [f"{request.labels[i]} could not be annotated with the installed modules: {entry.error}"
              for i, entry in settled.items() if entry.error]
    return failed[0] if failed else None


def run_comparison(job_dir: Path, instance: DagsterInstance) -> JobRecord:
    """Run the job's comparison, recording each state change in its ``job.json``."""
    record = read_job_at(job_dir)
    if record.kind != "comparison" or record.comparison is None:
        raise ValueError(f"job {record.job_id} is not a comparison job")
    request = record.comparison
    record.status = "running"
    record.started_at = utc_now()
    for sample in record.samples:
        sample.status = "running"
        sample.started_at = record.started_at
    save_job(record)

    refused: Optional[str] = None
    if not request.allow_mismatch:
        try:
            refused = update_samples(record, instance)
        except Exception as exc:  # noqa: BLE001 - the job must end with the reason, never stay "running"
            traceback.print_exc()
            refused = f"The samples could not be brought to the same module versions: {type(exc).__name__}: {exc}"
    if refused is None:
        _compare(record, instance)
    else:
        record.status = "failed"
        record.error = refused

    record.finished_at = utc_now()
    for sample in record.samples:
        sample.status = "succeeded" if record.status == "succeeded" else "failed"
        sample.finished_at = record.finished_at
    save_job(record)
    return record


def _compare(record: JobRecord, instance: DagsterInstance) -> None:
    """Execute the comparison's Dagster job and put its outcome on *record*. Versions are settled by now: one that
    still differs is marked in its section of the page, never an error."""
    request = record.comparison
    record.run_id = str(uuid.uuid4())
    writing = f"Writing the report of {len(request.labels)} people"
    record.step = writing
    save_job(record)

    def heard(done: int, total: int, unit: str, doing: Optional[str] = None) -> None:
        if unit == "people":  # the run is everyone's, so how far it is stands in the job's step
            record.step = f"{writing}: {done} of {total} read, now {doing}"
            save_job(record)

    partition_key = comparison_partition_key(request.user, [s.sample_id or s.requested for s in record.samples])
    try:
        if not instance.has_dynamic_partition(user_comparison_partitions.name, partition_key):
            instance.add_dynamic_partitions(user_comparison_partitions.name, [partition_key])
        with listen_to_progress(heard):
            result = defs.resolve_job_def(COMPARISON_JOB).execute_in_process(
                run_config=comparison_run_config(request.sample_dirs, request.labels, request.out_dir, request.user),
                instance=instance,
                run_id=record.run_id,
                raise_on_error=False,
                tags={"dagster/partition": partition_key, "source": "api"},
            )
    except Exception as exc:  # noqa: BLE001 - a config error raises before a run exists; the job says why
        traceback.print_exc()
        record.status = "failed"
        record.error = f"{type(exc).__name__}: {exc}"
        if instance.get_run_by_id(record.run_id) is None:
            record.run_id = None  # no run was made: name none, or the link opens a page that does not exist
    else:
        if result.success:
            metadata = result.asset_materializations_for_node(COMPARISON_ASSET)[-1].metadata
            record.status, record.steps = "succeeded", step_stats(result.all_events)
            record.output_path = str(metadata["report_path"].value)
        else:
            failures = [failure_words(event) for event in result.all_events if event.is_step_failure]
            record.status = "failed"
            record.error = "; ".join(failures) or "run failed without a step failure event"


def main(job_dir: Path) -> int:
    load_env()
    ensure_dagster_home()
    run_comparison(job_dir, DagsterInstance.get())
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
