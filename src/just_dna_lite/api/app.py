"""The just-dna-lite HTTP API (docs/UI_REWRITE_PLAN.md, stage 1).

Every route answers with what the MCP server (``just_dna_pipelines.lite_mcp``) answers for the same
question: the routes call its tool functions, its catalog and its job store, and add only what HTTP
needs (status codes, a server-sent event stream of a job, report files, the public demo's
refusals). A job started here is the MCP's job: the same ``job.json`` on disk, the same worker
process, visible through either door and in the Dagster UI. No route does annotation work in this
process.

A user's cohorts (``cohorts.json``, :mod:`just_dna_lite.api.cohorts`) are the sample panel's state, and a
cohort's comparison (RM20) is a job of kind ``comparison``, rendered by its own spawned worker
(``lite_mcp.compare_worker``) into the user's ``comparisons/`` folder.

``create_app()`` builds the app; ``app`` is the instance ``uvicorn just_dna_lite.api.app:app``
serves. The OpenAPI schema is FastAPI's own, at ``/openapi.json``.
"""

from __future__ import annotations

import asyncio
import json
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Any, Literal, Optional

from eliot import log_message
from fastapi import Depends, FastAPI, File, HTTPException, Query, Response, UploadFile, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastmcp.exceptions import ToolError
from pydantic import BaseModel, Field

from just_dna_lite.api import cohort_prs, cohorts, examples, prs_catalog, sample_qc, samples
from just_dna_lite.api.cohorts import COHORT_ID_PATTERN, Cohort, CohortNotFound, CohortState, NoPreviousCohort
from just_dna_lite.api.examples import ExampleCohortView, UnknownExample
from just_dna_pipelines.annotation.annotation_runner import ensure_dagster_home
from just_dna_pipelines.annotation.resources import get_user_output_dir, get_workspace_root
from just_dna_pipelines.lite_mcp import catalog, jobs, server
from just_dna_pipelines.lite_mcp.catalog import InstallResult, ModuleSummary, SampleInfo, SampleListing
from just_dna_pipelines.lite_mcp.jobs import ComparisonRequest, DownloadRequest, JobRecord, PrsRequest
from just_dna_pipelines.lite_mcp.server import JobView, SampleResult, ServerStatus
from just_dna_pipelines.lite_mcp.validation import ValidationReport
from just_dna_pipelines.prs_files import normalize_pgs_ids
from just_dna_pipelines.module_config import is_immutable_mode

# The one user directory a public demo serves; the web UI's `safe_user_id` in immutable mode.
PUBLIC_USER = "public"
DEFAULT_POLL_SECONDS = 1.0
# The built UI (`bun run build` in `ui/`), served at `/` when it is there.
UI_DIST_ENV = "JUST_DNA_UI_DIST"
# A comment line, which an EventSource ignores: it keeps proxies from closing a quiet stream.
SSE_KEEPALIVE = ": keepalive\n\n"

CoverageStatus = Literal["called_matched", "restored_hom_ref", "called_unmatched", "called_ref_mismatch", "not_observed"]


class ApiStatus(ServerStatus):
    """The MCP's `status`, plus what a UI must know before it offers an action."""

    immutable_mode: bool = Field(description="Public demo: every mutating route answers 403")


class AnnotationStart(BaseModel):
    """The body of ``POST /api/annotations``; the MCP's `start_annotation` arguments."""

    samples: list[str] = Field(min_length=1, description="sample_id values (user/sample), public-genome aliases, or VCF paths")
    modules: list[str] = Field(min_length=1, description="Module names from /api/modules")
    user: str = Field("local", description="User directory a VCF path or a public alias is placed under")
    ensembl: bool = Field(False, description="Also run the Ensembl DuckDB annotation (slow; needs the Ensembl cache)")
    reuse_normalized: bool = Field(True, description="Skip re-normalizing a genome whose normalized parquet is current")
    pgs_ids: list[str] = Field(default_factory=list, description="PGS Catalog score ids (e.g. PGS000018) for each genome's report")


class ModuleInstall(BaseModel):
    """The body of ``POST /api/modules/install``; the MCP's `install_module` arguments."""

    compiled_dir: str = Field(description="A compile OUTPUT directory on the server's machine")
    name: Optional[str] = Field(None, description="Directory name to install as; defaults to the directory's own name")
    replace: bool = Field(True, description="Overwrite an earlier install of the same name made through the MCP or this API")


class ModuleRemoval(BaseModel):
    name: str
    removed: bool


class ReportFile(BaseModel):
    """One HTML report of a sample."""

    name: str
    size_bytes: int
    modified_at: str = Field(description="ISO-8601, UTC")
    url: str = Field(description="Path of the route that serves the file")


COHORT_NAME_MAX = 80


class CohortMembers(BaseModel):
    """The body of the cohort routes that set members: sample ids (user/sample), in order, no repeats."""

    members: list[str] = Field(default_factory=list, description="Sample ids from /api/samples")
    name: str = Field("", max_length=COHORT_NAME_MAX, description="A new cohort's name (POST .../cohorts/new only)")


class CohortName(BaseModel):
    """The body of ``PUT /api/users/{user}/cohorts/current/name``: the current cohort's name, empty to unname it."""

    name: str = Field(max_length=COHORT_NAME_MAX, description="Shown in place of the members' names; trimmed")


COHORT_DESCRIPTION_MAX = 4000


