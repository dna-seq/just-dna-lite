"""Background jobs (annotations, comparisons, downloads, scores, predictions, module builds) that outlive the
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
PRS-es together to overflow memory"). Every worker calls `take_turn` before it does anything: a job of a kind in
`HEAVY_KINDS` starts only when fewer than `max_heavy_jobs()` (`JUST_DNA_MAX_HEAVY_JOBS`, default 1) heavy jobs are
ahead of it, in creation order, and until then stays `queued` with its place in ``job.json`` (`queue_position`,
`queued_behind`). Measured on a whole genome: one batch of polygenic scores peaks near 3 GB however many ids it
holds, and two side by side take that each and run 2.2 times slower each, so running them together buys nothing.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal, Mapping, Optional

import psutil
from pydantic import BaseModel, Field, model_validator

from just_dna_pipelines.annotation.annotation_runner import AnnotationOutcome
from just_dna_pipelines.annotation.resources import get_workspace_root
from just_dna_pipelines.lite_mcp.catalog import lite_mcp_dir, write_json

JobStatus = Literal["queued", "running", "succeeded", "partial", "failed", "canceled"]
SampleStatus = Literal["queued", "preparing", "running", "succeeded", "failed", "canceled", "skipped"]
ACTIVE: frozenset[str] = frozenset({"queued", "running"})
WORKER_MODULE = "just_dna_pipelines.lite_mcp.worker"
COMPARE_WORKER_MODULE = "just_dna_pipelines.lite_mcp.compare_worker"
DOWNLOAD_WORKER_MODULE = "just_dna_pipelines.lite_mcp.download_worker"
PRS_WORKER_MODULE = "just_dna_pipelines.lite_mcp.prs_worker"
ANCESTRY_WORKER_MODULE = "just_dna_pipelines.lite_mcp.ancestry_worker"
KINSHIP_WORKER_MODULE = "just_dna_pipelines.lite_mcp.kinship_worker"
PREDICTION_WORKER_MODULE = "just_dna_pipelines.lite_mcp.predict_worker"
MODULE_BUILD_WORKER_MODULE = "just_dna_pipelines.lite_mcp.module_build_worker"
VCF_EXPORT_WORKER_MODULE = "just_dna_pipelines.lite_mcp.vcf_export_worker"
JobKind = Literal["annotation", "comparison", "download", "prs", "prediction", "module_build", "vcf_export", "ancestry", "kinship"]

#: The kinds that wait for a slot (`take_turn`), each for what it holds while it runs:
#: `annotation` normalizes a whole-genome VCF (the reason jobs queued in the first place: two at once is how a
#: laptop swaps); `prs` peaks near 3 GB per batch whatever its size (measured, 2026-12-25); `prediction` holds
#: 3.3 GB and every core for minutes a variant; `vcf_export` reads every call of a genome (it once held 48 GB);
#: `ancestry` and `comparison` each read whole samples and hold a core for minutes; `module_build` resolves a spec
#: against the Ensembl snapshot in DuckDB (not measured: counted as heavy to stay safe).
#: `download` only waits on the network, so it neither waits nor makes another job wait.
HEAVY_KINDS: frozenset[str] = frozenset(
    {"annotation", "comparison", "prs", "prediction", "module_build", "vcf_export", "ancestry"})
MAX_HEAVY_JOBS_ENV = "JUST_DNA_MAX_HEAVY_JOBS"
DEFAULT_MAX_HEAVY_JOBS = 1
#: How often a waiting worker looks again (`JUST_DNA_JOB_POLL_SECONDS` overrides, for tests).
POLL_SECONDS = 3.0
POLL_SECONDS_ENV = "JUST_DNA_JOB_POLL_SECONDS"
#: A job recorded this long ago that still names no worker process has none (the spawn failed between the two
#: writes, or it was recorded by `new_*_job` and never started): it holds no place in the queue.
SPAWN_GRACE_SECONDS = 60.0


class Progress(BaseModel):
    """How far a sample's work has come, in whole units: a PRS job's ids settled out of the ids asked."""

    done: int = Field(ge=0)
    total: int = Field(ge=0)
    unit: str = "scores"


class SampleRun(BaseModel):
    requested: str = Field(description="The sample as the caller named it: id, alias, or VCF path")
    sample_id: Optional[str] = None
    status: SampleStatus = "queued"
    run_id: Optional[str] = Field(None, description="Dagster run id, fixed before the run starts")
    outcome: Optional[AnnotationOutcome] = None
    error: Optional[str] = None
    started_at: Optional[str] = None
    finished_at: Optional[str] = None
    progress: Optional[Progress] = Field(None, description="A PRS job: ids settled for this sample (cached, scored "
                                         "or found unscorable) out of the ids asked, moving after each chunk")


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
    """What a comparison job renders (RM20, `compare_report.write_comparison`): sample folders, one label each."""

    sample_dirs: list[str] = Field(min_length=2)
    labels: list[str] = Field(min_length=2)
    out_dir: str
    user: str = Field(description="The user whose comparisons folder receives the report")
    allow_mismatch: bool = False


class DownloadRequest(BaseModel):
    """What a download job fetches, placed in ``user``'s input folder: configured public genomes by alias, or the VCF
    of one Zenodo record a person named (``zenodo_url``, canonical; its entry's sample id is known once the record
    is read)."""

    user: str
    aliases: list[str] = Field(default_factory=list,
                               description="One alias per genome (resources.default_sample_aliases)")
    zenodo_url: Optional[str] = Field(None, description="https://zenodo.org/records/<id>: import its VCF")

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
    error: Optional[str] = None
    log_path: str
    comparison: Optional[ComparisonRequest] = Field(None, description="Set on a comparison job")
    download: Optional[DownloadRequest] = Field(None, description="Set on a download job")
    prs: Optional[PrsRequest] = Field(None, description="Set on a PRS job")
    ancestry: Optional[AncestryRequest] = Field(None, description="Set on an ancestry job")
    kinship: Optional[KinshipRequest] = Field(None, description="Set on a kinship job")
    prediction: Optional[PredictionRequest] = Field(None, description="Set on a prediction job")
    module_build: Optional[ModuleBuildRequest] = Field(None, description="Set on a module build job")
    vcf_export: Optional[VcfExportRequest] = Field(None, description="Set on a VCF export job")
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
    if record.pid is not None:
        return record.pid
    path = pid_file(job_dir(record.job_id))
    return int(path.read_text().strip()) if path.exists() else None


def read_job(job_id: str) -> JobRecord:
    path = job_file(job_dir(job_id))
    if not path.exists():
        raise KeyError(f"no job {job_id!r}")
    return JobRecord.model_validate_json(path.read_text(encoding="utf-8"))


def read_job_at(directory: Path) -> JobRecord:
    return JobRecord.model_validate_json(job_file(directory).read_text(encoding="utf-8"))


def save_job(record: JobRecord) -> None:
    write_json(job_file(job_dir(record.job_id)), record.model_dump(mode="json"))


def _pid_alive(pid: Optional[int]) -> bool:
    if pid is None:
        return False
    if not psutil.pid_exists(pid):
        return False
    try:
        return psutil.Process(pid).status() != psutil.STATUS_ZOMBIE
    except psutil.NoSuchProcess:
        return False


def reconcile(record: JobRecord) -> JobRecord:
    """Mark a job whose worker died without finishing as failed, rather than running forever."""
    pid = worker_pid(record)
    if record.status in ACTIVE and pid is not None and not _pid_alive(pid):
        record = read_job(record.job_id)  # the worker may have finished between the two reads
        if record.status not in ACTIVE:
            return record
        record.status = "failed"
        record.error = record.error or f"worker process {pid} exited without finishing; see {record.log_path}"
        record.finished_at = record.finished_at or utc_now()
        record.queue_position, record.queued_behind = None, []
        for sample in record.samples:
            if sample.status in ("queued", "preparing", "running"):
                sample.status = "failed"
                sample.error = sample.error or "worker exited mid-run"
        save_job(record)
    return record


def list_jobs(limit: int = 20) -> list[JobRecord]:
    root = jobs_dir()
    if not root.is_dir():
        return []
    records = [read_job_at(d) for d in root.iterdir() if job_file(d).exists()]
    records.sort(key=lambda r: r.created_at, reverse=True)
    return [reconcile(r) for r in records[:limit]]


def active_jobs() -> list[JobRecord]:
    return [r for r in list_jobs(limit=200) if r.status in ACTIVE]


def max_heavy_jobs() -> int:
    """How many heavy jobs may run at once: `JUST_DNA_MAX_HEAVY_JOBS`, at least 1; 1 when unset or not a number."""
    raw = os.environ.get(MAX_HEAVY_JOBS_ENV, "").strip()
    return max(1, int(raw)) if raw.isdigit() else DEFAULT_MAX_HEAVY_JOBS


def _poll_seconds() -> float:
    raw = os.environ.get(POLL_SECONDS_ENV, "").strip()
    return float(raw) if raw.replace(".", "", 1).isdigit() else POLL_SECONDS


def _created(record: JobRecord) -> tuple[datetime, str]:
    """The queue's order: when the job was recorded, the id settling a tie."""
    return datetime.fromisoformat(record.created_at), record.job_id


