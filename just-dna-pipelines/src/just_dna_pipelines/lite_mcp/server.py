"""The just-dna-lite MCP server.

Run it with ``uv run pipelines mcp`` (stdio, what Claude Code / Cursor / Codex launch) or
``uv run pipelines mcp --transport http`` (what ``uv run start`` serves beside the UI). Both
transports share the job store and ``DAGSTER_HOME``, so a job started through one is visible
through the other and in the Dagster UI.

Long work never runs inside a tool call. ``start_annotation`` records a job, spawns a worker
process and returns its id at once; ``get_job`` / ``wait_for_job`` report on it; ``get_results``,
``validate_module`` and ``get_variant_rows`` read what it left. A client that backgrounds long
calls (Claude Code moves any call past two minutes to a background task) can simply call
``wait_for_job`` and be told when it settles; one that does not can poll ``get_job``.
"""

from __future__ import annotations

import asyncio
import importlib.metadata
import os
from collections.abc import AsyncIterator, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Annotated, Any, Literal, Optional

import polars as pl
import typer
from dagster import DagsterEventType, DagsterInstance, DagsterRun, DagsterRunStatus
from eliot import write_traceback
from fastmcp import Context, FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.server.lifespan import lifespan
from filelock import FileLock, Timeout
from pydantic import BaseModel, Field

from just_dna_pipelines.annotation.abandoned_runs import end_abandoned_runs, none_in_progress
from just_dna_pipelines.annotation.annotation_runner import ensure_dagster_home
from just_dna_pipelines.annotation.hf_modules import module_kind, species_refusal
from just_dna_pipelines.annotation.model_caller import prediction_status_counts, prediction_summaries
from just_dna_pipelines.annotation.resources import get_user_input_dir, get_user_output_dir, get_workspace_root
from just_dna_pipelines.annotation.run_progress import StepStats
from just_dna_pipelines.input_formats import InputFormat, accepted_formats
from just_dna_pipelines.module_config import is_immutable_mode
from just_dna_pipelines.lite_mcp import catalog, cohort_ops, jobs, kinship_ops, prs_catalog, turn
from just_dna_pipelines.lite_mcp.cohort_ops import ComparisonFile
from just_dna_pipelines.lite_mcp.cohort_prs import CohortPrs
from just_dna_pipelines.lite_mcp.cohorts import Cohort, CohortState
from just_dna_pipelines.lite_mcp.examples import ExampleCohortView
from just_dna_pipelines.lite_mcp.kinship_ops import CohortKinship, KinshipStart
from just_dna_pipelines.lite_mcp.sample_qc import SampleQc
from just_dna_pipelines.lite_mcp.samples import SampleDetails, SampleDetailsChange
from just_dna_pipelines.lite_mcp.catalog import InstallError, InstallResult, ModuleSummary, SampleListing
from just_dna_pipelines.lite_mcp.jobs import JobRecord, JobRequest, results_dir
from just_dna_pipelines.lite_mcp.validation import SampleInput, ValidationReport, validate_module_run
from just_dna_pipelines.prs_files import check_pgs_id_count, normalize_pgs_ids
from just_dna_pipelines.species import UnknownSpecies
from just_dna_pipelines.urls import resolve_dagster_web_public_url

DEFAULT_HTTP_PORT = 3006
#: Streamable HTTP without sessions: each request stands alone, as the MCP spec now prefers (Anton, 2026-12-22:
#: "current mcp standard are stateless by default and you have to check thst things didn't break"). Nothing here
#: keeps state between calls; jobs and cohorts live on disk, so a client may reconnect, or be load-balanced, freely.
STATELESS_HTTP = True
READ_ONLY = {"readOnlyHint": True, "openWorldHint": False}
#: What a run canceled because a person stopped its job says in Dagster.
STOPPED_MESSAGE = "Stopped through just-dna-lite"

INSTRUCTIONS = """\
just-dna-lite on this machine: the genomes it holds, the annotation modules it can run, and
background annotation jobs over them. Results include per-sample genotypes of real people; they
are the user's data, so quote them only as far as the task needs.

Typical loop for trying a module you just compiled:
  status -> list_samples -> install_module(compiled_dir) -> start_annotation(samples, [module])
  -> wait_for_job (or poll get_job) -> validate_module(job_id, module) -> get_variant_rows / get_results

Cohorts (named groups of genomes, saved per user, the same ones the web UI shows):
  list_cohorts -> create_cohort / change_cohort -> score_cohort(pgs_ids) -> wait_for_job -> get_cohort_scores
  -> get_score_chart; start_comparison writes one report for several genomes. start_relatedness -> wait_for_job
  -> get_relatedness estimates from DNA how a cohort's people are related. get_sample_quality says how good
  a genome's file is (depth, Ti/Tv, het/hom, callset scope) before you trust a result from it.

A job runs in its own process and survives this session. Runs write into each sample's normal
output directory exactly as a web-UI run does (the latest run is what the UI shows) and appear in
the Dagster UI. validate_module findings are heuristics: each names the threshold that fired, and
"not_assessed" means the check could not run, never that it passed.
"""


def _version(dist: str) -> Optional[str]:
    try:
        return importlib.metadata.version(dist)
    except importlib.metadata.PackageNotFoundError:
        return None


@lifespan
async def _dagster_home(server: FastMCP) -> AsyncIterator[dict[str, Any]]:
    """Export DAGSTER_HOME before the first tool runs; every job and status read needs the instance. Then settle
    the jobs whose worker died while no server was running.

    `.env` is already loaded by then: `annotation.resources` calls `load_env()` at import, ahead of
    the module discovery that reads it.
    """
    ensure_dagster_home()
    settle_dead_jobs()
    yield {}


mcp = FastMCP(
    name="just-dna-lite",
    instructions=INSTRUCTIONS,
    version=_version("just-dna-pipelines"),
    lifespan=_dagster_home,
)


def _fail(message: str) -> ToolError:
    return ToolError(message)


class ServerStatus(BaseModel):
    server: str = "just-dna-lite"
    just_dna_lite_version: Optional[str]
    just_dna_pipelines_version: Optional[str]
    workspace_root: str
    dagster_home: str
    dagster_ui: str
    input_dir: str
    output_dir: str
    modules_discovered: int
    samples: int
    active_jobs: list[str]