class CohortCreate(BaseModel):
    """The body of ``POST /api/users/{user}/cohorts``: a new cohort, put first in the list."""

    name: str = Field("", max_length=COHORT_NAME_MAX, description="The cohort's name, trimmed; empty leaves it unnamed")
    description: str = Field("", max_length=COHORT_DESCRIPTION_MAX, description="About cohort's text, trimmed")
    members: list[str] = Field(default_factory=list, description="Sample ids from /api/samples, in order, no repeats")


class CohortChange(BaseModel):
    """The body of ``PATCH /api/users/{user}/cohorts/{cohort_id}``: what is given changes, what is left out stays."""

    name: Optional[str] = Field(None, max_length=COHORT_NAME_MAX, description="A new name, trimmed; empty unnames it")
    description: Optional[str] = Field(None, max_length=COHORT_DESCRIPTION_MAX, description="About cohort's text")
    members: Optional[list[str]] = Field(None, description="The member list it becomes (adding or removing one is sending it)")


#: A chart's ids: one trait's scores, however many the cohort has scored over time (height had 279 in the catalog).
CHART_MAX_PGS_IDS = 300


def _prs_chart(members: list[str], pgs_ids: str) -> dict[str, Any]:
    """The chart of comma-separated *pgs_ids* for *members*; 422 on malformed ids or nothing to draw."""
    try:
        ids = normalize_pgs_ids([i for i in pgs_ids.split(",") if i.strip()])
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if not ids or len(ids) > CHART_MAX_PGS_IDS:
        raise HTTPException(status_code=422, detail=f"name 1 to {CHART_MAX_PGS_IDS} PGS ids")
    try:
        return cohort_prs.prs_chart(members, ids)
    except cohort_prs.NothingToChart as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


class PrsStart(BaseModel):
    """The body of ``POST /api/users/{user}/cohorts/{cohort_id}/prs``: PGS Catalog ids to score for every member."""

    pgs_ids: list[str] = Field(min_length=1, max_length=50, description="PGS followed by six digits each")


class DownloadStart(BaseModel):
    """The body of ``POST /api/users/{user}/downloads``: public genomes to fetch, by the ids they will get."""

    samples: list[str] = Field(min_length=1, description="Sample ids from a cohort's not_downloaded (or an example's)")


class ComparisonStart(BaseModel):
    """The body of ``POST /api/users/{user}/comparisons``: the samples of a cohort, compared in one report (RM20)."""

    samples: list[str] = Field(min_length=2, description="Two or more sample ids (user/sample), each already annotated")
    labels: Optional[list[str]] = Field(None, description="A name per sample, in order; default: each sample's name")
    allow_mismatch: bool = Field(False, description="Compare even when a module's version differs, saying so in its section")


class ComparisonFile(BaseModel):
    """One written comparison, with what its manifest says was compared."""

    name: str
    size_bytes: int
    modified_at: str = Field(description="ISO-8601, UTC")
    url: str = Field(description="Path of the route that serves the file")
    labels: list[str] = Field(default_factory=list)
    samples: list[str] = Field(default_factory=list, description="Sample ids (user/sample) where the folder is a user's sample")
    modules: list[str] = Field(default_factory=list, description="Modules compared")
    not_compared: list[str] = Field(default_factory=list, description="Modules only some samples ran")
    versions_differ: dict[str, dict[str, list[Optional[str]]]] = Field(
        default_factory=dict, description="Per module whose version differed (allowed): label to [version, digest]"
    )


class VariantRows(BaseModel):
    total: int
    offset: int
    rows: list[dict[str, Any]]


def immutable_refusal(action: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail=f"{action} is turned off on this public demo (immutable mode). Install just-dna-lite locally to do it.",
    )


def refuse_when_immutable(action: str) -> Any:
    """A route dependency: 403 with the reason while the installation is a public demo."""

    def check() -> None:
        if is_immutable_mode():
            log_message(message_type="api:immutable_refusal", action=action)
            raise immutable_refusal(action)

    return Depends(check)


def _bad_request(exc: Exception) -> HTTPException:
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


def safe_component(value: str, what: str) -> str:
    """A single path component, or 400: no separators, no parent or hidden names, nothing empty."""
    if not value or value.startswith(".") or ".." in value or "/" in value or "\\" in value or "\x00" in value:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"{value!r} is not a valid {what}")
    return value


def _public_only(user: str) -> None:
    if is_immutable_mode() and user != PUBLIC_USER:
        raise immutable_refusal(f"Reading the samples of {user!r}")


def reports_dir(user: str, sample: str) -> Path:
    """A sample's report directory, after refusing anything that is not two plain path components."""
    _public_only(safe_component(user, "user"))
    return get_user_output_dir() / user / safe_component(sample, "sample") / "reports"


def list_report_files(user: str, sample: str) -> list[ReportFile]:
    """A sample's reports, newest first. Globbed as ``*.html``: the run manifests beside them are not reports."""
    directory = reports_dir(user, sample)
    if not directory.is_dir():
        return []
    stats = [(path, path.stat()) for path in directory.glob("*.html") if path.is_file()]
    stats.sort(key=lambda item: (-item[1].st_mtime, item[0].name))
    return [
        ReportFile(
            name=path.name,
            size_bytes=stat.st_size,
            modified_at=datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat(),
            url=f"/api/reports/{user}/{sample}/{path.name}",
        )
        for path, stat in stats
    ]


def resolve_report_file(user: str, sample: str, name: str) -> Path:
    """The report file a URL names, or the HTTP error that says why not."""
    directory = reports_dir(user, sample)
    if not safe_component(name, "report name").endswith(".html"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Only HTML report files are served")
    path = directory / name
    if not path.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"No report {name!r} for {user}/{sample}")
    # A link inside the reports directory must not lead out of it.
    if not path.resolve().is_relative_to(directory.resolve()):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"{name!r} is not a valid report name")
    return path


