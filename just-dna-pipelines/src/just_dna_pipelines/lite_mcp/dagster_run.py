"""Executing one Dagster job in a job's worker, and putting how it ended into the job's record.

The scoring, ancestry, relatedness, VCF export and module build workers share this, and so do the commands that run one
of these jobs without a job record (``pipelines ancestry run``, ``pipelines kinship pairs``). A run gets its id before it
starts, so ``job.json`` names it while it goes on and the runs tab links it; a run that was never made is named
nowhere, or the link would open a page that does not exist. A person's entry carries that person's run, and the job
itself the run it makes for everyone (or for a module).

**A stop** (``server.cancel_job``) marks the job's folder, asks Dagster to cancel the run and terminates this process.
Dagster catches the signal while a step runs and ends the run, and control comes back here with the run not
successful: with the folder marked, that is ``canceled``, not a failure.
"""

from __future__ import annotations

import traceback
import uuid
from collections.abc import Callable, Sequence
from contextlib import nullcontext
from typing import Any, Literal, Optional

from dagster import DagsterEvent, DagsterInstance, DynamicPartitionsDefinition
from pydantic import BaseModel, Field

from just_dna_pipelines.annotation.annotation_runner import ensure_dagster_home
from just_dna_pipelines.annotation.assets import user_vcf_partitions
from just_dna_pipelines.annotation.definitions import defs
from just_dna_pipelines.annotation.run_progress import (
    SHORTFALL_KEY,
    ProgressListener,
    collect_answer,
    listen_to_progress,
)
from just_dna_pipelines.lite_mcp.jobs import JobRecord, SampleRun, cancel_marker, job_dir_of, save_job, utc_now


class RunOutcome(BaseModel):
    """How one Dagster run ended."""

    run_id: Optional[str] = Field(description="None when no run was made")
    status: Literal["succeeded", "failed", "canceled"]
    error: Optional[str] = None
    metadata: dict[str, Any] = Field(default_factory=dict, description="The asset's materialization, plain values")


def open_instance() -> DagsterInstance:
    ensure_dagster_home()
    return DagsterInstance.get()


def failure_words(event: DagsterEvent) -> str:
    """What the step itself raised, under Dagster's wrapper: the description of a `Failure`, else
    ``ClassName: message``."""
    data = event.step_failure_data
    if data.user_failure_data is not None and data.user_failure_data.description:
        return data.user_failure_data.description
    if data.error is None:
        return f"{event.step_key} failed without an error"
    raised = data.error.cause or data.error
    name, separator, message = raised.message.strip().partition(": ")
    return f"{name.rpartition('.')[2]}{separator}{message}"


def execute_run(record: Optional[JobRecord], instance: DagsterInstance, *, job: str, asset: str,
                partitions: DynamicPartitionsDefinition, partition_key: str, run_config: dict[str, Any],
                run_id: str) -> RunOutcome:
    """Execute *job* for *partition_key* in this process under *run_id*. Never raises: a run that could not be made
    (a refused config) is ``failed`` with the reason and no run id. *record* is None for a command, which has no job."""
    try:
        if not instance.has_dynamic_partition(partitions.name, partition_key):
            instance.add_dynamic_partitions(partitions.name, [partition_key])
        result = defs.resolve_job_def(job).execute_in_process(
            run_config=run_config,
            instance=instance,
            run_id=run_id,
            raise_on_error=False,
            tags={"dagster/partition": partition_key, "source": "api" if record is not None else "cli"},
        )
    except Exception as exc:  # noqa: BLE001 - raised before or around the run; the job says why
        traceback.print_exc()
        return RunOutcome(run_id=run_id if instance.get_run_by_id(run_id) is not None else None, status="failed",
                          error=f"{type(exc).__name__}: {exc}")
    if result.success:
        metadata = result.asset_materializations_for_node(asset)[-1].metadata
        return RunOutcome(run_id=run_id, status="succeeded", metadata={key: value.value for key, value in metadata.items()})
    if record is not None and cancel_marker(job_dir_of(record)).exists():
        return RunOutcome(run_id=run_id, status="canceled")
    failures = [failure_words(event) for event in result.all_events if event.is_step_failure]
    return RunOutcome(run_id=run_id, status="failed", error="; ".join(failures) or "run failed without a step failure event")


def run_each_sample(record: JobRecord, instance: DagsterInstance, *, job: str, asset: str,
                    run_configs: Sequence[dict[str, Any]],
                    listener: Optional[Callable[[SampleRun], ProgressListener]] = None) -> None:
    """One run per sample the job works on, in order, recording each state change in ``job.json``. *run_configs* has
    one entry per sample that is not ``skipped``: a member skipped when the job was made keeps its entry and reason.
    One person's failure does not stop the others. *listener* gives what hears a sample's progress. The job's own
    outcome is set on *record* and saved by :func:`end_job`, which the caller calls once the record is complete."""
    record.status = "running"
    record.started_at = utc_now()
    save_job(record)
    samples = [s for s in record.samples if s.status != "skipped"]
    for sample, run_config in zip(samples, run_configs, strict=True):
        if cancel_marker(job_dir_of(record)).exists():
            sample.status = "canceled"
            continue
        sample.status = "running"
        sample.started_at = utc_now()
        sample.run_id = str(uuid.uuid4())
        save_job(record)
        with listen_to_progress(listener(sample)) if listener is not None else nullcontext():
            outcome = execute_run(record, instance, job=job, asset=asset, partitions=user_vcf_partitions,
                                  partition_key=sample.sample_id or sample.requested, run_config=run_config,
                                  run_id=sample.run_id)
        # A run that did its work but not all of it says what is missing, and the entry carries it.
        sample.run_id, sample.status = outcome.run_id, outcome.status
        sample.error = outcome.error or outcome.metadata.get(SHORTFALL_KEY)
        sample.finished_at = utc_now()
        save_job(record)

    outcomes = {s.status for s in samples}
    if outcomes == {"succeeded"}:
        # Something asked for that is missing (a score, a model's answer), or a member skipped from the start, makes
        # the job partial, not a success (the review, 2026-12-22): it did not do everything it was asked for.
        record.status = "partial" if any(s.error for s in record.samples) else "succeeded"
    elif "succeeded" in outcomes:
        record.status = "partial"
    elif "canceled" in outcomes:
        record.status = "canceled"
    else:
        record.status = "failed"
        record.error = "; ".join(f"{s.requested}: {s.error}" for s in record.samples if s.error)


def end_job(record: JobRecord) -> JobRecord:
    """Save the job as ended, in one write: whoever follows it stops reading at the first ended state it sees."""
    record.finished_at = utc_now()
    save_job(record)
    return record


def run_for_command(*, job: str, asset: str, partitions: DynamicPartitionsDefinition, partition_key: str,
                    run_config: dict[str, Any]) -> tuple[RunOutcome, Any]:
    """Execute *job* for a command that prints its answer: how the run ended, and what the step handed over
    (`run_progress.give_answer`), None when it came to nothing. It takes no turn in the queue, as `annotate` does not."""
    with collect_answer() as answers:
        outcome = execute_run(None, open_instance(), job=job, asset=asset, partitions=partitions,
                              partition_key=partition_key, run_config=run_config, run_id=str(uuid.uuid4()))
    return outcome, answers[-1] if answers else None