@mcp.tool(annotations=READ_ONLY)
def status() -> ServerStatus:
    """Is just-dna-lite reachable, which checkout is it, and what does it hold. Call this first."""
    active = jobs.active_jobs()
    close_dead_runs()
    found = ServerStatus(
        just_dna_lite_version=_version("just-dna-lite"),
        just_dna_pipelines_version=_version("just-dna-pipelines"),
        workspace_root=str(get_workspace_root()),
        dagster_home=os.environ["DAGSTER_HOME"],
        dagster_ui=resolve_dagster_web_public_url(),
        input_dir=str(get_user_input_dir()),
        output_dir=str(get_user_output_dir()),
        modules_discovered=len(catalog.module_names()),
        samples=catalog.count_samples(),
        active_jobs=[j.job_id for j in active],
    )
    if is_immutable_mode():  # this machine's folders are no visitor's business (the review, 2026-12-22)
        return found.model_copy(update={"workspace_root": "", "dagster_home": "", "input_dir": "", "output_dir": "", "active_jobs": []})
    return found


@mcp.tool(annotations=READ_ONLY)
def list_samples(
    user: Annotated[Optional[str], Field(description="Only this user directory (e.g. 'local', 'anonymous')")] = None,
) -> SampleListing:
    """Genomes available for annotation, and configured public genomes not downloaded yet.

    Pass a sample's `sample_id` (user/sample) to start_annotation. A public genome's `alias` also
    works; the worker downloads it on first use (hundreds of MB).
    """
    listing = catalog.list_samples(user)
    return catalog.samples_without_folders(listing) if is_immutable_mode() else listing


@mcp.tool(annotations=READ_ONLY)
def list_input_formats() -> list[InputFormat]:
    """The genotype files this installation takes as a sample: VCFs, and genotyping-chip exports (23andMe,
    AncestryDNA), recognised by content.

    A chip export's `kind` is `chip`: it lists the positions the chip tested, reference genotypes included, so a
    position it does not list was not tested and nothing is inferred there. start_annotation takes such a file
    by its path like a VCF.
    """
    return accepted_formats()


@mcp.tool(annotations=READ_ONLY)
def list_modules(
    contains: Annotated[Optional[str], Field(description="Case-insensitive substring filter on the name")] = None,
    refresh: Annotated[bool, Field(description="Re-run discovery first (a source that was unreachable at startup is skipped until then)")] = False,
    species: Annotated[Optional[str], Field(description="Only modules for this species: an id such as canis_lupus_familiaris, or a name ('dog')")] = None,
) -> list[ModuleSummary]:
    """Annotation modules this installation discovers, with source, lead table, stated version/digest and the
    species and assembly each is for. A module runs only on a sample of its own species.

    Discovery runs once at server start and skips any source it cannot reach, so a network blip then
    leaves only the local modules listed. Pass refresh=true if a module you expect is missing.
    """
    if refresh:
        catalog.refresh()
    try:
        modules = catalog.list_modules(species)
    except UnknownSpecies as exc:
        raise _fail(str(exc)) from exc
    if contains:
        modules = [m for m in modules if contains.lower() in m.name.lower()]
    return [catalog.module_without_folders(m) for m in modules] if is_immutable_mode() else modules


@mcp.tool(annotations={"destructiveHint": True, "idempotentHint": True, "openWorldHint": False})
def install_module(
    compiled_dir: Annotated[str, Field(description="A compile OUTPUT directory (holds weights.parquet or another lead parquet, and manifest.json)")],
    name: Annotated[Optional[str], Field(description="Directory name to install as; defaults to the directory's own name")] = None,
    replace: Annotated[bool, Field(description="Overwrite an earlier install of the same name made through this server")] = True,
) -> InstallResult:
    """Copy a compiled module into just-dna-lite so it can be annotated, without publishing it.

    The bytes are copied, not recompiled, so the digest you compiled is the digest that runs.
    Refuses a name another source already supplies (it would be silently shadowed) and refuses to
    overwrite a registry install. Re-installing the same name replaces the previous iteration.
    """
    _refuse_on_demo('Installing a module')
    try:
        return catalog.install_module(Path(compiled_dir), name=name, replace=replace)
    except InstallError as exc:
        raise _fail(str(exc)) from exc


@mcp.tool(annotations={"destructiveHint": True, "openWorldHint": False})
def uninstall_module(name: str) -> dict[str, Any]:
    """Remove a module installed through install_module. Registry installs are refused."""
    _refuse_on_demo('Removing a module')
    try:
        removed = catalog.uninstall_module(name)
    except InstallError as exc:
        raise _fail(str(exc)) from exc
    return {"name": name, "removed": removed}


def _refuse_on_demo(action: str) -> None:
    """The HTTP API's immutable refusal, for the MCP tools that change something: `uv run start --immutable` still
    serves the MCP, and its tools wrote cohorts, started runs and installed modules on a demo (the review, 2026-12-22)."""
    if is_immutable_mode():
        raise _fail(f"{action} is turned off on this public demo (immutable mode). Install just-dna-lite locally to do it.")


class JobView(BaseModel):
    job_id: str
    kind: str = Field("annotation", description="`annotation`, `comparison` (a report for several samples, RM20), `prs` (scores for a cohort), `ancestry` (ancestry models for a sample or a cohort), `kinship` (how a cohort's people are related, by their DNA), `download` (public genomes), `normalize` (reading files that arrived, the step before every analysis), `prediction` (a prediction model's report for one sample), `vcf_export` (a sample's results as VCF files) or `module_build` (an uploaded module spec, compiled and registered)")
    status: str
    created_at: str
    started_at: Optional[str]
    finished_at: Optional[str]
    modules: list[str]
    samples: list[dict[str, Any]]
    error: Optional[str]
    log_path: str
    log_tail: list[str] = Field(default_factory=list)
    dagster_ui: str
    run_id: Optional[str] = Field(
        None, description="The Dagster run of a job that is one run for everything it does (`comparison`, `kinship`, "
                          "`module_build`): `{dagster_ui}/runs/{run_id}`, set as the run starts. The other kinds have "
                          "one run per sample, on each sample's `run_id`, and so has a sample a comparison annotated "
                          "again first. A `download` is no Dagster run")
    output_path: Optional[str] = Field(
        None, description="A comparison's or a prediction's report, a built module's directory, or a VCF export's "
                          "folder, once written")
    step: Optional[str] = Field(
        None, description="What the job is doing now, in words, where the samples' states do not say it (a comparison's "
                          "steps); null once it ends")
    steps: list[StepStats] = Field(
        default_factory=list, description="The finished steps of the job's own run, with their time and peak memory; a "
                                          "sample's own run has them on the sample")
    queue_position: Optional[int] = Field(
        None, description="Set while the job is `queued` behind other heavy jobs (at most JUST_DNA_MAX_HEAVY_JOBS, "
                          "default 1, run at once): 1 when it is the next to start. Null once it runs or ends, and "
                          "for a download, which never waits")
    queued_behind: list[str] = Field(default_factory=list, description="The job ids it waits for, in start order")
    progress: Optional[jobs.Progress] = Field(
        None, description="A `prs` job: score ids settled (cached, scored or found unscorable) out of those asked, "
                          "summed over the samples it scores; each sample carries its own under `progress`")