def parse_sample_id(value: str) -> tuple[str, str]:
    """``(user, sample)`` of a ``user/sample`` id, each part a plain path component, or 400."""
    parts = value.split("/")
    if len(parts) != 2:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"{value!r} is not a sample id (user/sample)")
    return safe_component(parts[0], "user"), safe_component(parts[1], "sample")


def check_cohort_members(members: list[str], user: str) -> list[str]:
    """The members, if each is a listed sample, or a public genome *user* has not downloaded yet named by the id it
    will get, and none repeats; else 400 naming the first that is not."""
    for member in members:
        parse_sample_id(member)
    repeated = sorted({m for m in members if members.count(m) > 1})
    if repeated:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Listed more than once: {', '.join(repeated)}")
    listed = catalog.list_samples().samples
    known = {s.sample_id for s in listed} | set(examples.pending_public_samples(user, listed))
    unknown = [m for m in members if m not in known]
    if unknown:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Not a sample of this installation: {', '.join(unknown)}. See /api/samples.",
        )
    return members


def annotated_sample_dir(sample_id: str) -> Path:
    """A sample's output folder holding ``modules/`` from an annotation run, or 400 naming the sample."""
    user, sample = parse_sample_id(sample_id)
    directory = get_user_output_dir() / user / sample
    if not (directory / "modules").is_dir():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"{sample_id} has no annotations to compare (no modules/ folder): annotate it first",
        )
    return directory


def comparison_labels(sample_ids: list[str], labels: Optional[list[str]]) -> list[str]:
    """The labels a comparison shows and names its file with: the given ones, checked, else each sample's name
    (``user-sample`` where two users have a sample of one name)."""
    if labels is None:
        names = [parse_sample_id(s)[1] for s in sample_ids]
        labels = [n if names.count(n) == 1 else s.replace("/", "-") for n, s in zip(names, sample_ids)]
    if len(labels) != len(sample_ids):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Give one label per sample, in order")
    for label in labels:
        safe_component(label, "label")
    if len(set(labels)) != len(labels):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Each sample needs a label of its own")
    return labels


def _sample_id_of(folder: str) -> str:
    """``user/sample`` for a sample folder under the user output directory, else the folder as written."""
    path = Path(folder)
    root = get_user_output_dir()
    return "/".join(path.relative_to(root).parts) if path.is_relative_to(root) else folder


def list_comparison_files(user: str) -> list[ComparisonFile]:
    """A user's written comparisons, newest first, each with its manifest's labels, samples and modules."""
    _public_only(safe_component(user, "user"))
    directory = cohorts.comparisons_dir(user)
    if not directory.is_dir():
        return []
    stats = [(path, path.stat()) for path in directory.glob("*.html") if path.is_file()]
    stats.sort(key=lambda item: (-item[1].st_mtime, item[0].name))
    files: list[ComparisonFile] = []
    for path, stat in stats:
        manifest_path = path.with_suffix(".manifest.json")
        manifest: dict[str, Any] = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.is_file() else {}
        files.append(ComparisonFile(
            name=path.name,
            size_bytes=stat.st_size,
            modified_at=datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat(),
            url=f"/api/users/{user}/comparisons/{path.name}",
            labels=manifest.get("labels", []),
            samples=[_sample_id_of(d) for d in manifest.get("samples", [])],
            modules=manifest.get("modules", []),
            not_compared=manifest.get("not_compared", []),
            versions_differ=manifest.get("versions_differ", {}),
        ))
    return files


def resolve_comparison_file(user: str, name: str) -> Path:
    """The comparison a URL names, or the HTTP error that says why not."""
    _public_only(safe_component(user, "user"))
    directory = cohorts.comparisons_dir(user)
    if not safe_component(name, "comparison name").endswith(".html"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Only HTML comparison files are served")
    path = directory / name
    if not path.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"No comparison {name!r} for {user}")
    if not path.resolve().is_relative_to(directory.resolve()):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"{name!r} is not a valid comparison name")
    return path


def read_job_record(job_id: str) -> JobRecord:
    """The job, reconciled with its worker as the MCP does it; 404 when there is none."""
    try:
        return jobs.reconcile(jobs.read_job(job_id))
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"No job {job_id!r}") from exc
    except ValueError as exc:
        raise _bad_request(exc) from exc


def sse_event(event: str, data: str) -> str:
    return f"event: {event}\ndata: {data}\n\n"


async def job_events(job_id: str, poll_seconds: float) -> AsyncIterator[str]:
    """A job as server-sent events: a `job` event (the job as ``GET /api/jobs/{id}`` gives it) at the
    start and whenever it changes, then one `end` event once it is no longer queued or running."""
    last: Optional[str] = None
    while True:
        try:
            record = await run_in_threadpool(read_job_record, job_id)
        except HTTPException as exc:
            yield sse_event("error", json.dumps({"job_id": job_id, "detail": exc.detail}))
            return
        view = await run_in_threadpool(server._view, record)
        payload = view.model_dump_json()
        if payload != last:
            yield sse_event("job", payload)
            last = payload
        else:
            yield SSE_KEEPALIVE
        if record.status not in jobs.ACTIVE:
            yield sse_event("end", json.dumps({"job_id": job_id, "status": record.status}))
            return
        await asyncio.sleep(poll_seconds)


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    # Every job and status read needs the Dagster instance; the MCP server exports it the same way.
    ensure_dagster_home()
    yield