def _in_queue(record: JobRecord) -> bool:
    """Whether an active job holds or awaits a heavy slot: a heavy kind with a worker, or recorded so recently that
    its worker may not have been started yet."""
    if record.kind not in HEAVY_KINDS:
        return False
    if worker_pid(record) is not None:
        return True
    age = (datetime.now(timezone.utc) - datetime.fromisoformat(record.created_at)).total_seconds()
    return age < SPAWN_GRACE_SECONDS


def heavy_jobs_ahead(record: JobRecord) -> list[JobRecord]:
    """The heavy jobs *record* waits for, in order: those running, and those recorded before it that still wait.
    A job whose worker died is reconciled to `failed` by the listing, so it is never among them."""
    mine = _created(record)
    ahead = [j for j in active_jobs()
             if j.job_id != record.job_id and _in_queue(j) and (j.status == "running" or _created(j) < mine)]
    return sorted(ahead, key=_created)


def _mark_canceled(record: JobRecord) -> None:
    record.status = "canceled"
    record.finished_at = utc_now()
    record.queue_position, record.queued_behind = None, []
    for sample in record.samples:
        if sample.status in ("queued", "preparing", "running"):
            sample.status = "canceled"


def take_turn(job_directory: Path) -> bool:
    """A worker's first call: record its pid, then wait until the job may start. A heavy job (`HEAVY_KINDS`) waits
    while `max_heavy_jobs()` or more heavy jobs are ahead of it, writing its place to ``job.json`` whenever it
    changes; any other kind starts at once. False when the job was cancelled while it waited: it is then recorded
    as `canceled` and the worker has nothing to run."""
    record = read_job_at(job_directory)
    record.pid = os.getpid()
    save_job(record)
    if record.kind not in HEAVY_KINDS:
        return True
    while True:
        if cancel_marker(job_directory).exists():
            _mark_canceled(record)
            save_job(record)
            return False
        ahead = [j.job_id for j in heavy_jobs_ahead(record)]
        waiting = len(ahead) - max_heavy_jobs() + 1
        position, behind = (waiting, ahead) if waiting > 0 else (None, [])
        if (record.queue_position, record.queued_behind) != (position, behind):
            record.queue_position, record.queued_behind = position, behind
            save_job(record)
        if position is None:
            return True
        time.sleep(_poll_seconds())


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
    """Start ``python -m <worker_module> <job_dir>`` detached, logging to the job's log. Returns immediately."""
    directory = job_dir(record.job_id)
    try:
        with Path(record.log_path).open("ab") as log:
            proc = subprocess.Popen(
                [sys.executable, "-m", worker_module, str(directory)],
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
    pid_file(directory).write_text(str(proc.pid))
    return record.model_copy(update={"pid": proc.pid})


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


def new_zenodo_import_job(user: str, record_url: str) -> JobRecord:
    """Record a download job importing one Zenodo record's VCF, without starting it. Its one entry is requested as the
    record's address; the sample id is set by the worker once the record says which file it holds."""
    job_id, directory = _new_job_dir()
    download = DownloadRequest(user=user, zenodo_url=record_url)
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


def create_zenodo_import_job(user: str, record_url: str) -> JobRecord:
    """Record a Zenodo import and start its worker (``lite_mcp.download_worker``). Returns immediately."""
    return _spawn_worker(new_zenodo_import_job(user, record_url), DOWNLOAD_WORKER_MODULE)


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
    reason) are members the job does not run, e.g. one of another species or one not prepared yet: each keeps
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
    are members not prepared yet: each keeps an entry, `skipped` from the start, and is in no pair the job reads."""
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
    """Ask the worker to stop, then kill it. Returns the record after the fact."""
    record = read_job(job_id)
    if record.status not in ACTIVE:
        return record
    cancel_marker(job_dir(job_id)).touch()
    pid = worker_pid(record)
    if pid is not None and _pid_alive(pid):
        root = psutil.Process(pid)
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
    record = read_job(job_id)
    _mark_canceled(record)
    save_job(record)
    return record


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