def _dagster_steps(instance: DagsterInstance, run_id: str) -> dict[str, Any]:
    """Which steps of a Dagster run have started, finished or failed — the live progress signal."""
    run = instance.get_run_by_id(run_id)
    if run is None:
        return {"dagster_status": None, "steps_done": [], "step_running": None}
    done: list[str] = []
    started: list[str] = []
    failed: list[str] = []
    for entry in instance.all_logs(run_id):
        event = entry.dagster_event
        if event is None or event.step_key is None:
            continue
        if event.event_type == DagsterEventType.STEP_START:
            started.append(event.step_key)
        elif event.event_type == DagsterEventType.STEP_SUCCESS:
            done.append(event.step_key)
        elif event.event_type == DagsterEventType.STEP_FAILURE:
            failed.append(event.step_key)
    running = [s for s in started if s not in done and s not in failed]
    return {
        "dagster_status": run.status.value,
        "steps_done": done,
        "steps_failed": failed,
        "step_running": running[-1] if running else None,
    }


def _tail(path: Path, lines: int) -> list[str]:
    if lines <= 0 or not path.exists():
        return []
    return path.read_text(encoding="utf-8", errors="replace").splitlines()[-lines:]


def _view(record: JobRecord, log_lines: int = 0, instance: Optional[DagsterInstance] = None) -> JobView:
    """A job as clients see it. Dagster is opened only for a genome still running (about a second each time),
    so a listing of finished jobs reads no Dagster at all; `list_jobs` shares one instance across its jobs."""
    samples: list[dict[str, Any]] = []
    for s in record.samples:
        row: dict[str, Any] = {
            "requested": s.requested,
            "sample_id": s.sample_id,
            "status": s.status,
            "run_id": s.run_id,
            "error": s.error,
            "note": s.note,
            "started_at": s.started_at,
            "progress": s.progress.model_dump() if s.progress is not None else None,
            "steps": [step.model_dump() for step in s.steps],
        }
        if s.status == "running" and s.run_id:
            instance = instance or DagsterInstance.get()
            row.update(_dagster_steps(instance, s.run_id))
        if s.outcome is not None:
            row.update({
                "job_name": s.outcome.job_name,
                "normalized_reused": s.outcome.normalized_reused,
                "report_path": s.outcome.report_path,
                "skipped_modules": s.outcome.skipped_modules,
                "failed_modules": s.outcome.failed_modules,
                "variants_annotated": s.outcome.total_variants_annotated,
                "variants_restored": s.outcome.total_variants_restored,
                "modules_read": s.outcome.modules_read,
                "modules_asked": s.outcome.modules_asked,
            })
        samples.append(row)
    return JobView(
        job_id=record.job_id,
        kind=record.kind,
        status=record.status,
        created_at=record.created_at,
        started_at=record.started_at,
        finished_at=record.finished_at,
        modules=record.request.modules,
        samples=samples,
        error=record.error,
        log_path=record.log_path,
        log_tail=_tail(Path(record.log_path), log_lines),
        step=record.step if record.status == "running" else None,
        steps=record.steps,
        dagster_ui=resolve_dagster_web_public_url(),
        run_id=record.run_id,
        output_path=record.output_path,
        queue_position=record.queue_position,
        queued_behind=record.queued_behind,
        progress=_job_progress(record),
    )


def _job_progress(record: JobRecord) -> Optional[jobs.Progress]:
    """A PRS job's progress over all the samples it scores; a sample not started yet counts its ids as not done."""
    if record.kind != "prs" or record.prs is None:
        return None
    scored = [s for s in record.samples if s.status != "skipped"]
    return jobs.Progress(done=sum(s.progress.done for s in scored if s.progress is not None and s.progress.unit == "scores"),
                         total=len(record.prs.pgs_ids) * len(scored))


def read_job(job_id: str) -> JobRecord:
    """A job as it stands: one whose worker died is failed, and its Dagster run with it. `KeyError` when there is
    none, `ValueError` for what is no job id."""
    record = jobs.reconcile(jobs.read_job(job_id))
    close_dead_runs()
    return record


def _job(job_id: str) -> JobRecord:
    try:
        return read_job(job_id)
    except (KeyError, ValueError) as exc:
        raise _fail(str(exc)) from exc


@mcp.tool(annotations={"openWorldHint": False})
def start_annotation(
    samples: Annotated[list[str], Field(description="sample_id values from list_samples (user/sample), public-genome aliases, or VCF paths", min_length=1)],
    modules: Annotated[list[str], Field(description="Module names from list_modules", min_length=1)],
    user: Annotated[str, Field(description="User directory a VCF path or a public alias is placed under")] = "local",
    ensembl: Annotated[bool, Field(description="Also run the Ensembl DuckDB annotation (slow; needs the Ensembl cache)")] = False,
    reuse_normalized: Annotated[bool, Field(description="Skip re-normalizing a genome whose normalized parquet is current")] = True,
    pgs_ids: Annotated[list[str], Field(description="PGS Catalog score ids (e.g. PGS000018) to compute for each genome's report, shown in its polygenic-scores section; about a minute per score")] = [],
    vcf_samples: Annotated[dict[str, str], Field(description="Only for a VCF that holds several samples: which sample column to read, keyed by the entry of `samples` it is for. Saved in the sample's details, so later runs need not repeat it")] = {},
) -> JobView:
    """Start annotating the given genomes with the given modules. Returns a job id at once.

    The job runs in its own process, one genome after another, and survives this session. Follow
    it with wait_for_job or get_job, then read it with get_results / validate_module.
    """
    _refuse_on_demo('Starting an annotation')
    resolved, unknown = catalog.resolve_module_names(modules)
    if unknown:
        # Discovery may have missed a source at startup, or the module was installed by another process.
        catalog.refresh()
        resolved, unknown = catalog.resolve_module_names(modules)
    if unknown:
        raise _fail(f"Unknown module(s): {', '.join(unknown)}. Call list_modules (or install_module first).")
    try:
        scores = normalize_pgs_ids(pgs_ids)
        check_pgs_id_count(scores)
    except ValueError as exc:
        raise _fail(str(exc)) from exc
    # A module runs only on its own species (RM22); refused here, before any job exists.
    # One read of the species of the samples asked for, a VCF path included (it names the sample it is or becomes).
    species = catalog.requested_species_many(samples, user)
    refusals = {s: r for s in samples if (r := species_refusal(species[s], resolved))}
    if refusals:
        raise _fail("; ".join(f"{s}: {r}" for s, r in refusals.items()))
    stray = sorted(set(vcf_samples) - set(samples))
    if stray:
        raise _fail(f"vcf_samples names {', '.join(stray)}, which {'is' if len(stray) == 1 else 'are'} not in samples.")
    record = jobs.create_job(
        JobRequest(samples=samples, modules=resolved, user=user, ensembl=ensembl, reuse_normalized=reuse_normalized,
                   pgs_ids=scores, vcf_samples={k: v.strip() for k, v in vcf_samples.items() if v.strip()})
    )
    return _view(record)