def default_ui_dist() -> Path:
    """Where the built UI is looked for: ``$JUST_DNA_UI_DIST``, else ``ui/dist`` of the checkout."""
    configured = os.getenv(UI_DIST_ENV)
    return Path(configured) if configured else get_workspace_root() / "ui" / "dist"


def create_app(poll_seconds: float = DEFAULT_POLL_SECONDS, ui_dist: Optional[Path] = None) -> FastAPI:
    """Build the API. *poll_seconds* is how often the event stream re-reads a job's file; *ui_dist*
    is the built UI to serve at ``/`` (default :func:`default_ui_dist`; without a build there, the API alone)."""
    app = FastAPI(
        title="just-dna-lite API",
        summary="Samples, modules, annotation jobs and reports of one just-dna-lite installation.",
        version=server._version("just-dna-lite") or "0",
        lifespan=_lifespan,
    )

    @app.get("/api/status", tags=["status"], operation_id="getStatus")
    def get_status() -> ApiStatus:
        """Which checkout this is and what it holds."""
        return ApiStatus(**server.status().model_dump(), immutable_mode=is_immutable_mode())

    @app.get("/api/samples", tags=["samples"], operation_id="listSamples")
    def list_samples(
        user: Annotated[Optional[str], Query(description="Only this user directory")] = None,
    ) -> SampleListing:
        """Genomes available for annotation, and configured public genomes not downloaded yet."""
        if is_immutable_mode():
            _public_only(user or PUBLIC_USER)
            return catalog.list_samples(PUBLIC_USER)
        return catalog.list_samples(safe_component(user, "user") if user is not None else None)

    @app.get("/api/samples/{user}/{sample}/reports", tags=["reports"], operation_id="listReports")
    def list_reports(user: str, sample: str) -> list[ReportFile]:
        """A sample's HTML reports, newest first."""
        return list_report_files(user, sample)

    @app.get(
        "/api/reports/{user}/{sample}/{name}",
        tags=["reports"],
        operation_id="getReport",
        response_class=FileResponse,
        responses={200: {"content": {"text/html": {}}, "description": "The report as it was written"}},
    )
    def get_report(user: str, sample: str, name: str) -> FileResponse:
        """One report's HTML, byte for byte."""
        return FileResponse(resolve_report_file(user, sample, name), media_type="text/html")

    @app.get("/api/modules", tags=["modules"], operation_id="listModules")
    def list_modules(
        contains: Annotated[Optional[str], Query(description="Case-insensitive substring filter on the name")] = None,
        refresh: Annotated[bool, Query(description="Re-run discovery first")] = False,
    ) -> list[ModuleSummary]:
        """Annotation modules this installation discovers."""
        if refresh and is_immutable_mode():
            raise immutable_refusal("Re-running module discovery")
        return server.list_modules(contains=contains, refresh=refresh)

    @app.post(
        "/api/modules/install",
        tags=["modules"],
        operation_id="installModule",
        dependencies=[refuse_when_immutable("Installing a module")],
    )
    def install_module(body: ModuleInstall) -> InstallResult:
        """Copy a compiled module directory of the server's machine into the installation, unpublished."""
        try:
            return server.install_module(compiled_dir=body.compiled_dir, name=body.name, replace=body.replace)
        except ToolError as exc:
            raise _bad_request(exc) from exc

    @app.delete(
        "/api/modules/{name}",
        tags=["modules"],
        operation_id="uninstallModule",
        dependencies=[refuse_when_immutable("Removing a module")],
    )
    def uninstall_module(name: str) -> ModuleRemoval:
        """Remove a module installed through the MCP or this API. Registry installs are refused."""
        try:
            return ModuleRemoval(**server.uninstall_module(safe_component(name, "module name")))
        except ToolError as exc:
            raise _bad_request(exc) from exc

    @app.post(
        "/api/annotations",
        tags=["jobs"],
        operation_id="startAnnotation",
        status_code=status.HTTP_202_ACCEPTED,
        dependencies=[refuse_when_immutable("Starting an annotation")],
    )
    def start_annotation(body: AnnotationStart, response: Response) -> JobView:
        """Start annotating the given genomes with the given modules; answers at once with the job."""
        try:
            view = server.start_annotation(
                samples=body.samples,
                modules=body.modules,
                user=body.user,
                ensembl=body.ensembl,
                reuse_normalized=body.reuse_normalized,
                pgs_ids=body.pgs_ids,
            )
        except ToolError as exc:
            raise _bad_request(exc) from exc
        log_message(message_type="api:annotation_started", job_id=view.job_id, samples=len(body.samples), modules=view.modules)
        response.headers["Location"] = f"/api/jobs/{view.job_id}"
        return view

    @app.get("/api/jobs", tags=["jobs"], operation_id="listJobs")
    def list_jobs(limit: Annotated[int, Query(ge=1, le=100)] = 10) -> list[JobView]:
        """Recent jobs, newest first."""
        return server.list_jobs(limit=limit)

    @app.get("/api/jobs/{job_id}", tags=["jobs"], operation_id="getJob")
    def get_job(
        job_id: str,
        log_lines: Annotated[int, Query(ge=0, le=500, description="Trailing worker-log lines to include")] = 20,
    ) -> JobView:
        """A job's status, each genome's progress and errors."""
        return server._view(read_job_record(job_id), log_lines)

    @app.get(
        "/api/jobs/{job_id}/events",
        tags=["jobs"],
        operation_id="streamJob",
        response_class=StreamingResponse,
        responses={200: {"content": {"text/event-stream": {}}, "description": "`job` events, then one `end` event"}},
    )
    async def stream_job(job_id: str) -> StreamingResponse:
        """Follow a job as server-sent events until it ends."""
        await run_in_threadpool(read_job_record, job_id)  # 404 before the stream opens, not inside it
        return StreamingResponse(
            job_events(job_id, poll_seconds),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.post(
        "/api/jobs/{job_id}/cancel",
        tags=["jobs"],
        operation_id="cancelJob",
        dependencies=[refuse_when_immutable("Canceling a job")],
    )
    def cancel_job(job_id: str) -> JobView:
        """Stop a queued or running job. Genomes already finished keep their results."""
        read_job_record(job_id)
        return server.cancel_job(job_id)

    @app.get("/api/jobs/{job_id}/results", tags=["jobs"], operation_id="getJobResults")
    def get_results(job_id: str) -> list[SampleResult]:
        """Per genome: the report path, and per module what the run wrote."""
        read_job_record(job_id)
        return server.get_results(job_id)

    @app.get("/api/jobs/{job_id}/modules/{module}/validation", tags=["jobs"], operation_id="validateModule")
    def validate_module(job_id: str, module: str) -> ValidationReport:
        """Check one module's results across every genome of a finished job."""
        read_job_record(job_id)
        try:
            return server.validate_module(job_id, safe_component(module, "module name"))
        except ToolError as exc:
            raise _bad_request(exc) from exc

    @app.get("/api/jobs/{job_id}/modules/{module}/rows", tags=["jobs"], operation_id="getVariantRows")
    def get_variant_rows(
        job_id: str,
        module: str,
        sample_id: Annotated[Optional[str], Query(description="Only this genome")] = None,
        matched_only: Annotated[bool, Query(description="Only rows that matched a module entry")] = True,
        locus: Annotated[Optional[str], Query(description="Only this variant_key / rsid")] = None,
        coverage_status: Annotated[Optional[CoverageStatus], Query(description="Rows of the coverage matrix with this status instead")] = None,
        limit: Annotated[int, Query(ge=1, le=2000)] = 200,
        offset: Annotated[int, Query(ge=0)] = 0,
    ) -> VariantRows:
        """Per-genome rows for one module of a job."""
        read_job_record(job_id)
        try:
            return VariantRows(
                **server.get_variant_rows(
                    job_id,
                    safe_component(module, "module name"),
                    sample_id=sample_id,
                    matched_only=matched_only,
                    locus=locus,
                    coverage_status=coverage_status,
                    limit=limit,
                    offset=offset,
                )
            )
        except ToolError as exc:
            raise _bad_request(exc) from exc

    def _with_downloads(user: str, state: CohortState) -> CohortState:
        """The state with each cohort's members that are public genomes not on this machine yet."""
        listed = catalog.list_samples().samples
        return examples.with_download_state(state, examples.pending_public_samples(user, listed),
                                            {s.sample_id for s in listed})

    def _one_with_downloads(user: str, cohort: Cohort) -> Cohort:
        return _with_downloads(user, CohortState(cohorts=[cohort])).cohorts[0]

    @app.get("/api/users/{user}/example-cohorts", tags=["cohorts"], operation_id="listExampleCohorts")
    def list_example_cohorts(user: str) -> list[ExampleCohortView]:
        """The configured example cohorts of public genomes, each member as it stands for *user*: on this machine
        (its sample id) or not downloaded yet (the id it will get)."""
        _public_only(safe_component(user, "user"))
        return examples.example_cohorts(user, catalog.list_samples().samples)

    @app.post(
        "/api/users/{user}/cohorts/from-example/{example_id}",
        tags=["cohorts"],
        operation_id="addExampleCohort",
        status_code=status.HTTP_201_CREATED,
        dependencies=[refuse_when_immutable("Changing a cohort")],
    )
    def add_example_cohort(user: str, example_id: str, response: Response) -> Cohort:
        """A new cohort, first in the list, made from an example: its name, description and members, each a sample
        of this machine or a public genome to download."""
        safe_component(user, "user")
        try:
            examples.find_example(example_id)
        except UnknownExample as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"No example cohort {example_id!r}") from exc
        view = next(v for v in examples.example_cohorts(user, catalog.list_samples().samples) if v.example_id == example_id)
        cohort = cohorts.create_cohort(user, view.name, [m.sample_id for m in view.members], view.description)
        response.headers["Location"] = f"/api/users/{user}/cohorts/{cohort.cohort_id}"
        return _one_with_downloads(user, cohort)

    @app.post(
        "/api/users/{user}/samples",
        tags=["samples"],
        operation_id="uploadSample",
        status_code=status.HTTP_201_CREATED,
        dependencies=[refuse_when_immutable("Uploading a genome")],
    )
    def upload_sample(user: str, response: Response, file: UploadFile = File(...),
                      replace: bool = Query(False, description="Overwrite a sample of the same file name")) -> SampleInfo:
        """Add a VCF (``.vcf`` or ``.vcf.gz``) to *user*'s samples, registered as the Reflex UI registers an upload;
        409 when one of that name is there and ``replace`` is not set."""
        safe_component(user, "user")
        filename = safe_component(Path(file.filename or "").name, "file name")
        try:
            path = samples.store_upload(user, filename, file.file, replace=replace)
        except samples.NotAVcf as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                                detail=f"{filename!r} is not a VCF: the name must end in .vcf or .vcf.gz") from exc
        except samples.SampleExists as exc:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                                detail=f"{user} already has {filename}; send replace=true to overwrite it") from exc
        partition_key = samples.register_source(user, path)
        log_message(message_type="api:sample_uploaded", sample=partition_key, size_bytes=path.stat().st_size)
        info = next(s for s in catalog.list_samples(user).samples if s.sample_id == partition_key)
        response.headers["Location"] = f"/api/samples/{user}/{info.sample}/reports"
        return info

    @app.delete(
        "/api/samples/{user}/{sample}",
        tags=["samples"],
        operation_id="deleteSample",
        status_code=status.HTTP_204_NO_CONTENT,
        dependencies=[refuse_when_immutable("Deleting a genome")],
    )
    def delete_sample(user: str, sample: str) -> Response:
        """Remove a sample's VCF, as the Reflex UI does; its outputs and reports stay, and a cohort that lists it
        names it under ``missing``."""
        sample_id = f"{safe_component(user, 'user')}/{safe_component(sample, 'sample')}"
        found = next((s for s in catalog.list_samples(user).samples if s.sample_id == sample_id), None)
        if found is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"No sample {sample_id!r}")
        samples.delete_vcf(Path(found.vcf_path))
        log_message(message_type="api:sample_deleted", sample=sample_id)
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    def _listed_sample(user: str, sample: str) -> SampleInfo:
        sample_id = f"{safe_component(user, 'user')}/{safe_component(sample, 'sample')}"
        found = next((s for s in catalog.list_samples(user).samples if s.sample_id == sample_id), None)
        if found is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"No sample {sample_id!r}")
        return found

    @app.get("/api/samples/{user}/{sample}/details", tags=["samples"], operation_id="getSampleDetails")
    def get_sample_details(user: str, sample: str) -> samples.SampleDetails:
        """A sample's details (species, build, subject, sex, tissue, study, notes, custom fields) as either UI last
        saved them."""
        _public_only(safe_component(user, "user"))
        return samples.read_details(_listed_sample(user, sample).sample_id)

    @app.get("/api/samples/{user}/{sample}/qc", tags=["samples"], operation_id="getSampleQc")
    def get_sample_qc(user: str, sample: str) -> sample_qc.SampleQc:
        """The sample's sequencing quality as normalization left it: records kept and dropped, SNVs and indels,
        het/hom and Ti/Tv, depth and GQ spread, callset scope, calls per chromosome, chrX heterozygosity, phasing,
        inferred ancestry. Computed once per normalized file (about 10 s for a genome) and cached beside it;
        ``status: not_normalized`` before normalization. A null field is one the file does not state."""
        _public_only(safe_component(user, "user"))
        sample_id = _listed_sample(user, sample).sample_id
        return sample_qc.sample_qc(sample_id, cohort_prs.sample_dir(sample_id))

    @app.patch(
        "/api/samples/{user}/{sample}/details",
        tags=["samples"],
        operation_id="changeSampleDetails",
        dependencies=[refuse_when_immutable("Changing a sample's details")],
    )
    def change_sample_details(user: str, sample: str, body: samples.SampleDetailsChange) -> samples.SampleDetails:
        """Change some of a sample's details; what the body leaves out stays, including what the Reflex UI wrote."""
        return samples.write_details(_listed_sample(user, sample).sample_id, body)

    @app.post(
        "/api/users/{user}/downloads",
        tags=["samples"],
        operation_id="downloadPublicSamples",
        status_code=status.HTTP_202_ACCEPTED,
        dependencies=[refuse_when_immutable("Downloading a genome")],
    )
    def download_public_samples(user: str, body: DownloadStart, response: Response) -> JobView:
        """Fetch public genomes *user* has not downloaded yet, in a worker process; answers at once with the job,
        which ``/api/jobs/{id}`` and its events follow. Each id must be one a cohort lists as ``not_downloaded``."""
        safe_component(user, "user")
        if len(set(body.samples)) != len(body.samples):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="A sample is listed more than once")
        pending = examples.pending_public_samples(user, catalog.list_samples().samples)
        unknown = [s for s in body.samples if s not in pending]
        if unknown:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Not a public genome {user} lacks: {', '.join(unknown)}. See a cohort's not_downloaded.",
            )
        aliases = [examples.alias_of(pending[s]) for s in body.samples]
        record = jobs.create_download_job(body.samples, DownloadRequest(user=user, aliases=aliases))
        log_message(message_type="api:download_started", job_id=record.job_id, samples=body.samples)
        response.headers["Location"] = f"/api/jobs/{record.job_id}"
        return server._view(record)

    @app.get("/api/users/{user}/cohorts", tags=["cohorts"], operation_id="getCohorts")
    def get_cohorts(user: str) -> CohortState:
        """The user's cohorts, newest first, with the first two also as ``current`` and ``previous`` (empty when
        none was saved)."""
        _public_only(safe_component(user, "user"))
        return _with_downloads(user, cohorts.read_cohorts(user))

    @app.put(
        "/api/users/{user}/cohorts/current",
        tags=["cohorts"],
        operation_id="setCurrentCohort",
        dependencies=[refuse_when_immutable("Changing a cohort")],
    )
    def set_current_cohort(user: str, body: CohortMembers) -> CohortState:
        """Set the current cohort's members (adding or removing one is sending the list it becomes)."""
        safe_component(user, "user")
        return _with_downloads(user, cohorts.set_current(user, check_cohort_members(body.members, user)))

    @app.post(
        "/api/users/{user}/cohorts/new",
        tags=["cohorts"],
        operation_id="startNewCohort",
        dependencies=[refuse_when_immutable("Changing a cohort")],
    )
    def start_new_cohort(user: str, body: CohortMembers) -> CohortState:
        """Start a new current cohort (empty, or with the given members); the replaced one is kept as previous."""
        safe_component(user, "user")
        return _with_downloads(user, cohorts.start_new(user, check_cohort_members(body.members, user), body.name.strip()))

    @app.put(
        "/api/users/{user}/cohorts/current/name",
        tags=["cohorts"],
        operation_id="nameCurrentCohort",
        dependencies=[refuse_when_immutable("Changing a cohort")],
    )
    def name_current_cohort(user: str, body: CohortName) -> CohortState:
        """Name the current cohort (an empty name unnames it); its members stay as they are."""
        safe_component(user, "user")
        return _with_downloads(user, cohorts.set_current_name(user, body.name.strip()))

    @app.post(
        "/api/users/{user}/cohorts/restore",
        tags=["cohorts"],
        operation_id="restorePreviousCohort",
        dependencies=[refuse_when_immutable("Changing a cohort")],
    )
    def restore_previous_cohort(user: str) -> CohortState:
        """Make the previous cohort current again; the current one becomes previous."""
        safe_component(user, "user")
        try:
            return _with_downloads(user, cohorts.restore_previous(user))
        except NoPreviousCohort as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"{user} has no previous cohort") from exc

    def _cohort_id(cohort_id: str) -> str:
        """The id when it has the shape ``new_cohort_id`` gives, else 404 (no cohort can have it)."""
        if not COHORT_ID_PATTERN.fullmatch(cohort_id):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"No cohort {cohort_id!r}")
        return cohort_id

    def _not_found(exc: CohortNotFound) -> HTTPException:
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"No cohort {exc.args[0]!r}")

    @app.post(
        "/api/users/{user}/cohorts",
        tags=["cohorts"],
        operation_id="createCohort",
        status_code=status.HTTP_201_CREATED,
        dependencies=[refuse_when_immutable("Changing a cohort")],
    )
    def create_cohort(user: str, body: CohortCreate, response: Response) -> Cohort:
        """A new cohort, first in the list."""
        safe_component(user, "user")
        cohort = cohorts.create_cohort(user, body.name.strip(), check_cohort_members(body.members, user),
                                       body.description.strip())
        response.headers["Location"] = f"/api/users/{user}/cohorts/{cohort.cohort_id}"
        return _one_with_downloads(user, cohort)

    @app.get("/api/users/{user}/cohorts/{cohort_id}", tags=["cohorts"], operation_id="getCohort")
    def get_cohort(user: str, cohort_id: str) -> Cohort:
        """One cohort, or 404."""
        _public_only(safe_component(user, "user"))
        try:
            return _one_with_downloads(user, cohorts.get_cohort(user, _cohort_id(cohort_id)))
        except CohortNotFound as exc:
            raise _not_found(exc) from exc

    @app.patch(
        "/api/users/{user}/cohorts/{cohort_id}",
        tags=["cohorts"],
        operation_id="changeCohort",
        dependencies=[refuse_when_immutable("Changing a cohort")],
    )
    def change_cohort(user: str, cohort_id: str, body: CohortChange) -> Cohort:
        """Rename a cohort, set its description or members; what the body leaves out stays."""
        safe_component(user, "user")
        _cohort_id(cohort_id)
        members = None if body.members is None else check_cohort_members(body.members, user)
        try:
            changed = cohorts.update_cohort(
                user, cohort_id,
                name=None if body.name is None else body.name.strip(),
                members=members,
                description=None if body.description is None else body.description.strip(),
            )
        except CohortNotFound as exc:
            raise _not_found(exc) from exc
        return _one_with_downloads(user, changed)

    @app.get("/api/prs/scores", tags=["prs"], operation_id="searchPrsScores")
    def search_prs_scores(
        query: str = Query("", max_length=200, description="Words to find in a score's names, trait or concept"),
        limit: int = Query(50, ge=1, le=500),
        offset: int = Query(0, ge=0),
    ) -> prs_catalog.PrsScorePage:
        """PGS Catalog scores to choose from (GRCh38, quarantined ones left out), searched as the Reflex PRS tab
        searches: curated ones first, each saying whether it gives a percentile."""
        return prs_catalog.search_scores(query, limit, offset)

    @app.get("/api/users/{user}/cohorts/{cohort_id}/prs", tags=["cohorts"], operation_id="getCohortPrs")
    def get_cohort_prs(user: str, cohort_id: str) -> cohort_prs.CohortPrs:
        """Every polygenic score any member has, side by side: from a cohort PRS job, else from the old UI's PRS tab,
        each cell saying which. Reading scores nothing."""
        _public_only(safe_component(user, "user"))
        try:
            cohort = cohorts.get_cohort(user, _cohort_id(cohort_id))
        except CohortNotFound as exc:
            raise _not_found(exc) from exc
        return cohort_prs.cohort_prs(cohort.members)

    @app.get("/api/users/{user}/cohorts/{cohort_id}/prs/chart", tags=["cohorts"], operation_id="getCohortPrsChart")
    def get_cohort_prs_chart(
        user: str,
        cohort_id: str,
        pgs_ids: Annotated[str, Query(description="Comma-separated PGS Catalog ids, usually one trait's")],
    ) -> dict[str, Any]:
        """just-prs's distribution chart (a Vega-Lite spec, the PRS tab's chart) of these scores, each member's
        results as their own series; a trait's ids from ``GET .../prs`` ``traits`` make its By trait chart. 422 when
        no member has one of them scored against a reference distribution."""
        _public_only(safe_component(user, "user"))
        try:
            cohort = cohorts.get_cohort(user, _cohort_id(cohort_id))
        except CohortNotFound as exc:
            raise _not_found(exc) from exc
        return _prs_chart(cohort.members, pgs_ids)

    @app.get("/api/samples/{user}/{sample}/prs", tags=["samples"], operation_id="getSamplePrs")
    def get_sample_prs(user: str, sample: str) -> cohort_prs.CohortPrs:
        """One sample's polygenic scores, as a cohort of one: its cohort-job scores, else the old UI's PRS tab's,
        grouped by trait. Reading scores nothing."""
        _public_only(safe_component(user, "user"))
        return cohort_prs.cohort_prs([_listed_sample(user, sample).sample_id])

    @app.get("/api/samples/{user}/{sample}/prs/chart", tags=["samples"], operation_id="getSamplePrsChart")
    def get_sample_prs_chart(
        user: str,
        sample: str,
        pgs_ids: Annotated[str, Query(description="Comma-separated PGS Catalog ids, usually one trait's")],
    ) -> dict[str, Any]:
        """just-prs's distribution chart (Vega-Lite) of these scores for this sample; 422 as for a cohort's."""
        _public_only(safe_component(user, "user"))
        return _prs_chart([_listed_sample(user, sample).sample_id], pgs_ids)

    @app.post(
        "/api/users/{user}/cohorts/{cohort_id}/prs",
        tags=["cohorts"],
        operation_id="scoreCohortPrs",
        status_code=status.HTTP_202_ACCEPTED,
        dependencies=[refuse_when_immutable("Scoring polygenic scores")],
    )
    def score_cohort_prs(user: str, cohort_id: str, body: PrsStart, response: Response) -> JobView:
        """Score the ids for every member in a worker process (each against their own inferred ancestry, about 40 s
        a score uncached); answers at once with the job. A member not prepared yet (not downloaded, not annotated)
        is refused, naming it."""
        safe_component(user, "user")
        try:
            cohort = cohorts.get_cohort(user, _cohort_id(cohort_id))
        except CohortNotFound as exc:
            raise _not_found(exc) from exc
        try:
            pgs_ids = normalize_pgs_ids(body.pgs_ids)
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        if not cohort.members:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="The cohort has no members")
        unready = {m: r for m in cohort.members if (r := cohort_prs.not_ready_reason(m)) is not None}
        if unready:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                                detail="; ".join(f"{m}: {r}" for m, r in unready.items()))
        record = jobs.create_prs_job(cohort.members, PrsRequest(
            user=user, pgs_ids=pgs_ids, sample_dirs=[str(cohort_prs.sample_dir(m)) for m in cohort.members]))
        log_message(message_type="api:cohort_prs_started", job_id=record.job_id, cohort=cohort_id, pgs_ids=pgs_ids)
        response.headers["Location"] = f"/api/jobs/{record.job_id}"
        return server._view(record)

    @app.delete(
        "/api/users/{user}/cohorts/{cohort_id}",
        tags=["cohorts"],
        operation_id="deleteCohort",
        status_code=status.HTTP_204_NO_CONTENT,
        dependencies=[refuse_when_immutable("Changing a cohort")],
    )
    def delete_cohort(user: str, cohort_id: str) -> Response:
        """Remove a cohort from the list; the comparisons written for it stay."""
        safe_component(user, "user")
        try:
            cohorts.delete_cohort(user, _cohort_id(cohort_id))
        except CohortNotFound as exc:
            raise _not_found(exc) from exc
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @app.post(
        "/api/users/{user}/comparisons",
        tags=["cohorts"],
        operation_id="startComparison",
        status_code=status.HTTP_202_ACCEPTED,
        dependencies=[refuse_when_immutable("Comparing samples")],
    )
    def start_comparison(user: str, body: ComparisonStart, response: Response) -> JobView:
        """Compare the samples in one report (RM20), in a worker process; answers at once with the job.

        A module whose version differs between the samples ends the job as failed, naming the module and each
        sample's version, unless ``allow_mismatch``.
        """
        safe_component(user, "user")
        if len(set(body.samples)) != len(body.samples):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="A sample is listed more than once")
        sample_dirs = [annotated_sample_dir(s) for s in body.samples]
        labels = comparison_labels(body.samples, body.labels)
        record = jobs.create_comparison_job(
            body.samples,
            ComparisonRequest(
                sample_dirs=[str(d) for d in sample_dirs],
                labels=labels,
                out_dir=str(cohorts.comparisons_dir(user)),
                user=user,
                allow_mismatch=body.allow_mismatch,
            ),
        )
        log_message(message_type="api:comparison_started", job_id=record.job_id, samples=body.samples, labels=labels)
        response.headers["Location"] = f"/api/jobs/{record.job_id}"
        return server._view(record)

    @app.get("/api/users/{user}/comparisons", tags=["cohorts"], operation_id="listComparisons")
    def list_comparisons(user: str) -> list[ComparisonFile]:
        """The user's written comparisons, newest first."""
        return list_comparison_files(user)

    @app.get(
        "/api/users/{user}/comparisons/{name}",
        tags=["cohorts"],
        operation_id="getComparison",
        response_class=FileResponse,
        responses={200: {"content": {"text/html": {}}, "description": "The comparison as it was written"}},
    )
    def get_comparison(user: str, name: str) -> FileResponse:
        """One comparison's HTML, byte for byte."""
        return FileResponse(resolve_comparison_file(user, name), media_type="text/html")

    dist = ui_dist if ui_dist is not None else default_ui_dist()
    if (dist / "index.html").is_file():
        # Mounted last, so every route above (and /docs, /openapi.json) is matched before the files.
        app.mount("/", StaticFiles(directory=dist, html=True), name="ui")
    return app


app = create_app()
