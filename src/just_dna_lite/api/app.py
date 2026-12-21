"""The just-dna-lite HTTP API (docs/UI_REWRITE_PLAN.md, stage 1).

Every route answers with what the MCP server (``just_dna_pipelines.lite_mcp``) answers for the same
question: the routes call its tool functions, its catalog and its job store, and add only what HTTP
needs (status codes, a server-sent event stream of a job, report files, the public demo's
refusals). A job started here is the MCP's job: the same ``job.json`` on disk, the same worker
process, visible through either door and in the Dagster UI. No route does annotation work in this
process.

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
from fastapi import Depends, FastAPI, HTTPException, Query, Response, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastmcp.exceptions import ToolError
from pydantic import BaseModel, Field

from just_dna_pipelines.annotation.annotation_runner import ensure_dagster_home
from just_dna_pipelines.annotation.resources import get_user_output_dir, get_workspace_root
from just_dna_pipelines.lite_mcp import catalog, jobs, server
from just_dna_pipelines.lite_mcp.catalog import InstallResult, ModuleSummary, SampleListing
from just_dna_pipelines.lite_mcp.jobs import JobRecord
from just_dna_pipelines.lite_mcp.server import JobView, SampleResult, ServerStatus
from just_dna_pipelines.lite_mcp.validation import ValidationReport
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

    dist = ui_dist if ui_dist is not None else default_ui_dist()
    if (dist / "index.html").is_file():
        # Mounted last, so every route above (and /docs, /openapi.json) is matched before the files.
        app.mount("/", StaticFiles(directory=dist, html=True), name="ui")
    return app


app = create_app()