@mcp.tool(annotations=READ_ONLY)
def get_job(
    job_id: str,
    log_lines: Annotated[int, Field(description="How many trailing worker-log lines to include", ge=0, le=500)] = 20,
) -> JobView:
    """A job's status, each genome's progress (live Dagster steps while running), and errors."""
    return _view(_job(job_id), log_lines)


@mcp.tool(annotations=READ_ONLY)
def list_jobs(limit: Annotated[int, Field(ge=1, le=100)] = 10) -> list[JobView]:
    """Recent jobs, newest first."""
    records = jobs.list_jobs(limit)
    close_dead_runs()
    running = any(s.status == "running" and s.run_id for r in records for s in r.samples)
    instance = DagsterInstance.get() if running else None
    return [_view(r, instance=instance) for r in records]


@mcp.tool(annotations=READ_ONLY)
async def wait_for_job(
    job_id: str,
    ctx: Context,
    timeout_seconds: Annotated[int, Field(ge=5, le=7200)] = 1800,
    poll_seconds: Annotated[int, Field(ge=1, le=60)] = 5,
) -> JobView:
    """Block until the job finishes (or the timeout passes), sending progress notifications.

    Progress keeps the call alive under clients that abort idle tool calls. On timeout the job keeps
    running; call again or poll get_job.
    """
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout_seconds
    record = _job(job_id)
    total = len(record.samples)
    while record.status in jobs.ACTIVE and loop.time() < deadline:
        finished = sum(1 for s in record.samples if s.status not in ("queued", "preparing", "running"))
        current = next((s for s in record.samples if s.status in ("preparing", "running")), None)
        waiting = f" (place {record.queue_position} in the queue)" if record.queue_position else ""
        message = (
            f"{record.status}{waiting}: {finished}/{total} genomes done"
            + (f", now {current.sample_id or current.requested} ({current.status})" if current else "")
        )
        await ctx.report_progress(progress=finished, total=total, message=message)
        await asyncio.sleep(poll_seconds)
        record = _job(job_id)
    return _view(record, log_lines=20 if record.status in ("failed", "partial") else 0)


@mcp.tool(annotations={"destructiveHint": True, "openWorldHint": False})
def cancel_job(job_id: str) -> JobView:
    """Stop a queued or running job. Genomes already finished keep their results."""
    _refuse_on_demo('Canceling a job')
    before = _job(job_id)
    if before.status not in jobs.ACTIVE:
        return _view(before)
    jobs.cancel_marker(jobs.job_dir(job_id)).touch()   # before anything else, so the worker starts no further run
    instance = DagsterInstance.get()
    # A run is told first: Dagster catches the signal that stops the worker, and records a run it was not told about
    # as failed ("interrupted unexpectedly") rather than canceled.
    ended = set()
    for run in _runs_of(before, instance):
        if run.is_finished:
            ended.add(run.run_id)
        elif run.status != DagsterRunStatus.CANCELING:
            instance.report_run_canceling(run, message=STOPPED_MESSAGE)
    record = jobs.cancel_job(job_id)
    # A worker killed in the middle of native code never ends its run, and one that had just started another sample's
    # run was not told of it: whatever this stop cut short is canceled here.
    for run in _runs_of(record, instance):
        if run.run_id not in ended and run.status not in (DagsterRunStatus.SUCCESS, DagsterRunStatus.CANCELED):
            instance.report_run_canceled(run, message=STOPPED_MESSAGE)
    return _view(record)


def _runs_of(record: JobRecord, instance: DagsterInstance) -> list[DagsterRun]:
    """The Dagster runs a job has made so far: its samples' and its own."""
    return _runs_made(turn.run_ids(record.model_dump(mode="json")), instance)


def _runs_made(run_ids: list[str], instance: DagsterInstance) -> list[DagsterRun]:
    return [run for run_id in run_ids if (run := instance.get_run_by_id(run_id)) is not None]


def close_dead_runs() -> None:
    """End in Dagster the runs of jobs whose worker died (killed for lack of memory, a crash in native code): nobody
    else tells Dagster, and such a run stayed STARTED for ever (2026-12-25). `turn.reconcile` lists the jobs, from
    whichever process noticed; with none listed this opens no Dagster, so it may stand before every read of a job.

    One process closes them at a time, and the others do not wait for it. A failure (a locked or broken Dagster
    database) is logged and leaves the job listed for the next read: it must not hide the jobs or stop a server."""
    root = jobs.jobs_dir()
    listed = turn.runs_to_close(root)
    if not listed.is_dir() or not any(listed.iterdir()):
        return
    try:
        with FileLock(str(listed.with_name(f".{listed.name}.lock")), timeout=0), DagsterInstance.get() as instance:
            for entry in sorted(listed.iterdir()):
                if _runs_closed(root / entry.name, instance):
                    entry.unlink(missing_ok=True)
    except Timeout:
        return
    except Exception:  # noqa: BLE001 - see above
        write_traceback()


def _runs_closed(job_directory: Path, instance: DagsterInstance) -> bool:
    """End the runs of one dead job. False while its record still reads active: `turn.reconcile` listed it and has
    not yet written how it ended."""
    if not (job_directory / "job.json").exists():
        return True                                   # the job was deleted
    record = turn.read_record(job_directory)
    if record["status"] in jobs.ACTIVE:
        return False
    pid, _ = turn.worker_identity(job_directory, record)
    for run in _runs_made(turn.run_ids(record), instance):
        if run.is_finished:
            continue
        if record["status"] == "canceled":
            instance.report_run_canceled(run, message=STOPPED_MESSAGE)
        else:
            instance.report_run_failed(run, message=(
                f"The worker process {pid} running this for job {record['job_id']} ended without finishing it: it was "
                f"killed (by the system when memory runs out, for example) or it crashed. Its log: {record['log_path']}"))
    return True


