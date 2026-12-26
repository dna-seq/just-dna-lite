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

from just_dna_pipelines.annotation.annotation_runner import (
    ensure_dagster_home,
    failure_reason,
    normalize_config,
    sample_run_lock,
)
from just_dna_pipelines.annotation.assets import user_vcf_partitions
from just_dna_pipelines.annotation.definitions import defs
from just_dna_pipelines.annotation.normalization import NORMALIZED_PARQUET_NAME
from just_dna_pipelines.annotation.resources import get_user_output_dir
from just_dna_pipelines.annotation.run_progress import (
    SHORTFALL_KEY,
    ProgressListener,
    collect_answer,
    listen_to_progress,
)
from just_dna_pipelines.annotation.species_assemblies import species_in_file
from just_dna_pipelines.lite_mcp.jobs import JobRecord, Progress, SampleRun, cancel_marker, job_dir_of, save_job, utc_now
from just_dna_pipelines.lite_mcp.samples import SampleDetailsChange, read_details, write_details
from just_dna_pipelines.lite_mcp.worker import SampleResolutionError, resolve_sample
from just_dna_pipelines.species import SPECIES_BY_ID


#: Reading a file: the first step of every analysis, and a job of its own after an upload.
NORMALIZE_JOB = "normalize_vcf_job"
NORMALIZE_ASSET = "user_vcf_normalized"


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
    """What the step itself raised, under Dagster's wrapper: the description of a `Failure`, else the exception's words
    (``annotation_runner.failure_reason``)."""
    data = event.step_failure_data
    if data.user_failure_data is not None and data.user_failure_data.description:
        return data.user_failure_data.description
    if data.error is None:
        return f"{event.step_key} failed without an error"
    return failure_reason(data.error)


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


def is_read(sample_id: str) -> bool:
    """Whether the sample's file has been read: its normalized parquet, which every analysis works on, is there."""
    return (get_user_output_dir() / sample_id / NORMALIZED_PARQUET_NAME).is_file()


def read_file(record: JobRecord, sample: SampleRun, instance: DagsterInstance) -> RunOutcome:
    """Read the sample's file (``normalize_vcf_job``) under the run id on its entry. It holds the sample's lock, as an
    annotation does, so the two never write one sample at the same time."""
    sample_id = sample.sample_id or sample.requested
    try:
        vcf, _, details = resolve_sample(sample_id, record.request.user)
    except SampleResolutionError:
        return RunOutcome(run_id=None, status="failed", error="its genome file is not on this machine")
    if not read_details(sample_id).species and (named := species_in_file(vcf)) is not None:
        # The header names a dog's assembly and nobody said it is a dog: the app says it, instead of refusing the file
        # and sending the person away to set the species.
        write_details(sample_id, SampleDetailsChange(species=SPECIES_BY_ID[named].scientific_name))

    def step(done: int, total: int, doing: Optional[str]) -> None:
        sample.progress = Progress(done=done, total=total, unit="steps", doing=doing)
        save_job(record)

    with sample_run_lock(get_user_output_dir() / sample_id), listen_to_progress(step):
        return execute_run(record, instance, job=NORMALIZE_JOB, asset=NORMALIZE_ASSET, partitions=user_vcf_partitions,
                           partition_key=sample_id, run_id=sample.run_id or str(uuid.uuid4()),
                           run_config={"ops": {NORMALIZE_ASSET: normalize_config(vcf, details.get("sex"))}})


def read_file_first(record: JobRecord, sample: SampleRun, instance: DagsterInstance) -> Optional[RunOutcome]:
    """Read the sample's file when nothing has read it yet, so an analysis started right after an upload runs instead of
    sending the person away to "annotate it first" (Anton, 2026-12-26). A run of its own, on the entry while it goes.
    None when the file is read by now; else how the reading ended, which is how the sample's work ends."""
    if is_read(sample.sample_id or sample.requested):
        return None
    sample.status, sample.run_id, sample.note = "preparing", str(uuid.uuid4()), "Its file had not been read yet: it was read first."
    save_job(record)
    outcome = read_file(record, sample, instance)
    sample.progress = None      # the steps of the reading; the analysis counts its own units
    if outcome.status == "succeeded":
        return None
    sample.note = None
    return outcome.model_copy(update={"error": f"Its file could not be read: {outcome.error}"} if outcome.error else {})


def run_each_sample(record: JobRecord, instance: DagsterInstance, *, job: str, asset: str,
                    run_configs: Sequence[dict[str, Any]],
                    listener: Optional[Callable[[SampleRun], ProgressListener]] = None,
                    read_first: bool = False) -> None:
    """One run of *job* per sample the job works on, in order. *run_configs* has one entry per sample that is not
    ``skipped``. *listener* gives what hears a sample's progress. With *read_first* a sample whose file nothing has read
    yet is read before its run (:func:`read_file_first`)."""
    samples = [s for s in record.samples if s.status != "skipped"]
    configs = {id(s): config for s, config in zip(samples, run_configs, strict=True)}

    def work(sample: SampleRun) -> RunOutcome:
        if read_first and (unread := read_file_first(record, sample, instance)) is not None:
            return unread
        sample.status, sample.run_id = "running", str(uuid.uuid4())
        save_job(record)
        with listen_to_progress(listener(sample)) if listener is not None else nullcontext():
            return execute_run(record, instance, job=job, asset=asset, partitions=user_vcf_partitions,
                               partition_key=sample.sample_id or sample.requested, run_config=configs[id(sample)],
                               run_id=sample.run_id)

    work_through(record, work)


def work_through(record: JobRecord, work: Callable[[SampleRun], RunOutcome]) -> None:
    """Do *work* for each sample in order, recording each state change in ``job.json``: a member skipped when the job
    was made keeps its entry and reason, and one person's failure does not stop the others. The job's own outcome is set
    on *record* and saved by :func:`end_job`, which the caller calls once the record is complete."""
    record.status = "running"
    record.started_at = utc_now()
    save_job(record)
    samples = [s for s in record.samples if s.status != "skipped"]
    for sample in samples:
        if cancel_marker(job_dir_of(record)).exists():
            sample.status = "canceled"
            continue
        sample.status = "running"
        sample.started_at = utc_now()
        sample.run_id = str(uuid.uuid4())
        save_job(record)
        outcome = work(sample)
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
