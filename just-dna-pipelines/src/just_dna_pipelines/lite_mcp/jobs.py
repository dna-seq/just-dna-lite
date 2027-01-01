"""Background jobs (file readings, annotations, comparisons, downloads, scores, predictions, module builds) that outlive the
session that started them.

A job is a directory under ``data/interim/lite_mcp/jobs/{job_id}/`` holding ``job.json`` and the
worker's log. The server writes ``job.json`` once, then spawns a worker process
(``python -m just_dna_pipelines.lite_mcp.worker <job_dir>``) that owns the file until it exits.
Nothing lives in the server's memory, so a stdio server restarted by the next Claude Code or Cursor
session can still report on a job the previous one started, and the Dagster run it produced is in
the shared ``DAGSTER_HOME`` either way.

The worker is a fresh interpreter started with ``sys.executable -m`` — never a fork of this
process, which has already used Polars (see "Process Model & Fork Safety" in AGENTS.md), and never
a console-script wrapper (locked-down Windows refuses to execute those).

**One queue for heavy jobs** (Anton, 2026-12-25: scores "should be managed somehow ... to avoid running hundreds of
PRS-es together to overflow memory"). Every worker is started through `lite_mcp.turn`, a process that imports nothing
heavy, waits for the job's turn and only then imports and runs the worker module: a job of a kind in `HEAVY_KINDS`
starts only when fewer than `max_heavy_jobs()` (`JUST_DNA_MAX_HEAVY_JOBS`, default 1) heavy jobs are ahead of it, in
creation order, and until then stays `queued` with its place in ``job.json`` (`queue_position`, `queued_behind`).
The rule, the index of active jobs and the test of whose process a pid is live in `lite_mcp.turn`, on plain JSON;
this module is the typed side of the same records. Measured on a whole genome: one batch of polygenic scores peaks
near 3 GB however many ids it holds, and two side by side take that each and run 2.2 times slower each.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal, Mapping, Optional

import psutil
from pydantic import BaseModel, Field, model_validator

from just_dna_pipelines.annotation.annotation_runner import AnnotationOutcome
from just_dna_pipelines.annotation.resources import get_workspace_root
from just_dna_pipelines.annotation.run_progress import ProgressListener, StepStats
from just_dna_pipelines.lite_mcp import turn
from just_dna_pipelines.lite_mcp.catalog import lite_mcp_dir
from just_dna_pipelines.prs_files import ScoreBasis
from just_dna_pipelines.lite_mcp.turn import (  # noqa: F401 - the queue's settings, named from here too
    HEAVY_KINDS,
    MAX_HEAVY_JOBS_ENV,
    POLL_SECONDS_ENV,
    SPAWN_GRACE_SECONDS,
    max_heavy_jobs,
)

JobStatus = Literal["queued", "running", "succeeded", "partial", "failed", "canceled"]
SampleStatus = Literal["queued", "preparing", "running", "succeeded", "failed", "canceled", "skipped"]
ACTIVE = turn.ACTIVE
TURN_MODULE = "just_dna_pipelines.lite_mcp.turn"
WORKER_MODULE = "just_dna_pipelines.lite_mcp.worker"
COMPARE_WORKER_MODULE = "just_dna_pipelines.lite_mcp.compare_worker"
DOWNLOAD_WORKER_MODULE = "just_dna_pipelines.lite_mcp.download_worker"
PRS_WORKER_MODULE = "just_dna_pipelines.lite_mcp.prs_worker"
ANCESTRY_WORKER_MODULE = "just_dna_pipelines.lite_mcp.ancestry_worker"
KINSHIP_WORKER_MODULE = "just_dna_pipelines.lite_mcp.kinship_worker"
PREDICTION_WORKER_MODULE = "just_dna_pipelines.lite_mcp.predict_worker"
MODULE_BUILD_WORKER_MODULE = "just_dna_pipelines.lite_mcp.module_build_worker"
VCF_EXPORT_WORKER_MODULE = "just_dna_pipelines.lite_mcp.vcf_export_worker"
NORMALIZE_WORKER_MODULE = "just_dna_pipelines.lite_mcp.normalize_worker"
CONVERSION_DATA_WORKER_MODULE = "just_dna_pipelines.lite_mcp.conversion_data_worker"
JobKind = Literal["annotation", "comparison", "download", "prs", "prediction", "module_build", "vcf_export", "ancestry", "kinship",
                  "normalize", "conversion_data"]


class Progress(BaseModel):
    """How far a sample's work has come, in whole units: a PRS job's ids settled out of the ids asked, an annotation's
    modules read, the steps of a normalization done out of all."""

    done: int = Field(ge=0)
    total: int = Field(ge=0)
    unit: str = "scores"
    doing: Optional[str] = Field(None, description="What is being done now: the step of a normalization, the module being read")


class SampleRun(BaseModel):
    requested: str = Field(description="The sample as the caller named it: id, alias, or VCF path")
    sample_id: Optional[str] = None
    status: SampleStatus = "queued"
    run_id: Optional[str] = Field(None, description="This sample's Dagster run, its id fixed before the run starts; "
                                  "None while its work has not started, and where the job is one run for everyone")
    outcome: Optional[AnnotationOutcome] = None
    error: Optional[str] = None
    note: Optional[str] = Field(None, description="What the job did for this sample beyond what was asked, or could "
                                "not: a comparison that annotated it again first says so here")
    started_at: Optional[str] = None
    finished_at: Optional[str] = None
    progress: Optional[Progress] = Field(None, description="How far this sample's run has come: score ids settled "
                                         "(cached, scored or found unscorable), modules read, a normalization's steps")
    steps: list[StepStats] = Field(default_factory=list, description="What Dagster recorded of its run's finished steps")


class JobRequest(BaseModel):
    samples: list[str]
    modules: list[str]
    user: str = "local"
    ensembl: bool = False
    reuse_normalized: bool = True
    # PGS Catalog scores each sample's report computes (RM16); a job written before this field reads as none.
    pgs_ids: list[str] = []
    # For a VCF of several samples: which sample column each requested sample reads, keyed as in `samples`.
    vcf_samples: dict[str, str] = {}


class ComparisonRequest(BaseModel):
    """What a comparison job runs: ``compare_samples_job`` (RM20, ``annotation.compare_assets``) over these sample
    folders, one label each."""

    sample_dirs: list[str] = Field(min_length=2)
    labels: list[str] = Field(min_length=2)
    out_dir: str
    user: str = Field(description="The user whose comparisons folder receives the report")
    allow_mismatch: bool = Field(False, description="Compare the annotations as they are, even where module versions "
                                 "differ; otherwise outdated samples are annotated again first")


class DownloadRequest(BaseModel):
    """What a download job fetches, placed in ``user``'s input folder: configured public genomes by alias, or the VCF
    of one Zenodo record a person named (``zenodo_url``, canonical; its entry's sample id is known once the record
    is read)."""

    user: str
    aliases: list[str] = Field(default_factory=list,
                               description="One alias per genome (resources.default_sample_aliases)")
    zenodo_url: Optional[str] = Field(None, description="https://zenodo.org/records/<id>: import its VCF")
    species: str = Field("", description="A Zenodo import's species, saved on the sample before its file is read")

    @model_validator(mode="after")
    def _one_source(self) -> "DownloadRequest":
        if bool(self.aliases) == bool(self.zenodo_url):
            raise ValueError("A download names configured genomes (aliases) or one Zenodo record, not both or neither")
        return self


class PrsRequest(BaseModel):
    """What a PRS job scores: PGS Catalog ids, for each sample folder (a cohort's people), in order."""

    user: str
    pgs_ids: list[str] = Field(min_length=1)
    sample_dirs: list[str] = Field(min_length=1, description="One folder per sample the job scores, in order; a "
                                   "sample skipped from the start (its entry says why) has none")
    basis: ScoreBasis = Field(default_factory=ScoreBasis, description="The reference group and the reading of missing "
                              "positions somebody chose; the default otherwise")


class AncestryRequest(BaseModel):
    """What an ancestry job runs (``ancestry.run_models``): these models for each sample folder, in order (RM23)."""

    user: str
    model_ids: list[str] = Field(min_length=1)
    intervals: bool = Field(False, description="Bootstrap intervals for a mixture (minutes a genome)")
    sample_dirs: list[str] = Field(description="One folder per sample the job runs, in order; a sample skipped "
                                   "from the start (its entry says why) has none")
    species: list[Optional[str]] = Field(description="Each run sample's species text, in step with sample_dirs")
    declared_builds: list[Optional[str]] = Field(description="Each run sample's declared build, in step with sample_dirs")


class KinshipRequest(BaseModel):
    """What a kinship job estimates (``kinship.cohort_kinship``): every pair of these sample folders, in order."""

    user: str
    cohort_id: str = ""
    force: bool = Field(False, description="Estimate again the pairs already stored for these files")
    sample_ids: list[str] = Field(description="The members the job reads (prepared ones), in order")
    sample_dirs: list[str] = Field(description="Their folders, in step with sample_ids")
    species: list[Optional[str]] = Field(description="Each one's species text, in step with sample_ids")


class PredictionRequest(BaseModel):
    """What a prediction job runs: ``predict_variant_effects_job`` for one sample (``predictions.run_config``)."""

    user: str
    sample_id: str = Field(description="user/sample, the Dagster partition")
    model_id: str
    variant_set: Literal["annotated", "region"] = "annotated"
    region: Optional[str] = None
    max_variants: int = Field(ge=1)


class ModuleBuildRequest(BaseModel):
    """What a module build job compiles and registers (``module_registry.register_custom_module``)."""

    spec_dir: str = Field(description="The uploaded spec, extracted under the job's own directory")
    module_name: str


class VcfExportRequest(BaseModel):
    """What a VCF export job writes (``vcf_export_logic.export_sample_vcfs``, the ``user_vcf_exports`` asset's files)."""

    user: str
    sample_id: str = Field(description="user/sample")
    modules: Optional[list[str]] = None
    compression: Literal["gz", "bgz", "none"] = "gz"
    combined: bool = True


class JobRecord(BaseModel):
    job_id: str
    kind: JobKind = "annotation"
    status: JobStatus = "queued"
    request: JobRequest
    samples: list[SampleRun]
    created_at: str
    started_at: Optional[str] = None
    finished_at: Optional[str] = None
    pid: Optional[int] = None
    pid_started: Optional[float] = Field(
        None, description="When the worker process started (psutil's create_time): with the pid it names our "
                          "worker, where the pid alone may by now be another program's")
    error: Optional[str] = None
    log_path: str
    run_id: Optional[str] = Field(
        None, description="The Dagster run of a job that is one run for everything it does (a comparison, kinship, a "
                          "module build), set as the run starts; the other kinds have one per sample, on its entry")
    comparison: Optional[ComparisonRequest] = Field(None, description="Set on a comparison job")
    download: Optional[DownloadRequest] = Field(None, description="Set on a download job")
    prs: Optional[PrsRequest] = Field(None, description="Set on a PRS job")
    ancestry: Optional[AncestryRequest] = Field(None, description="Set on an ancestry job")
    kinship: Optional[KinshipRequest] = Field(None, description="Set on a kinship job")
    prediction: Optional[PredictionRequest] = Field(None, description="Set on a prediction job")
    module_build: Optional[ModuleBuildRequest] = Field(None, description="Set on a module build job")
    vcf_export: Optional[VcfExportRequest] = Field(None, description="Set on a VCF export job")
    step: Optional[str] = Field(
        None, description="What the worker is doing now, in words for the person waiting, where the samples' own states "
                          "do not say it: a comparison annotating somebody first, or writing the report")
    steps: list[StepStats] = Field(default_factory=list, description="The finished steps of the job's own run (`run_id`)")
    output_path: Optional[str] = Field(
        None, description="A comparison's or a prediction's report, a built module's directory, or a VCF export's "
                          "folder, once written")
    queue_position: Optional[int] = Field(
        None, description="While the job waits for a heavy-job slot: 1 when it is the next to start. None once it "
                          "runs or ends, and for a kind that never waits")
    queued_behind: list[str] = Field(default_factory=list,
                                     description="The jobs it waits for, in the order they started or will start")


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def jobs_dir() -> Path:
    return lite_mcp_dir() / "jobs"


def job_dir(job_id: str) -> Path:
    if not job_id or "/" in job_id or "\\" in job_id or job_id.startswith("."):
        raise ValueError(f"{job_id!r} is not a job id")
    return jobs_dir() / job_id


def job_file(directory: Path) -> Path:
    return directory / "job.json"


def job_dir_of(record: JobRecord) -> Path:
    return Path(record.log_path).parent


def results_dir(job_directory: Path, partition_key: str) -> Path:
    """A job's own copy of one sample's module outputs (``user__sample``)."""
    return job_directory / "results" / partition_key.replace("/", "__")


def cancel_marker(directory: Path) -> Path:
    return directory / "cancel"


def pid_file(directory: Path) -> Path:
    """Written by the server right after spawning, so a worker that dies at import is still detected."""
    return directory / "worker.pid"


def worker_pid(record: JobRecord) -> Optional[int]:
    return turn.worker_identity(job_dir(record.job_id), record.model_dump(mode="json"))[0]


def read_job(job_id: str) -> JobRecord:
    path = job_file(job_dir(job_id))
    if not path.exists():
        raise KeyError(f"no job {job_id!r}")
    return JobRecord.model_validate_json(path.read_text(encoding="utf-8"))


def read_job_at(directory: Path) -> JobRecord:
    return JobRecord.model_validate_json(job_file(directory).read_text(encoding="utf-8"))


def save_job(record: JobRecord) -> None:
    """Write the record and keep the index of active jobs in step with its status (`turn.write_record`)."""
    turn.write_record(job_dir(record.job_id), record.model_dump(mode="json"))


def worker_alive(record: JobRecord) -> bool:
    """Whether the job's own worker process is running (`turn.worker_alive`: the pid and when it started)."""
    return turn.worker_alive(job_dir(record.job_id), record.model_dump(mode="json"))


def reconcile(record: JobRecord) -> JobRecord:
    """Mark a job whose worker died without finishing as failed, rather than running forever (`turn.reconcile`)."""
    if record.status not in ACTIVE:
        return record
    return JobRecord.model_validate(turn.reconcile(job_dir(record.job_id)))


def list_jobs(limit: int = 20) -> list[JobRecord]:
    root = jobs_dir()
    if not root.is_dir():
        return []
    records = [read_job_at(d) for d in root.iterdir() if job_file(d).exists()]
    records.sort(key=lambda r: r.created_at, reverse=True)
    return [reconcile(r) for r in records[:limit]]


def progress_of(record: JobRecord, sample: SampleRun) -> ProgressListener:
    """A listener (`run_progress.listen_to_progress`) that keeps what a sample's run reports in ``job.json``."""
    def write(done: int, total: int, unit: str, doing: Optional[str] = None) -> None:
        sample.progress = Progress(done=done, total=total, unit=unit, doing=doing)
        save_job(record)
    return write


def active_jobs() -> list[JobRecord]:
    """Every queued or running job, from the index of active jobs: all of them, however many, and without reading
    the records of finished ones."""
    root = jobs_dir()
    if not root.is_dir():
        return []
    records = [JobRecord.model_validate(record) for _, record in turn.active_records(root)]
    return sorted(records, key=lambda r: r.created_at, reverse=True)


def heavy_jobs_ahead(record: JobRecord) -> list[JobRecord]:
    """The heavy jobs *record* waits for, in order (`turn.jobs_ahead`)."""
    return [read_job(job_id) for job_id in turn.jobs_ahead(job_dir(record.job_id), record.model_dump(mode="json"))]


def take_turn(job_directory: Path) -> bool:
    """Wait for the job's turn in this process (`turn.take_turn`, what a spawned worker does before it imports
    anything heavy). False when the job was cancelled while it waited."""
    return turn.take_turn(job_directory)


def _detached_kwargs() -> dict[str, object]:
    """Keep the worker out of the server's process group, so the server exiting does not kill it."""
    if sys.platform == "win32":
        return {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
    return {"start_new_session": True}


def _new_job_dir() -> tuple[str, Path]:
    job_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:8]
    directory = job_dir(job_id)
    directory.mkdir(parents=True, exist_ok=False)
    return job_id, directory


def _spawn_worker(record: JobRecord, worker_module: str) -> JobRecord:
    """Start the job's worker detached, logging to the job's log; returns immediately. The process is
    ``python -m just_dna_pipelines.lite_mcp.turn <worker_module> <job_dir>``: it waits for the job's turn holding
    almost nothing, then imports and runs *worker_module* in itself."""
    directory = job_dir(record.job_id)
    try:
        with Path(record.log_path).open("ab") as log:
            proc = subprocess.Popen(
                [sys.executable, "-m", TURN_MODULE, worker_module, str(directory)],
                cwd=str(get_workspace_root()),
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                env={**os.environ, "PYTHONUNBUFFERED": "1"},
                **_detached_kwargs(),
            )
    except OSError as exc:  # no worker will own job.json: say so, or the job reads "queued" for ever
        failed = record.model_copy(update={"status": "failed", "finished_at": utc_now(),
                                           "error": f"The worker could not start: {type(exc).__name__}: {exc}"})
        save_job(failed)
        raise
    # job.json belongs to the worker from here on; the pid goes in a file of its own.
    # With the pid goes the moment the process started: together they name our worker, the pid alone does not.
    started = turn.process_started(proc.pid)
    pid_file(directory).write_text(f"{proc.pid} {started}" if started is not None else str(proc.pid))
    return record.model_copy(update={"pid": proc.pid, "pid_started": started})


def create_job(request: JobRequest) -> JobRecord:
    """Record the job and start its worker. Returns immediately."""
    job_id, directory = _new_job_dir()
    record = JobRecord(
        job_id=job_id,
        request=request,
        samples=[SampleRun(requested=s, run_id=str(uuid.uuid4())) for s in request.samples],
        created_at=utc_now(),
        log_path=str(directory / "worker.log"),
    )
    save_job(record)
    return _spawn_worker(record, WORKER_MODULE)


def new_comparison_job(sample_ids: list[str], comparison: ComparisonRequest) -> JobRecord:
    """Record a comparison job (one entry per sample, in order) without starting it."""
    job_id, directory = _new_job_dir()
    record = JobRecord(
        job_id=job_id,
        kind="comparison",
        request=JobRequest(samples=sample_ids, modules=[], user=comparison.user),
        samples=[SampleRun(requested=s, sample_id=s) for s in sample_ids],
        created_at=utc_now(),
        log_path=str(directory / "worker.log"),
        comparison=comparison,
    )
    save_job(record)
    return record


def create_comparison_job(sample_ids: list[str], comparison: ComparisonRequest) -> JobRecord:
    """Record a comparison job and start its worker (``lite_mcp.compare_worker``). Returns immediately."""
    return _spawn_worker(new_comparison_job(sample_ids, comparison), COMPARE_WORKER_MODULE)


def new_download_job(sample_ids: list[str], download: DownloadRequest) -> JobRecord:
    """Record a download job (one entry per genome, its future sample id, in order) without starting it."""
    job_id, directory = _new_job_dir()
    record = JobRecord(
        job_id=job_id,
        kind="download",
        request=JobRequest(samples=sample_ids, modules=[], user=download.user),
        samples=[SampleRun(requested=a, sample_id=s) for a, s in zip(download.aliases, sample_ids, strict=True)],
        created_at=utc_now(),
        log_path=str(directory / "worker.log"),
        download=download,
    )
    save_job(record)
    return record


def create_download_job(sample_ids: list[str], download: DownloadRequest) -> JobRecord:
    """Record a download job and start its worker (``lite_mcp.download_worker``). Returns immediately."""
    return _spawn_worker(new_download_job(sample_ids, download), DOWNLOAD_WORKER_MODULE)


def new_zenodo_import_job(user: str, record_url: str, species: str = "") -> JobRecord:
    """Record a download job importing one Zenodo record's VCF, without starting it. Its one entry is requested as the
    record's address; the sample id is set by the worker once the record says which file it holds."""
    job_id, directory = _new_job_dir()
    download = DownloadRequest(user=user, zenodo_url=record_url, species=species)
    record = JobRecord(
        job_id=job_id,
        kind="download",
        request=JobRequest(samples=[record_url], modules=[], user=user),
        samples=[SampleRun(requested=record_url)],
        created_at=utc_now(),
        log_path=str(directory / "worker.log"),
        download=download,
    )
    save_job(record)
    return record


def create_zenodo_import_job(user: str, record_url: str, species: str = "") -> JobRecord:
    """Record a Zenodo import and start its worker (``lite_mcp.download_worker``). Returns immediately."""
    return _spawn_worker(new_zenodo_import_job(user, record_url, species), DOWNLOAD_WORKER_MODULE)


def new_prs_job(sample_ids: list[str], prs: PrsRequest, skipped: Optional[Mapping[str, str]] = None) -> JobRecord:
    """Record a PRS job (one entry per sample, in order) without starting it. *skipped* (sample id to reason) are
    members the job does not score, e.g. one of a species without polygenic scores: each keeps an entry, `skipped`
    from the start with its reason, and has no folder in ``prs.sample_dirs`` (one per sample that is scored)."""
    skipped = skipped or {}
    job_id, directory = _new_job_dir()
    record = JobRecord(
        job_id=job_id,
        kind="prs",
        request=JobRequest(samples=sample_ids, modules=[], user=prs.user, pgs_ids=prs.pgs_ids),
        samples=[SampleRun(requested=s, sample_id=s, status="skipped", error=skipped[s], finished_at=utc_now())
                 if s in skipped else SampleRun(requested=s, sample_id=s) for s in sample_ids],
        created_at=utc_now(),
        log_path=str(directory / "worker.log"),
        prs=prs,
    )
    save_job(record)
    return record


def create_prs_job(sample_ids: list[str], prs: PrsRequest, skipped: Optional[Mapping[str, str]] = None) -> JobRecord:
    """Record a PRS job and start its worker (``lite_mcp.prs_worker``). Returns immediately."""
    return _spawn_worker(new_prs_job(sample_ids, prs, skipped), PRS_WORKER_MODULE)


def new_ancestry_job(sample_ids: list[str], ancestry: AncestryRequest,
                     skipped: Optional[Mapping[str, str]] = None) -> JobRecord:
    """Record an ancestry job (one entry per sample, in order) without starting it. *skipped* (sample id to
    reason) are members the job does not run, e.g. one of another species or one whose file is gone: each keeps
    an entry, `skipped` from the start with its reason, and has no folder in ``ancestry.sample_dirs``."""
    skipped = skipped or {}
    job_id, directory = _new_job_dir()
    record = JobRecord(
        job_id=job_id,
        kind="ancestry",
        request=JobRequest(samples=sample_ids, modules=[], user=ancestry.user),
        samples=[SampleRun(requested=s, sample_id=s, status="skipped", error=skipped[s], finished_at=utc_now())
                 if s in skipped else SampleRun(requested=s, sample_id=s) for s in sample_ids],
        created_at=utc_now(),
        log_path=str(directory / "worker.log"),
        ancestry=ancestry,
    )
    save_job(record)
    return record


def create_ancestry_job(sample_ids: list[str], ancestry: AncestryRequest,
                        skipped: Optional[Mapping[str, str]] = None) -> JobRecord:
    """Record an ancestry job and start its worker (``lite_mcp.ancestry_worker``). Returns immediately."""
    return _spawn_worker(new_ancestry_job(sample_ids, ancestry, skipped), ANCESTRY_WORKER_MODULE)


def new_kinship_job(sample_ids: list[str], kinship: KinshipRequest,
                    skipped: Optional[Mapping[str, str]] = None) -> JobRecord:
    """Record a kinship job (one entry per member, in order) without starting it. *skipped* (sample id to reason)
    are members whose file is not on this machine: each keeps an entry, `skipped` from the start, and is in no pair the job reads."""
    skipped = skipped or {}
    job_id, directory = _new_job_dir()
    record = JobRecord(
        job_id=job_id,
        kind="kinship",
        request=JobRequest(samples=sample_ids, modules=[], user=kinship.user),
        samples=[SampleRun(requested=s, sample_id=s, status="skipped", error=skipped[s], finished_at=utc_now())
                 if s in skipped else SampleRun(requested=s, sample_id=s) for s in sample_ids],
        created_at=utc_now(),
        log_path=str(directory / "worker.log"),
        kinship=kinship,
    )
    save_job(record)
    return record


def create_kinship_job(sample_ids: list[str], kinship: KinshipRequest,
                       skipped: Optional[Mapping[str, str]] = None) -> JobRecord:
    """Record a kinship job and start its worker (``lite_mcp.kinship_worker``). Returns immediately."""
    return _spawn_worker(new_kinship_job(sample_ids, kinship, skipped), KINSHIP_WORKER_MODULE)


def new_prediction_job(prediction: PredictionRequest) -> JobRecord:
    """Record a prediction job (one entry, its sample) without starting it."""
    job_id, directory = _new_job_dir()
    record = JobRecord(
        job_id=job_id,
        kind="prediction",
        request=JobRequest(samples=[prediction.sample_id], modules=[prediction.model_id], user=prediction.user),
        samples=[SampleRun(requested=prediction.sample_id, sample_id=prediction.sample_id, run_id=str(uuid.uuid4()))],
        created_at=utc_now(),
        log_path=str(directory / "worker.log"),
        prediction=prediction,
    )
    save_job(record)
    return record


def create_prediction_job(prediction: PredictionRequest) -> JobRecord:
    """Record a prediction job and start its worker (``lite_mcp.predict_worker``). Returns immediately."""
    return _spawn_worker(new_prediction_job(prediction), PREDICTION_WORKER_MODULE)


def new_module_build_job(module_name: str, spec_source: Path) -> JobRecord:
    """Record a module build job without starting it, moving the uploaded spec folder into the job's directory
    (``spec/``), where the worker compiles it from."""
    job_id, directory = _new_job_dir()
    spec_dir = directory / "spec"
    shutil.move(str(spec_source), str(spec_dir))
    record = JobRecord(
        job_id=job_id,
        kind="module_build",
        request=JobRequest(samples=[], modules=[module_name]),
        samples=[],
        created_at=utc_now(),
        log_path=str(directory / "worker.log"),
        module_build=ModuleBuildRequest(spec_dir=str(spec_dir), module_name=module_name),
    )
    save_job(record)
    return record


def create_module_build_job(module_name: str, spec_source: Path) -> JobRecord:
    """Record a module build job and start its worker (``lite_mcp.module_build_worker``). Returns immediately."""
    return _spawn_worker(new_module_build_job(module_name, spec_source), MODULE_BUILD_WORKER_MODULE)


def cancel_job(job_id: str) -> JobRecord:
    """Ask the worker to stop, then kill it. Returns the record after the fact. Only a process shown to be this
    job's worker is signalled (`turn.may_signal`): a pid that has passed to another program is left alone."""
    record = read_job(job_id)
    if record.status not in ACTIVE:
        return record
    directory = job_dir(job_id)
    cancel_marker(directory).touch()
    unfinished = [i for i, sample in enumerate(record.samples) if sample.status in turn.UNFINISHED_SAMPLE]
    root = turn.may_signal(directory, record.model_dump(mode="json"))
    if root is not None:
        tree = [root, *root.children(recursive=True)]
        for proc in tree:
            try:
                proc.terminate()
            except psutil.NoSuchProcess:
                pass
        _, alive = psutil.wait_procs(tree, timeout=5)
        for proc in alive:
            try:
                proc.kill()
            except psutil.NoSuchProcess:
                pass
        # Gone, not only told to go: until then the stopped job still counts as running, and could write its record.
        psutil.wait_procs(alive, timeout=10)
    raw = turn.read_record(directory)
    # The step catches the stop as an exception, and the worker writes it down as that person's failure before it ends.
    raw["error"] = None
    for sample in (raw["samples"][i] for i in unfinished):
        if sample["status"] == "failed":
            sample["status"], sample["error"] = "canceled", None
    turn.mark_canceled(raw)
    turn.write_record(directory, raw)
    return read_job(job_id)


def new_vcf_export_job(export: VcfExportRequest) -> JobRecord:
    """Record a VCF export job (one entry, its sample) without starting it."""
    job_id, directory = _new_job_dir()
    record = JobRecord(
        job_id=job_id,
        kind="vcf_export",
        request=JobRequest(samples=[export.sample_id], modules=export.modules or [], user=export.user),
        samples=[SampleRun(requested=export.sample_id, sample_id=export.sample_id)],
        created_at=utc_now(),
        log_path=str(directory / "worker.log"),
        vcf_export=export,
    )
    save_job(record)
    return record


def create_vcf_export_job(export: VcfExportRequest) -> JobRecord:
    """Record a VCF export job and start its worker (``lite_mcp.vcf_export_worker``). Returns immediately: a whole
    genome's combined export reads every call and once held 48 GB inside the API (2026-12-22)."""
    return _spawn_worker(new_vcf_export_job(export), VCF_EXPORT_WORKER_MODULE)


def create_conversion_data_job() -> JobRecord:
    """Record the download of the human conversion data and start its worker (``lite_mcp.conversion_data_worker``).
    One entry, which names no sample: its progress is the bytes fetched."""
    job_id, directory = _new_job_dir()
    record = JobRecord(job_id=job_id, kind="conversion_data", request=JobRequest(samples=[], modules=[]),
                       samples=[SampleRun(requested="conversion data")], created_at=utc_now(),
                       log_path=str(directory / "worker.log"))
    save_job(record)
    return _spawn_worker(record, CONVERSION_DATA_WORKER_MODULE)


def new_normalize_job(user: str, sample_ids: list[str]) -> JobRecord:
    """Record a job that reads each sample's file (one entry per sample, in order) without starting it."""
    job_id, directory = _new_job_dir()
    record = JobRecord(
        job_id=job_id,
        kind="normalize",
        request=JobRequest(samples=sample_ids, modules=[], user=user),
        samples=[SampleRun(requested=s, sample_id=s) for s in sample_ids],
        created_at=utc_now(),
        log_path=str(directory / "worker.log"),
    )
    save_job(record)
    return record


def create_normalize_job(user: str, sample_ids: list[str]) -> JobRecord:
    """Record a reading of these samples' files and start its worker (``lite_mcp.normalize_worker``). Returns
    immediately."""
    return _spawn_worker(new_normalize_job(user, sample_ids), NORMALIZE_WORKER_MODULE)