def settle_dead_jobs() -> None:
    """At a server's start: fail the jobs whose worker died while no server was running to notice, and end their
    runs. Reads the active jobs only, as plain JSON: a record this version cannot validate stops no server.

    Then end every other run whose process is gone (`abandoned_runs`): one a job left before `close_dead_runs` existed,
    or one of the command line's or the web UI's. A Dagster that cannot be read is logged and stops no server."""
    root = jobs.jobs_dir()
    if root.is_dir():
        turn.active_records(root)
        close_dead_runs()
    if none_in_progress():
        return
    root.parent.mkdir(parents=True, exist_ok=True)    # no job was ever started here: the runs are of other callers
    try:
        with FileLock(str(root.with_name(".abandoned_runs.lock")), timeout=0), DagsterInstance.get() as instance:
            end_abandoned_runs(instance)
    except Timeout:
        return                                        # the other server is at it
    except Exception:  # noqa: BLE001 - see above
        write_traceback()


class PhenotypeCallSummary(BaseModel):
    """One gene's call from a phenotype module (see docs/PHENOTYPE_CALLS.md for the full contract)."""

    gene: str
    status: Literal["called", "ambiguous", "not_assessable", "no_match"]
    phenotype: Optional[str] = Field(None, description="Set only when every consistent allele pair gives one result")
    candidates: list[str] = Field(default_factory=list, description="Allele pairs consistent with the genome, as 'a/b'")
    phase_would_decide: bool = False


class ModelPredictionSummary(BaseModel):
    """One prediction model of a module, as evaluated for this genome (CLAUDE.md, "Prediction models from a module")."""

    model: str
    link: str
    status: Literal["called", "inferred", "partial", "not_assessed"] = Field(
        description="called: every position read; inferred: some assumed reference; partial: a score from part of "
                    "its positions; not_assessed: see reason"
    )
    reason: Optional[str] = None
    most_likely: Optional[str] = Field(
        None, description="The one outcome with the largest probability; None on a tie, for a score, or when not assessed"
    )
    probabilities: dict[str, float] = Field(default_factory=dict, description="Outcome -> probability")
    score: Optional[float] = Field(None, description="An identity model's weighted sum")
    sites: int
    sites_inferred: int
    missing_sites: list[str] = Field(default_factory=list)


class ModuleResult(BaseModel):
    module: str
    status: Literal["annotated", "skipped", "failed", "no_output"]
    reason: Optional[str] = None
    rows_written: Optional[int] = None
    rows_matched: Optional[int] = None
    rows_restored: Optional[int] = None
    phenotype_calls: Optional[list[PhenotypeCallSummary]] = Field(
        None,
        description=(
            "A module's per-gene pair calls: a phenotype module's, or a weights-led module's that also "
            "carries haplotypes and a combiner (beside its row counts); None when it has none"
        ),
    )
    model_status: Optional[dict[str, int]] = Field(
        None, description="A module's prediction models by status (a model counts once); None when it has none"
    )
    model_predictions: Optional[list[ModelPredictionSummary]] = None
    parquet: Optional[str] = None


class SampleResult(BaseModel):
    sample_id: Optional[str]
    requested: str
    status: str
    error: Optional[str]
    report_path: Optional[str]
    normalized_reused: Optional[bool]
    modules: list[ModuleResult]


def _sample_module_path(record: JobRecord, sample_id: str, module: str) -> Path:
    return results_dir(Path(record.log_path).parent, sample_id) / f"{module}_weights.parquet"


def _sample_phenotypes_path(record: JobRecord, sample_id: str, module: str) -> Path:
    return results_dir(Path(record.log_path).parent, sample_id) / f"{module}_phenotypes.parquet"


def _module_result(record: JobRecord, run: jobs.SampleRun, module: str) -> ModuleResult:
    outcome = run.outcome
    if outcome is not None and module in outcome.failed_modules:
        return ModuleResult(module=module, status="failed", reason=outcome.failed_modules[module])
    if outcome is not None and module in outcome.skipped_modules:
        return ModuleResult(module=module, status="skipped", reason=outcome.skipped_modules[module])
    phenotypes = _sample_phenotypes_path(record, run.sample_id or "", module)
    calls: Optional[list[PhenotypeCallSummary]] = None
    if run.sample_id is not None and phenotypes.exists():
        calls = [
            PhenotypeCallSummary(
                gene=row["gene"],
                status=row["status"],
                phenotype=row["phenotype"],
                candidates=[f"{c['haplotype_a']}/{c['haplotype_b']}" for c in row["candidates"]],
                phase_would_decide=bool(row["phase_would_decide"]),
            )
            for row in pl.read_parquet(phenotypes).iter_rows(named=True)
        ]
    model_path = results_dir(Path(record.log_path).parent, run.sample_id or "") / f"{module}_model.parquet"
    model_status: Optional[dict[str, int]] = None
    predictions: Optional[list[ModelPredictionSummary]] = None
    if run.sample_id is not None and model_path.exists():
        model_status = prediction_status_counts(model_path)
        predictions = [ModelPredictionSummary(**summary) for summary in prediction_summaries(model_path)]
    path = _sample_module_path(record, run.sample_id or "", module)
    if run.sample_id is None or not path.exists():
        # A phenotype module writes only its pairs, a model module only its predictions; a weights-led one
        # with either writes both (RM8, RM24).
        if calls is not None or predictions is not None:
            return ModuleResult(module=module, status="annotated", phenotype_calls=calls, model_status=model_status,
                                model_predictions=predictions,
                                parquet=str(phenotypes) if calls is not None else str(model_path))
        return ModuleResult(module=module, status="no_output")
    lf = pl.scan_parquet(path)
    names = lf.collect_schema().names()
    counts = lf.select(
        pl.len().alias("written"),
        (pl.col("module").is_not_null().sum() if "module" in names else pl.len()).alias("matched"),
        ((pl.col("genotype_evidence") == "restored_hom_ref").sum() if "genotype_evidence" in names else pl.lit(0)).alias("restored"),
    ).collect().row(0, named=True)
    return ModuleResult(
        module=module,
        status="annotated",
        rows_written=counts["written"],
        rows_matched=counts["matched"],
        rows_restored=counts["restored"],
        phenotype_calls=calls,
        model_status=model_status,
        model_predictions=predictions,
        parquet=str(path),
    )


@mcp.tool(annotations=READ_ONLY)
def get_results(job_id: str) -> list[SampleResult]:
    """Per genome: the report path, and per module whether it annotated, was skipped or failed, and how many rows matched.

    `rows_matched` counts rows that joined a module entry (restored hom-ref rows included, and also
    counted in `rows_restored`); `rows_written` also counts the sample's other calls at the module's
    positions, kept so "probed and did not match" differs from "never looked".
    """
    record = _job(job_id)
    return [
        SampleResult(
            sample_id=run.sample_id,
            requested=run.requested,
            status=run.status,
            error=run.error,
            report_path=run.outcome.report_path if run.outcome else None,
            normalized_reused=run.outcome.normalized_reused if run.outcome else None,
            modules=[_module_result(record, run, m) for m in record.request.modules],
        )
        for run in record.samples
    ]


def _module_info(module: str):
    info = catalog.module_infos().get(module)
    if info is None:
        catalog.refresh()
        info = catalog.module_infos().get(module)
    if info is None:
        raise _fail(f"Module {module!r} is not discovered any more; it may have been uninstalled or renamed.")
    return info


def _coverage_path(record: JobRecord, module: str) -> Path:
    return Path(record.log_path).parent / "validation" / f"{module}_coverage.parquet"


@mcp.tool(annotations=READ_ONLY)
def validate_module(job_id: str, module: str) -> ValidationReport:
    """Check one module's results across every genome in a finished job.

    Coverage: per authored locus, how many genomes matched, were restored hom-ref, were called with a
    genotype the module never authored, were called with a different ref, or had no call. Scores:
    each genome's summed weight and the distribution's shape (constant, one-sided, dominated by one
    variant, carried by inferred rows, shifted by a genotype everyone shares, outlier weights). Join
    health: join strategy, rows without coordinates, ambiguous or unmatchable phased rows, skips/failures.
    """
    record = _job(job_id)
    if module not in record.request.modules:
        raise _fail(f"Job {job_id} did not run {module!r}; it ran {', '.join(record.request.modules)}.")
    if record.status in jobs.ACTIVE:
        raise _fail(f"Job {job_id} is still {record.status}; wait_for_job first.")
    if module_kind(_module_info(module)) == "phenotype":
        # Every check below is about per-variant rows and weights, which a phenotype module does not
        # have. Refusing says so; an empty report would read as "nothing wrong".
        raise _fail(
            f"{module!r} is a phenotype module: its result is one call per gene, not per-variant rows, so "
            "the coverage and score checks do not apply. Read each genome's calls from get_results "
            "(phenotype_calls). On a family, scripts/family_check.py checks the calls for Mendelian consistency."
        )
    if module_kind(_module_info(module)) == "model":
        raise _fail(
            f"{module!r} is a prediction-model module: its result is one probability per outcome, not per-variant "
            "rows, so the coverage and score checks do not apply. Its predictions are in each sample's "
            f"modules/{module}_model.parquet and in the report."
        )
    inputs: list[SampleInput] = []
    for run in record.samples:
        if run.sample_id is None:
            continue
        outcome = run.outcome
        inputs.append(
            SampleInput(
                sample_id=run.sample_id,
                normalized_path=get_user_output_dir() / run.sample_id / "user_vcf_normalized.parquet",
                annotated_path=_sample_module_path(record, run.sample_id, module),
                skipped_reason=outcome.skipped_modules.get(module) if outcome else None,
                failed_reason=(outcome.failed_modules.get(module) if outcome else None)
                or (run.error if run.status == "failed" else None),
            )
        )
    if not inputs:
        raise _fail(f"No genome in job {job_id} produced anything to validate.")
    return validate_module_run(_module_info(module), inputs, coverage_out=_coverage_path(record, module))


_ROW_COLUMNS = (
    "chrom", "start", "rsid", "ref", "alt", "genotype", "variant_key", "weight", "state", "direction",
    "clin_sig", "conclusion", "genotype_evidence", "restored_flank_bp", "GQ", "DP",
)


@mcp.tool(annotations=READ_ONLY)
def get_variant_rows(
    job_id: str,
    module: str,
    sample_id: Annotated[Optional[str], Field(description="Only this genome; default is every genome in the job")] = None,
    matched_only: Annotated[bool, Field(description="Only rows that matched a module entry")] = True,
    locus: Annotated[Optional[str], Field(description="Only this variant_key / rsid")] = None,
    coverage_status: Annotated[
        Optional[Literal["called_matched", "restored_hom_ref", "called_unmatched", "called_ref_mismatch", "not_observed"]],
        Field(description="Return the coverage matrix rows with this status instead (run validate_module first)"),
    ] = None,
    limit: Annotated[int, Field(ge=1, le=2000)] = 200,
    offset: Annotated[int, Field(ge=0)] = 0,
) -> dict[str, Any]:
    """Per-genome rows for one module: each sample's genotype at each module variant and the weight it got.

    These are real people's genotypes; ask for what the question needs. With `coverage_status`, reads
    the (sample, locus) matrix validate_module wrote, e.g. every locus called but never matched.
    """
    record = _job(job_id)
    if coverage_status is not None:
        path = _coverage_path(record, module)
        if not path.exists():
            raise _fail(f"No coverage matrix for {module} in job {job_id}; call validate_module first.")
        lf = pl.scan_parquet(path).filter(pl.col("status") == coverage_status)
        if sample_id:
            lf = lf.filter(pl.col("sample_id") == sample_id)
        if locus:
            lf = lf.filter(pl.col("locus") == locus)
        total = lf.select(pl.len()).collect().item()
        return {"total": total, "offset": offset, "rows": lf.slice(offset, limit).collect().to_dicts()}

    frames: list[pl.LazyFrame] = []
    for run in record.samples:
        if run.sample_id is None or (sample_id and run.sample_id != sample_id):
            continue
        path = _sample_module_path(record, run.sample_id, module)
        if not path.exists():
            continue
        lf = pl.scan_parquet(path)
        names = lf.collect_schema().names()
        if matched_only and "module" in names:
            lf = lf.filter(pl.col("module").is_not_null())
        if locus:
            keys = [c for c in ("variant_key", f"rsid_{module}", "rsid") if c in names]
            lf = lf.filter(pl.any_horizontal([pl.col(c) == locus for c in keys]))
        cols = [c for c in _ROW_COLUMNS if c in names]
        frames.append(
            lf.select(
                pl.lit(run.sample_id).alias("sample_id"),
                *[pl.col(c).list.join("/").alias(c) if c == "genotype" else pl.col(c) for c in cols],
            )
        )
    if not frames:
        raise _fail(f"No output for {module} in job {job_id}" + (f" for {sample_id}" if sample_id else ""))
    combined = pl.concat(frames, how="diagonal_relaxed")
    total = combined.select(pl.len()).collect().item()
    return {"total": total, "offset": offset, "rows": combined.slice(offset, limit).collect().to_dicts()}


@contextmanager
def _ops() -> Iterator[None]:
    """`cohort_ops`'s refusals as tool errors, the same words the HTTP API answers with."""
    try:
        yield
    except (cohort_ops.Invalid, cohort_ops.NotFound, cohort_ops.NotForSpecies) as exc:
        raise _fail(str(exc)) from exc


USER = Annotated[str, Field(description="The user directory whose cohorts these are (e.g. 'local', 'public')")]
COHORT_ID = Annotated[str, Field(description="A cohort's id from list_cohorts (c- and 8 hex digits)")]
MEMBERS = Annotated[list[str], Field(description="sample_id values from list_samples (user/sample), in order, no repeats; a public genome not downloaded yet may be named by the id it will get")]
WRITES = {"destructiveHint": False, "idempotentHint": False, "openWorldHint": False}


@mcp.tool(annotations=READ_ONLY)
def list_cohorts(user: USER) -> CohortState:
    """The user's cohorts, newest first, each with its id, name, description and members. `not_downloaded` names
    members that are public genomes not on this machine yet; `missing` names members whose VCF is gone."""
    with _ops():
        return cohort_ops.list_cohorts(user)


@mcp.tool(annotations=READ_ONLY)
def get_cohort(user: USER, cohort_id: COHORT_ID) -> Cohort:
    """One cohort."""
    with _ops():
        return cohort_ops.get_cohort(user, cohort_id)


@mcp.tool(annotations=WRITES)
def create_cohort(
    user: USER,
    members: MEMBERS = [],
    name: Annotated[str, Field(description="Its name; empty leaves it unnamed", max_length=cohort_ops.COHORT_NAME_MAX)] = "",
    description: Annotated[str, Field(description="Its About text", max_length=cohort_ops.COHORT_DESCRIPTION_MAX)] = "",
) -> Cohort:
    """A new cohort, first in the user's list. The web UI shows it at once."""
    _refuse_on_demo('Changing cohorts')
    with _ops():
        return cohort_ops.create_cohort(user, name, members, description)


@mcp.tool(annotations={**WRITES, "idempotentHint": True})
def change_cohort(
    user: USER,
    cohort_id: COHORT_ID,
    name: Annotated[Optional[str], Field(description="A new name; empty unnames it; leave out to keep")] = None,
    description: Annotated[Optional[str], Field(description="A new About text; leave out to keep")] = None,
    members: Annotated[Optional[list[str]], Field(description="The member list it becomes; leave out to keep")] = None,
) -> Cohort:
    """Rename a cohort, set its description or its members. What is left out stays."""
    _refuse_on_demo('Changing cohorts')
    with _ops():
        return cohort_ops.change_cohort(user, cohort_id, name=name, description=description, members=members)


@mcp.tool(annotations={"destructiveHint": True, "idempotentHint": True, "openWorldHint": False})
def delete_cohort(user: USER, cohort_id: COHORT_ID) -> dict[str, Any]:
    """Remove a cohort from the user's list. Its genomes and the comparisons written for it stay."""
    _refuse_on_demo('Changing cohorts')
    with _ops():
        cohort_ops.delete_cohort(user, cohort_id)
    return {"cohort_id": cohort_id, "deleted": True}


@mcp.tool(annotations=READ_ONLY)
def list_example_cohorts(user: USER) -> list[ExampleCohortView]:
    """The configured example cohorts of public genomes, each member on this machine or not downloaded yet."""
    with _ops():
        return cohort_ops.list_example_cohorts(user)


@mcp.tool(annotations=WRITES)
def add_example_cohort(user: USER, example_id: str) -> Cohort:
    """Copy an example cohort into the user's list. Download its missing genomes with download_public_samples."""
    _refuse_on_demo('Changing cohorts')
    with _ops():
        return cohort_ops.add_example_cohort(user, example_id)


@mcp.tool(annotations={**WRITES, "openWorldHint": True})
def download_public_samples(
    user: USER,
    samples: Annotated[list[str], Field(description="Ids a cohort lists under not_downloaded", min_length=1)],
) -> JobView:
    """Fetch public genomes the user lacks (hundreds of MB each) in a worker process; returns the job at once."""
    _refuse_on_demo('Downloading genomes')
    with _ops():
        return _view(cohort_ops.start_download(user, samples))


@mcp.tool(annotations=READ_ONLY)
def search_prs_scores(
    query: Annotated[str, Field(description="Words in a score's name, trait or curated concept ('night owl' finds chronotype)", max_length=200)] = "",
    limit: Annotated[int, Field(ge=1, le=500)] = 50,
    offset: Annotated[int, Field(ge=0)] = 0,
) -> prs_catalog.PrsScorePage:
    """PGS Catalog scores to choose from, those naming the query first. `percentile_available` false means a score
    gives a match rate but no population percentile today."""
    return prs_catalog.search_scores(query, limit, offset)


@mcp.tool(annotations=READ_ONLY)
def get_cohort_scores(user: USER, cohort_id: COHORT_ID) -> CohortPrs:
    """Every polygenic score any member has, side by side, grouped by trait (`traits`). Reading scores nothing:
    score with score_cohort first. `not_ready` names members that cannot be scored yet, and why."""
    with _ops():
        return cohort_ops.cohort_scores(user, cohort_id)


@mcp.tool(annotations=READ_ONLY)
def get_sample_scores(user: USER, sample: str) -> CohortPrs:
    """One genome's polygenic scores, grouped by trait, as get_cohort_scores gives a cohort's."""
    with _ops():
        return cohort_ops.sample_scores(user, sample)


@mcp.tool(annotations={"openWorldHint": False})
def score_cohort(
    user: USER,
    cohort_id: COHORT_ID,
    pgs_ids: Annotated[list[str], Field(description="PGS Catalog ids (PGS and six digits), from search_prs_scores", min_length=1)],
) -> JobView:
    """Score the ids for every member in a worker process, each against their own inferred ancestry; returns the
    job at once. It waits its turn behind other heavy jobs (`queue_position`), then scores in chunks (`progress`).
    A request names at most JUST_DNA_PRS_MAX_IDS ids (200): send a larger set as several requests. Follow it with
    wait_for_job, then get_cohort_scores."""
    _refuse_on_demo('Scoring polygenic scores')
    with _ops():
        return _view(cohort_ops.start_cohort_scoring(user, cohort_id, pgs_ids))


@mcp.tool(annotations={"openWorldHint": False})
def score_sample(
    user: USER,
    sample: str,
    pgs_ids: Annotated[list[str], Field(description="PGS Catalog ids, from search_prs_scores", min_length=1)],
) -> JobView:
    """Score the ids for one genome in a worker process, as score_cohort does for a cohort; returns the job."""
    _refuse_on_demo('Scoring polygenic scores')
    with _ops():
        return _view(cohort_ops.start_sample_scoring(user, sample, pgs_ids))


@mcp.tool(annotations=READ_ONLY)
def get_score_chart(
    user: USER,
    pgs_ids: Annotated[list[str], Field(description="Usually one trait's ids, from `traits` of get_cohort_scores", min_length=1)],
    cohort_id: Annotated[Optional[str], Field(description="Chart this cohort's members")] = None,
    sample: Annotated[Optional[str], Field(description="Or chart this one genome of the user")] = None,
    names: Annotated[Optional[list[str]], Field(description="The series' names, one per member in order; default each sample's name")] = None,
) -> dict[str, Any]:
    """just-prs's distribution chart as a Vega-Lite spec: the reference populations' curves with each person's
    position on each score, the chart the web UI draws. Give a cohort_id or a sample."""
    if (cohort_id is None) == (sample is None):
        raise _fail("Give a cohort_id or a sample, not both")
    with _ops():
        if cohort_id is not None:
            return cohort_ops.cohort_chart(user, cohort_id, pgs_ids, names)
        return cohort_ops.sample_chart(user, sample or "", pgs_ids, names)


@mcp.tool(annotations={"openWorldHint": False})
def start_comparison(
    user: Annotated[str, Field(description="The user whose comparisons folder receives the report")],
    samples: Annotated[list[str], Field(description="Two or more sample_ids; one nothing was run on yet is annotated first", min_length=2)],
    labels: Annotated[Optional[list[str]], Field(description="A name per sample, in order; default: each sample's name")] = None,
    allow_mismatch: Annotated[bool, Field(description="Compare the annotations as they are, even where module versions differ, saying so in the report")] = False,
) -> JobView:
    """Write one report comparing several genomes, position by position, in a worker process; returns the job at
    once. A genome nothing was run on yet is annotated first, with the modules the others have. When a module's version
    differs between them, the outdated genomes are annotated again with the modules installed now before the comparison (each sample's `note` says so), unless allow_mismatch."""
    _refuse_on_demo('Starting a comparison')
    with _ops():
        return _view(cohort_ops.start_comparison(user, samples, labels, allow_mismatch))


@mcp.tool(annotations=READ_ONLY)
def list_comparisons(user: USER) -> list[ComparisonFile]:
    """The user's written comparisons, newest first, with who and which modules each compares."""
    with _ops():
        return cohort_ops.list_comparisons(user)


@mcp.tool(annotations={"openWorldHint": False})
def start_relatedness(
    user: USER,
    cohort_id: COHORT_ID,
    force: Annotated[bool, Field(description="Estimate again the pairs already stored for these files")] = False,
) -> JobView:
    """Estimate from DNA how each pair of a cohort's people is related, in a worker process; returns the job at once
    (kind `kinship`), then read get_relatedness. A file nothing has read yet is read first; a member whose file is not
    on this machine is skipped with the reason. Needs two members on this machine."""
    _refuse_on_demo('Estimating relatedness')
    with _ops():
        return _view(kinship_ops.start_cohort_kinship(user, cohort_id, KinshipStart(force=force)))


@mcp.tool(annotations=READ_ONLY)
def get_relatedness(user: USER, cohort_id: COHORT_ID) -> CohortKinship:
    """Every pair of a cohort's people: the relation their DNA suggests (`estimated_relation_words`), the one their saved
    family labels imply (`expected_relation_words`), and whether the two agree. Computes nothing: a pair nobody has
    estimated is `not_computed` (start_relatedness), one that cannot be is `not_assessed` with its reason. This is an
    estimate of relatedness that also finds files under the wrong name, never a paternity test: say so when you quote
    it, together with the pair's `notes` and `lower_bound`."""
    with _ops():
        return kinship_ops.cohort_kinship(user, cohort_id)


@mcp.tool(annotations=READ_ONLY)
def get_sample_quality(user: USER, sample: str) -> SampleQc:
    """How good a genome's file is, as normalization left it: records kept and dropped, SNVs and indels, het/hom
    and Ti/Tv (about 2.0 for whole genomes), depth and GQ spread, whole genome or targeted, calls per chromosome,
    chrX heterozygosity (a sex check). The first call on a genome takes about 10 s. Null means the file does not say."""
    with _ops():
        return cohort_ops.sample_quality(user, sample)


@mcp.tool(annotations=READ_ONLY)
def get_sample_details(user: USER, sample: str) -> SampleDetails:
    """A genome's details as either UI saved them: species, build, subject, sex, tissue, study, notes, custom fields."""
    with _ops():
        return cohort_ops.sample_details(user, sample)


@mcp.tool(annotations={**WRITES, "idempotentHint": True})
def change_sample_details(user: USER, sample: str, change: SampleDetailsChange) -> SampleDetails:
    """Change some of a genome's details; what the change leaves out stays, including what the web UI wrote."""
    _refuse_on_demo('Changing sample details')
    with _ops():
        return cohort_ops.change_sample_details(user, sample, change)


cli = typer.Typer(add_completion=False, help="Serve the just-dna-lite MCP server.")


@cli.command()
def serve(
    transport: Annotated[str, typer.Option(help="stdio (for an MCP client to launch) or http")] = "stdio",
    host: Annotated[str, typer.Option(help="HTTP bind address")] = "127.0.0.1",
    port: Annotated[Optional[int], typer.Option(help=f"HTTP port (default $JUST_DNA_MCP_PORT or {DEFAULT_HTTP_PORT})")] = None,
) -> None:
    """Serve over stdio (default) or streamable HTTP at http://HOST:PORT/mcp."""
    if transport == "stdio":
        mcp.run(transport="stdio", show_banner=False)
        return
    if transport != "http":
        raise typer.BadParameter("transport must be 'stdio' or 'http'")
    resolved_port = port or int(os.getenv("JUST_DNA_MCP_PORT", str(DEFAULT_HTTP_PORT)))
    mcp.run(transport="http", host=host, port=resolved_port, show_banner=False, stateless_http=STATELESS_HTTP)


def main() -> None:
    cli()
