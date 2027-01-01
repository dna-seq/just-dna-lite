"""The just-dna-lite HTTP API (docs/UI_REWRITE_PLAN.md, stage 1).

Every route answers with what the MCP server (``just_dna_pipelines.lite_mcp``) answers for the same
question: the routes call its tool functions, its catalog and its job store, and add only what HTTP
needs (status codes, a server-sent event stream of a job, report files, the public demo's
refusals). A job started here is the MCP's job: the same ``job.json`` on disk, the same worker
process, visible through either door and in the Dagster UI. No route does annotation work in this
process.

A user's cohorts (``cohorts.json``, :mod:`just_dna_pipelines.lite_mcp.cohorts`) are the sample panel's state, and a
cohort's comparison (RM20) is a job of kind ``comparison``: its spawned worker (``lite_mcp.compare_worker``) runs the
Dagster job ``compare_samples_job``, which writes into the user's ``comparisons/`` folder.

``create_app()`` builds the app; ``app`` is the instance ``uvicorn just_dna_lite.api.app:app``
serves. The OpenAPI schema is FastAPI's own, at ``/openapi.json``.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Any, Literal, Optional

from eliot import log_message
from fastapi import BackgroundTasks, Depends, FastAPI, File, Form, HTTPException, Query, Request, Response, UploadFile, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastmcp.exceptions import ToolError
from pydantic import BaseModel, Field, ValidationError

from just_dna_pipelines.annotation.annotation_runner import ensure_dagster_home
from just_dna_pipelines.annotation.resources import get_user_output_dir, get_workspace_root
from just_dna_pipelines.lite_mcp import (
    catalog,
    cohort_ops,
    cohort_prs,
    cohorts,
    conversion_data,
    jobs,
    prediction_ops,
    prs_catalog,
    reading,
    sample_qc,
    samples,
    server,
)
from just_dna_pipelines.lite_mcp.cohort_ops import COHORT_DESCRIPTION_MAX, COHORT_NAME_MAX, ComparisonFile
from just_dna_pipelines.lite_mcp import cohorts as cohorts_store
from just_dna_pipelines.lite_mcp.cohorts import Cohort, CohortState
from just_dna_pipelines.lite_mcp.examples import ExampleCohortView
from just_dna_pipelines.lite_mcp.catalog import InstallResult, ModuleSummary, SampleInfo, SampleListing
from just_dna_pipelines.lite_mcp.jobs import JobRecord
from just_dna_pipelines.lite_mcp.prediction_ops import Busy
from just_dna_pipelines.lite_mcp.server import JobView, SampleResult, ServerStatus
from just_dna_pipelines.lite_mcp.validation import ValidationReport
from just_dna_pipelines.input_formats import InputFormat, accepted_formats
from just_dna_pipelines.module_config import is_immutable_mode
from just_dna_pipelines.prs_files import DEFAULT_BASIS, ScoreBasis
from just_dna_pipelines.species import SPECIES, Species, SpeciesCapabilities, SpeciesStatus, UnknownSpecies, species_filter
from just_dna_lite.api.table_filters import BadFilter, filter_expr
from just_dna_lite.api import demo
from just_dna_lite.api import store as store_api
from just_dna_lite.api import sample_files
from just_dna_lite.api.sample_files import (
    DEFAULT_PAGE_ROWS,
    MAX_PAGE_ROWS,
    InputPreview,
    OutputFile,
    TablePage,
    VcfExportRequest,
)
from just_dna_lite.api import (
    ancestry,
    kinship,
    local_model,
    own_modules,
    predictions,
    registry,
    registry_account,
    reruns,
    site,
)
from just_dna_lite.api.guards import PUBLIC_USER, immutable_refusal, refuse_when_immutable, safe_component
from just_dna_lite.api.guards import public_only as _public_only
from just_dna_lite.api.site import SitePages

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
    vcf_samples: dict[str, str] = Field(default_factory=dict, description="For a VCF holding several samples: the sample column to read, keyed by the entry of `samples` it is for")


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
    kind: Literal["annotation", "prediction"] = Field(
        "annotation", description="`prediction`: written by a prediction model (POST .../predictions), not a module run")


class CohortMembers(BaseModel):
    """The body of the cohort routes that set members: sample ids (user/sample), in order, no repeats."""

    members: list[str] = Field(default_factory=list, description="Sample ids from /api/samples")
    name: str = Field("", max_length=COHORT_NAME_MAX, description="A new cohort's name (POST .../cohorts/new only)")


class CohortName(BaseModel):
    """The body of ``PUT /api/users/{user}/cohorts/current/name``: the current cohort's name, empty to unname it."""

    name: str = Field(max_length=COHORT_NAME_MAX, description="Shown in place of the members' names; trimmed")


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


class PrsQuestion(BaseModel):
    """What a local model would be asked about one result, whole, so a reader can see what is sent."""

    question: str


def _score_basis(
    against: Optional[str] = Query(None, description="Read against this reference group (AFR, AMR, EAS, EUR, SAS) "
                                   "instead of each person's own"),
    as_read: bool = Query(False, description="The results that count only the positions the file lists"),
) -> ScoreBasis:
    """The reading of scores a request asks for; a group there is none of is a 422."""
    try:
        return ScoreBasis(against=against, as_read=as_read)
    except ValidationError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, exc.errors()[0]["msg"]) from exc


#: How the scores a route serves were read (`prs_files.ScoreBasis`); reading scores nothing, so a score nobody was
#: scored for that way comes with empty cells.
Basis = Annotated[ScoreBasis, Depends(_score_basis)]
ModelsCounted = Annotated[cohort_prs.ModelScope, Query(description="The score models the summary counts: rated High, High "
                                                       "or Moderate, every one that read half of its variants, or all")]


class PrsStart(BaseModel):
    """The body of ``POST /api/users/{user}/cohorts/{cohort_id}/prs``: PGS Catalog ids to score for every member."""

    pgs_ids: list[str] = Field(min_length=1, description="PGS followed by six digits each; at most `JUST_DNA_PRS_MAX_IDS` (200) a request, a larger set is refused with 400 and sent as several")
    basis: ScoreBasis = Field(default_factory=ScoreBasis, description="Another reference group, or only the positions the "
                              "file lists; left out: the person's own group, missing positions of a whole genome read as "
                              "the usual letters")


class DownloadStart(BaseModel):
    """The body of ``POST /api/users/{user}/downloads``: public genomes to fetch, by the ids they will get."""

    samples: list[str] = Field(min_length=1, description="Sample ids from a cohort's not_downloaded (or an example's)")


class ReadingStart(BaseModel):
    """The body of ``POST /api/users/{user}/readings``: the samples whose files to read."""

    samples: list[str] = Field(min_length=1, description="Sample ids (user/sample)")


class ZenodoImportStart(BaseModel):
    """The body of ``POST /api/users/{user}/zenodo-imports``: the record whose VCF to import."""

    record: str = Field(min_length=1, max_length=300,
                        description="The record's address (https://zenodo.org/records/N), its DOI or its number")
    species: str = Field("", max_length=samples.DETAIL_TEXT_MAX,
                         description="The sample's species, saved before its file is read; human when empty")


class ComparisonStart(BaseModel):
    """The body of ``POST /api/users/{user}/comparisons``: the samples of a cohort, compared in one report (RM20)."""

    samples: list[str] = Field(min_length=2, description="Two or more sample ids (user/sample); one nothing was run on yet is annotated first")
    labels: Optional[list[str]] = Field(None, description="A name per sample, in order; default: each sample's name")
    allow_mismatch: bool = Field(False, description="Compare even when a module's version differs, saying so in its section")


class SampleSpecies(BaseModel):
    """A sample's species set against the vocabulary, with what the app can do for it."""

    sample_id: str
    species: Optional[str] = Field(description="The species as saved for the sample; null when never given")
    species_id: Optional[str] = Field(description="Its id in GET /api/species; null when the text names no known species")
    species_status: SpeciesStatus
    capabilities: SpeciesCapabilities


def _species_filter(species: Optional[str]) -> Optional[str]:
    """A `?species=` filter as a vocabulary id; 422 when it names no known species."""
    if not species:
        return None
    try:
        return species_filter(species)
    except UnknownSpecies as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc


class VariantRows(BaseModel):
    total: int
    offset: int
    rows: list[dict[str, Any]]


def _bad_request(exc: Exception) -> HTTPException:
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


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
            kind="prediction" if prediction_ops.is_prediction_report(path.name) else "annotation",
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


@contextmanager
def ops_errors(invalid_status: int = status.HTTP_400_BAD_REQUEST) -> Iterator[None]:
    """`cohort_ops`'s refusals as HTTP: no such thing is 404, a request it cannot meet *invalid_status*."""
    try:
        yield
    except cohort_ops.NotFound as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except cohort_ops.Unprocessable as exc:   # narrower than Invalid: a parent link that cannot be
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    except Busy as exc:                        # narrower than Invalid: what was asked for is already going on
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except cohort_ops.Invalid as exc:
        raise HTTPException(status_code=invalid_status, detail=str(exc)) from exc
    except cohort_ops.NotForSpecies as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except cohort_ops.Failed as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc)) from exc
    except cohorts_store.CohortFileBroken as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@contextmanager
def file_errors() -> Iterator[None]:
    """`sample_files`' refusals as HTTP: 404 no such file, 400 a request it cannot meet, 409 an export running."""
    try:
        yield
    except sample_files.NotFound as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except sample_files.Invalid as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except sample_files.Busy as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@contextmanager
def filter_errors() -> Iterator[None]:
    """A filter a list cannot apply is a 400 saying why."""
    try:
        yield
    except BadFilter as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


def sample_parts(user: str, sample: str) -> tuple[str, str]:
    """*user* and *sample* as two plain path components a reader may read (the public user alone on a demo)."""
    _public_only(safe_component(user, "user"))
    return user, safe_component(sample, "sample")


PageOffset = Annotated[int, Query(ge=0, description="First row of the page")]
PageLimit = Annotated[int, Query(ge=1, le=MAX_PAGE_ROWS, description="Rows in the page")]
PageSort = Annotated[str | None, Query(description="Column to sort by (nulls last, ties in file order)")]
PageDescending = Annotated[bool, Query(description="Sort descending")]
PageFilters = Annotated[list[str] | None, Query(
    alias="filter",
    description="Keep only the rows this allows; repeat it for several, joined with AND. `column:op:value` with "
                "op one of contains (case-insensitive substring of text; any element of a list), eq, gt, lt, ge, "
                "le; or `column:null` / `column:notnull`. The value is read by the column's type (400 otherwise) "
                "and may hold colons; `total` is then the count of the rows kept.")]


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


def _no_sort_on_demo(sort: Optional[str]) -> None:
    """A sorted page is cut from a sorted copy of the whole file: on the public demo any visitor's ?sort= would write
    one per file and column (the review, 2026-12-22). Paging in file order stays."""
    if sort is not None and is_immutable_mode():
        raise immutable_refusal("Sorting a table")


def read_job_record(job_id: str) -> JobRecord:
    """The job, reconciled with its worker as the MCP does it; 404 when there is none."""
    if is_immutable_mode():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"No job {job_id!r}")
    try:
        return server.read_job(job_id)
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
    server.settle_dead_jobs()
    demo.prepare_demo_in_background()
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

    @app.exception_handler(prs_catalog.CatalogUnavailable)
    def catalog_unavailable(_request: Request, exc: prs_catalog.CatalogUnavailable) -> JSONResponse:
        """The score catalog's files could not be downloaded: a sentence for the page, on every route that reads them."""
        return JSONResponse({"detail": str(exc)}, status_code=status.HTTP_503_SERVICE_UNAVAILABLE)

    @app.get("/api/status", tags=["status"], operation_id="getStatus")
    def get_status() -> ApiStatus:
        """Which checkout this is and what it holds."""
        found = server.status().model_dump()
        if is_immutable_mode():  # this machine's folders are no visitor's business (the review, 2026-12-22)
            found.update(workspace_root="", dagster_home="", input_dir="", output_dir="", active_jobs=[])
        return ApiStatus(**found, immutable_mode=is_immutable_mode())

    @app.get("/api/species", tags=["species"], operation_id="listSpecies")
    def list_species() -> list[Species]:
        """The species the app knows: id, names, NCBI taxon id, known assemblies and what can be done for each
        (annotation modules, polygenic scores, ancestry, restoration, predictions, liftover). A UI shows a tab only
        where the sample's species has the capability."""
        return list(SPECIES)

    @app.get("/api/samples/formats", tags=["samples"], operation_id="listInputFormats")
    def list_input_formats() -> list[InputFormat]:
        """The genotype files the app takes as a sample: every VCF layout just-vcf reads (kind ``sequencing``) and
        the genotyping-chip exports run end to end here (kind ``chip``), each with a label for a reader, the file
        names it comes under, how it is recognised (by content, never by name) and what a position the file does
        not list means. A listed sample's ``input_format`` is one of these ids."""
        return accepted_formats()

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
    def get_report(user: str, sample: str, name: str) -> Response:
        """One report's HTML: byte for byte, or with the Local model button while a local model is set up."""
        return local_model.serve_report(resolve_report_file(user, sample, name))

    @app.get(
        "/api/reports/{user}/{sample}/{name}/download",
        tags=["reports"],
        operation_id="downloadReport",
        response_class=FileResponse,
        responses={200: {"content": {"text/html": {}}, "description": "The report, as an attachment"}},
    )
    def download_report(user: str, sample: str, name: str) -> FileResponse:
        """One report's HTML as a file to save (``Content-Disposition: attachment``), byte for byte."""
        return FileResponse(resolve_report_file(user, sample, name), media_type="text/html", filename=name)

    @app.get("/api/samples/{user}/{sample}/outputs", tags=["files"], operation_id="listOutputFiles")
    def list_output_files(user: str, sample: str) -> list[OutputFile]:
        """A sample's data files, newest first: each module's parquets (``modules/``, without the run's
        ``*_unread_sites.parquet``), the Ensembl annotation and the VCF exports, as a sample's Files tab
        lists them."""
        return sample_files.list_outputs(*sample_parts(user, sample))

    @app.get(
        "/api/samples/{user}/{sample}/outputs/{name}",
        tags=["files"],
        operation_id="downloadOutputFile",
        response_class=FileResponse,
        responses={200: {"content": {"application/octet-stream": {}}, "description": "The file, as an attachment"}},
    )
    def download_output_file(user: str, sample: str, name: str) -> FileResponse:
        """One listed data file, byte for byte, as an attachment; any name the listing does not hold is a 404."""
        user, sample = sample_parts(user, sample)
        with file_errors():
            path = sample_files.resolve_output(user, sample, safe_component(name, "file name"))
        return FileResponse(path, media_type="application/octet-stream", filename=name)

    @app.get("/api/samples/{user}/{sample}/outputs/{name}/table", tags=["files"], operation_id="getOutputTable")
    def get_output_table(user: str, sample: str, name: str, offset: PageOffset = 0,
                         limit: PageLimit = DEFAULT_PAGE_ROWS, sort: PageSort = None,
                         descending: PageDescending = False, filters: PageFilters = None) -> TablePage:
        """A page of a listed parquet file: its columns and dtypes, the rows, and the table's row count. A sorted
        page is cut from a sorted copy made once per file version and sort, so paging stays O(page)."""
        user, sample = sample_parts(user, sample)
        _no_sort_on_demo(sort)
        with file_errors():
            path = sample_files.resolve_output(user, sample, safe_component(name, "file name"))
            return sample_files.table_page(path, offset, limit, sort, descending, filters)

    @app.post(
        "/api/samples/{user}/{sample}/vcf-exports",
        tags=["files"],
        operation_id="exportVcf",
        status_code=status.HTTP_202_ACCEPTED,
        dependencies=[refuse_when_immutable("Exporting to VCF")],
    )
    def export_vcf(user: str, sample: str, body: VcfExportRequest, response: Response) -> JobView:
        """Start writing the sample's annotations as VCFs into its ``vcf_exports/`` (the
        ``user_vcf_exports`` asset's files): ``{module}_annotated``, ``ensembl_annotated`` when there is an Ensembl
        annotation, and ``all_annotations``. A job of kind ``vcf_export`` in its own worker, never in the API (the
        combined export of a genome held 48 GB here); its ``output_path`` is the folder once written. 409 while
        another export of the sample is active, 404 when it has no module results."""
        user, sample = sample_parts(user, sample)
        with file_errors():
            record = sample_files.export_vcfs(user, sample, body)
        log_message(message_type="api:vcf_export_started", sample=f"{user}/{sample}", job_id=record.job_id)
        response.headers["Location"] = f"/api/jobs/{record.job_id}"
        return server._view(record)

    @app.get("/api/samples/{user}/{sample}/input", tags=["files"], operation_id="getInputPreview")
    def get_input_preview(user: str, sample: str, offset: PageOffset = 0, limit: PageLimit = DEFAULT_PAGE_ROWS,
                          sort: PageSort = None, descending: PageDescending = False,
                          filters: PageFilters = None) -> InputPreview:
        """A page of the sample's normalized genome (``user_vcf_normalized.parquet``, what every annotation reads),
        normalization's counts (records before and after the quality filter) and how many positions the filter
        dropped; ``status: not_normalized`` before normalization."""
        user, sample = sample_parts(user, sample)
        _no_sort_on_demo(sort)
        with file_errors():
            return sample_files.input_preview(user, sample, offset, limit, sort, descending, filters)

    @app.get("/api/samples/{user}/{sample}/input/filtered-out", tags=["files"], operation_id="getFilteredOutSites")
    def get_filtered_out_sites(user: str, sample: str, offset: PageOffset = 0, limit: PageLimit = DEFAULT_PAGE_ROWS,
                               sort: PageSort = None, descending: PageDescending = False,
                               filters: PageFilters = None) -> TablePage:
        """A page of the positions whose records the quality filter dropped (``chrom``, ``start``); 404 for a
        normalized file that predates the record."""
        user, sample = sample_parts(user, sample)
        _no_sort_on_demo(sort)
        with file_errors():
            return sample_files.filtered_out_page(user, sample, offset, limit, sort, descending, filters)

    @app.get("/api/modules", tags=["modules"], operation_id="listModules")
    def list_modules(
        contains: Annotated[Optional[str], Query(description="Case-insensitive substring filter on the name")] = None,
        refresh: Annotated[bool, Query(description="Re-run discovery first")] = False,
        species: Annotated[Optional[str], Query(description="Only modules for this species: an id from /api/species, or a name")] = None,
    ) -> list[ModuleSummary]:
        """Annotation modules this installation discovers, each with the species and assembly it is for."""
        if refresh and is_immutable_mode():
            raise immutable_refusal("Re-running module discovery")
        return server.list_modules(contains=contains, refresh=refresh, species=_species_filter(species))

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

    @app.get("/api/modules/{name}/download", tags=["modules"], operation_id="downloadModule")
    def download_module(name: str, background: BackgroundTasks) -> FileResponse:
        """A module of this machine as a zip of every file in its folder, which *Add your own module* takes back."""
        safe_component(name, "module name")
        info = next((m for m in server.list_modules() if m.name == name), None)
        if info is None or info.local_dir is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"No module named {name!r} is on this machine")
        packed = own_modules.pack_module(Path(info.local_dir))
        background.add_task(packed.unlink, missing_ok=True)
        return FileResponse(packed, media_type="application/zip", filename=f"{name}.zip", background=background)

    @app.get("/api/store/stores", tags=["store"], operation_id="listStores")
    def list_stores() -> list[store_api.StoreInfo]:
        """The module stores (registries) this installation knows, the default one marked."""
        return store_api.list_stores()

    @app.get("/api/store/modules", tags=["store"], operation_id="browseStore")
    def browse_store(
        store: Annotated[Optional[str], Query(description="A store key from /api/store/stores; the default if absent")] = None,
        q: Annotated[Optional[str], Query(description="Search text")] = None,
        page: Annotated[int, Query(ge=1)] = 1,
        per_page: Annotated[int, Query(ge=1, le=100)] = 50,
        species: Annotated[Optional[str], Query(description="Only modules for this species: an id from /api/species, or a name")] = None,
        assembly: Annotated[Optional[str], Query(max_length=80, description="Only modules whose positions are on this reference assembly")] = None,
        group: Annotated[Optional[store_api.StoreGroup], Query(description="One of the store's listings; without it the store hides test namespaces")] = None,
        namespace: Annotated[Optional[str], Query(description="Only modules of this namespace")] = None,
        sort: Annotated[store_api.StoreSort, Query(description="The store's order")] = "name",
    ) -> store_api.StorePage:
        """A page of the store's modules, each with the version installed here (or null), whether it is a default,
        and the species and assembly it is for. ``species`` and ``assembly`` leave the other modules out."""
        return store_api.browse(store, q, page, per_page, species=_species_filter(species), assembly=assembly or None, group=group,
                                namespace=namespace, sort=sort)

    @app.get("/api/store/missing-defaults", tags=["store"], operation_id="listMissingDefaultModules")
    def list_missing_defaults() -> list[store_api.MissingDefault]:
        """The default modules that are neither installed nor removed by the user: a start while the store was out of
        reach leaves some out, and a report made then looks complete. Read from disk, never from the store. Empty in a
        public demo, whose visitors can install nothing."""
        return [] if is_immutable_mode() else store_api.missing()

    @app.get("/api/store/modules/{namespace}/{name}/versions", tags=["store"], operation_id="listStoreModuleVersions")
    def list_store_module_versions(
        namespace: str, name: str,
        store: Annotated[Optional[str], Query(description="A store key from /api/store/stores; the default if absent")] = None,
    ) -> list[store_api.StoreVersion]:
        """The versions of a store module that may be installed, newest first, each with its date and notes."""
        return store_api.versions(safe_component(namespace, "namespace"), safe_component(name, "module name"), store)

    @app.post(
        "/api/store/modules/{namespace}/{name}/install",
        tags=["store"],
        operation_id="installStoreModule",
        status_code=status.HTTP_201_CREATED,
        dependencies=[refuse_when_immutable("Installing a module")],
    )
    def install_store_module(namespace: str, name: str, body: store_api.StoreInstall) -> store_api.StoreInstalled:
        """Install a store module (its latest version unless one is named), replacing an older install."""
        return store_api.install(safe_component(namespace, "namespace"), safe_component(name, "module name"), body)

    @app.delete(
        "/api/store/modules/{namespace}/{name}",
        tags=["store"],
        operation_id="removeStoreModule",
        dependencies=[refuse_when_immutable("Removing a module")],
    )
    def remove_store_module(namespace: str, name: str) -> store_api.StoreRemoval:
        """Remove an installed store module; a default module stays removed on the next start."""
        return store_api.remove(safe_component(namespace, "namespace"), safe_component(name, "module name"))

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
                user=safe_component(body.user, "user"),
                ensembl=body.ensembl,
                reuse_normalized=body.reuse_normalized,
                pgs_ids=body.pgs_ids,
                vcf_samples=body.vcf_samples,
            )
        except ToolError as exc:
            raise _bad_request(exc) from exc
        log_message(message_type="api:annotation_started", job_id=view.job_id, samples=len(body.samples), modules=view.modules)
        response.headers["Location"] = f"/api/jobs/{view.job_id}"
        return view

    @app.get("/api/jobs", tags=["jobs"], operation_id="listJobs")
    def list_jobs(limit: Annotated[int, Query(ge=1, le=100)] = 10) -> list[JobView]:
        """Recent jobs, newest first. None on the public demo, which starts none and whose job records name this
        machine's folders and logs."""
        if is_immutable_mode():
            return []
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

    @app.get("/api/users/{user}/example-cohorts", tags=["cohorts"], operation_id="listExampleCohorts")
    def list_example_cohorts(user: str) -> list[ExampleCohortView]:
        """The configured example cohorts of public genomes, each member as it stands for *user*: on this machine
        (its sample id) or not downloaded yet (the id it will get)."""
        _public_only(safe_component(user, "user"))
        with ops_errors():
            return cohort_ops.list_example_cohorts(user)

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
        with ops_errors():
            cohort = cohort_ops.add_example_cohort(safe_component(user, "user"), example_id)
        response.headers["Location"] = f"/api/users/{user}/cohorts/{cohort.cohort_id}"
        return cohort

    @app.post(
        "/api/users/{user}/samples",
        tags=["samples"],
        operation_id="uploadSample",
        status_code=status.HTTP_201_CREATED,
        dependencies=[refuse_when_immutable("Uploading a genome")],
    )
    def upload_sample(user: str, response: Response, file: UploadFile = File(...),
                      species: str = Form("", max_length=samples.DETAIL_TEXT_MAX,
                                          description="The sample's species, saved before its file is read; human when empty"),
                      replace: bool = Query(False, description="Overwrite a sample of the same file name")) -> SampleInfo:
        """Add a genotype file to *user*'s samples, and register it: a VCF
        (``.vcf``, ``.vcf.gz``) or a genotyping-chip export of ``GET /api/samples/formats`` (``.txt``, ``.txt.gz``
        or the ``.zip`` as downloaded). A chip-named file is read for what it holds before it is kept: one that
        is no genotype file in an accepted format is a 400 whose ``detail`` is the sentence to show, and nothing
        is kept. 409 when a file of that name is there and ``replace`` is not set, or when another file of the
        folder already is that sample (``a.vcf`` beside an uploaded ``a.txt``). The app then reads the file by itself, in
        a job of kind ``normalize`` that ``GET /api/jobs`` lists."""
        safe_component(user, "user")
        filename = safe_component(Path(file.filename or "").name, "file name")
        try:
            path = samples.store_upload(user, filename, file.file, replace=replace)
        except samples.NotASample as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        except samples.SampleExists as exc:
            held = str(exc)
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(f"{user} already has {filename}; send replace=true to overwrite it" if held == filename
                        else f"{user} already has this sample as {held}; remove it first, or rename the file"),
            ) from exc
        partition_key = samples.register_source(user, path)
        if species.strip():
            samples.write_details(partition_key, samples.SampleDetailsChange(species=species.strip()))
        reading.read_new_files(user, [partition_key])
        log_message(message_type="api:sample_uploaded", sample=partition_key, size_bytes=path.stat().st_size)
        info = next(s for s in catalog.list_samples(user).samples if s.sample_id == partition_key)
        response.headers["Location"] = f"/api/samples/{user}/{info.sample}/reports"
        return info

    @app.post(
        "/api/users/{user}/readings",
        tags=["samples"],
        operation_id="startReading",
        status_code=status.HTTP_202_ACCEPTED,
        dependencies=[refuse_when_immutable("Reading a genome")],
    )
    def start_reading(user: str, body: ReadingStart, response: Response) -> JobView:
        """Read the files of samples, the step before every analysis, in a worker process; answers at once with the job.
        An upload does this by itself: this is for files that were here before, and to try again. A sample already being
        read is left out, and 409 when that is all of them."""
        with ops_errors():
            record = reading.start_reading(safe_component(user, "user"), body.samples)
        log_message(message_type="api:reading_started", job_id=record.job_id, samples=body.samples)
        response.headers["Location"] = f"/api/jobs/{record.job_id}"
        return server._view(record)

    @app.post(
        "/api/users/{user}/readings/waiting",
        tags=["samples"],
        operation_id="startWaitingReadings",
        dependencies=[refuse_when_immutable("Reading a genome")],
    )
    def start_waiting_readings(user: str) -> list[JobView]:
        """Read every file of this folder and its cohorts that nothing has read yet: the page asks when it finds one, so
        a file copied into the folder needs no click. One job per file, so that each can be stopped on its own; a file
        whose last reading was stopped or failed is left as it is. Answers with the jobs started, often none."""
        with ops_errors():
            started = reading.start_waiting_files(safe_component(user, "user"))
        if started:
            log_message(message_type="api:waiting_readings_started", job_ids=[r.job_id for r in started])
        return [server._view(record) for record in started]

    @app.delete(
        "/api/samples/{user}/{sample}",
        tags=["samples"],
        operation_id="deleteSample",
        status_code=status.HTTP_204_NO_CONTENT,
        dependencies=[refuse_when_immutable("Deleting a genome")],
    )
    def delete_sample(user: str, sample: str) -> Response:
        """Remove a sample's VCF; its outputs and reports stay, and a cohort that lists it
        names it under ``missing``."""
        sample_id = f"{safe_component(user, 'user')}/{safe_component(sample, 'sample')}"
        found = next((s for s in catalog.list_samples(user).samples if s.sample_id == sample_id), None)
        if found is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"No sample {sample_id!r}")
        samples.delete_vcf(Path(found.vcf_path))
        log_message(message_type="api:sample_deleted", sample=sample_id)
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @app.get("/api/samples/{user}/{sample}/details", tags=["samples"], operation_id="getSampleDetails")
    def get_sample_details(user: str, sample: str) -> samples.SampleDetails:
        """A sample's details (species, build, subject, sex, tissue, study, notes, custom fields) as either UI last
        saved them."""
        _public_only(safe_component(user, "user"))
        with ops_errors():
            return cohort_ops.sample_details(user, sample)

    @app.get("/api/samples/{user}/{sample}/species", tags=["samples"], operation_id="getSampleSpecies")
    def get_sample_species(user: str, sample: str) -> SampleSpecies:
        """The sample's species against the vocabulary and what the app can do for it, the fields the sample
        listing carries: ``species_status`` is ``recognised``, ``not_given`` (read as human) or ``unrecognised``
        (no capability at all, never read as human)."""
        _public_only(safe_component(user, "user"))
        with ops_errors():
            found = cohort_ops.listed_sample(user, sample)
        return SampleSpecies(sample_id=found.sample_id, species=found.species, species_id=found.species_id,
                             species_status=found.species_status, capabilities=found.capabilities)

    @app.get("/api/samples/{user}/{sample}/qc", tags=["samples"], operation_id="getSampleQc")
    def get_sample_qc(user: str, sample: str) -> sample_qc.SampleQc:
        """The sample's sequencing quality as normalization left it: records kept and dropped, SNVs and indels,
        het/hom and Ti/Tv, depth and GQ spread, callset scope, calls per chromosome, chrX heterozygosity, phasing,
        inferred ancestry. Computed once per normalized file (about 10 s for a genome) and cached beside it;
        ``status: not_normalized`` before normalization. A null field is one the file does not state."""
        _public_only(safe_component(user, "user"))
        with ops_errors():
            return cohort_ops.sample_quality(user, sample)

    @app.patch(
        "/api/samples/{user}/{sample}/details",
        tags=["samples"],
        operation_id="changeSampleDetails",
        dependencies=[refuse_when_immutable("Changing a sample's details")],
    )
    def change_sample_details(user: str, sample: str, body: samples.SampleDetailsChange) -> samples.SampleDetails:
        """Change some of a sample's details; what the body leaves out stays."""
        with ops_errors():
            return cohort_ops.change_sample_details(safe_component(user, "user"), sample, body)

    @app.get("/api/conversion-data", tags=["samples"], operation_id="getConversionData")
    def get_conversion_data() -> conversion_data.ConversionData:
        """Whether files on GRCh37 and genotyping-chip files can be read here, which samples wait for the data that
        takes, its size, and its download if one goes on. A public demo reads no new file, so it asks for nothing."""
        return conversion_data.ConversionData(ready=True) if is_immutable_mode() else conversion_data.state()

    @app.post(
        "/api/conversion-data",
        tags=["samples"],
        operation_id="downloadConversionData",
        status_code=status.HTTP_202_ACCEPTED,
        dependencies=[refuse_when_immutable("Downloading the conversion data")],
    )
    def download_conversion_data(response: Response) -> JobView:
        """Fetch the data that converts GRCh37 and chip files, in a worker process; answers at once with the job. The
        files that waited are read by themselves afterwards. 409 while it is going on or already here, 400 on a full disk."""
        with ops_errors():
            record = conversion_data.start()
        log_message(message_type="api:conversion_data_started", job_id=record.job_id)
        response.headers["Location"] = f"/api/jobs/{record.job_id}"
        return server._view(record)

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
        with ops_errors():
            record = cohort_ops.start_download(safe_component(user, "user"), body.samples)
        log_message(message_type="api:download_started", job_id=record.job_id, samples=body.samples)
        response.headers["Location"] = f"/api/jobs/{record.job_id}"
        return server._view(record)

    @app.post(
        "/api/users/{user}/zenodo-imports",
        tags=["samples"],
        operation_id="importFromZenodo",
        status_code=status.HTTP_202_ACCEPTED,
        dependencies=[refuse_when_immutable("Importing a genome from Zenodo")],
    )
    def import_from_zenodo(user: str, body: ZenodoImportStart, response: Response) -> JobView:
        """Import the VCF of an open, permissively licensed Zenodo record into *user*'s folder, in a worker process
        (a job of kind ``download``); answers at once with the job. A text naming no Zenodo record is a 400 here;
        a closed record, one under another licence, one without a VCF or a file name *user* already has fails the
        job with the reason."""
        with ops_errors():
            record = cohort_ops.start_zenodo_import(safe_component(user, "user"), body.record, body.species.strip())
        log_message(message_type="api:zenodo_import_started", job_id=record.job_id, record=record.samples[0].requested)
        response.headers["Location"] = f"/api/jobs/{record.job_id}"
        return server._view(record)

    @app.get("/api/users/{user}/cohorts", tags=["cohorts"], operation_id="getCohorts")
    def get_cohorts(user: str) -> CohortState:
        """The user's cohorts, newest first, with the first two also as ``current`` and ``previous`` (empty when
        none was saved)."""
        _public_only(safe_component(user, "user"))
        with ops_errors():
            return cohort_ops.list_cohorts(user)

    @app.put(
        "/api/users/{user}/cohorts/current",
        tags=["cohorts"],
        operation_id="setCurrentCohort",
        dependencies=[refuse_when_immutable("Changing a cohort")],
    )
    def set_current_cohort(user: str, body: CohortMembers) -> CohortState:
        """Set the current cohort's members (adding or removing one is sending the list it becomes)."""
        with ops_errors():
            return cohort_ops.set_current(safe_component(user, "user"), body.members)

    @app.post(
        "/api/users/{user}/cohorts/new",
        tags=["cohorts"],
        operation_id="startNewCohort",
        dependencies=[refuse_when_immutable("Changing a cohort")],
    )
    def start_new_cohort(user: str, body: CohortMembers) -> CohortState:
        """Start a new current cohort (empty, or with the given members); the replaced one is kept as previous."""
        with ops_errors():
            return cohort_ops.start_new(safe_component(user, "user"), body.members, body.name)

    @app.put(
        "/api/users/{user}/cohorts/current/name",
        tags=["cohorts"],
        operation_id="nameCurrentCohort",
        dependencies=[refuse_when_immutable("Changing a cohort")],
    )
    def name_current_cohort(user: str, body: CohortName) -> CohortState:
        """Name the current cohort (an empty name unnames it); its members stay as they are."""
        with ops_errors():
            return cohort_ops.name_current(safe_component(user, "user"), body.name)

    @app.post(
        "/api/users/{user}/cohorts/restore",
        tags=["cohorts"],
        operation_id="restorePreviousCohort",
        dependencies=[refuse_when_immutable("Changing a cohort")],
    )
    def restore_previous_cohort(user: str) -> CohortState:
        """Make the previous cohort current again; the current one becomes previous."""
        with ops_errors():
            return cohort_ops.restore_previous(safe_component(user, "user"))

    @app.post(
        "/api/users/{user}/cohorts",
        tags=["cohorts"],
        operation_id="createCohort",
        status_code=status.HTTP_201_CREATED,
        dependencies=[refuse_when_immutable("Changing a cohort")],
    )
    def create_cohort(user: str, body: CohortCreate, response: Response) -> Cohort:
        """A new cohort, first in the list."""
        with ops_errors():
            cohort = cohort_ops.create_cohort(safe_component(user, "user"), body.name, body.members, body.description)
        response.headers["Location"] = f"/api/users/{user}/cohorts/{cohort.cohort_id}"
        return cohort

    @app.get("/api/users/{user}/cohorts/{cohort_id}", tags=["cohorts"], operation_id="getCohort")
    def get_cohort(user: str, cohort_id: str) -> Cohort:
        """One cohort, or 404."""
        _public_only(safe_component(user, "user"))
        with ops_errors():
            return cohort_ops.get_cohort(user, cohort_id)

    @app.patch(
        "/api/users/{user}/cohorts/{cohort_id}",
        tags=["cohorts"],
        operation_id="changeCohort",
        dependencies=[refuse_when_immutable("Changing a cohort")],
    )
    def change_cohort(user: str, cohort_id: str, body: CohortChange) -> Cohort:
        """Rename a cohort, set its description or members; what the body leaves out stays."""
        with ops_errors():
            return cohort_ops.change_cohort(safe_component(user, "user"), cohort_id, name=body.name,
                                            description=body.description, members=body.members)

    @app.get("/api/prs/scores", tags=["prs"], operation_id="searchPrsScores")
    def search_prs_scores(
        query: str = Query("", max_length=200, description="Words to find in a score's names, trait or concept"),
        limit: int = Query(50, ge=1, le=500),
        offset: int = Query(0, ge=0),
        sort: Optional[prs_catalog.ScoreSort] = Query(None, description="Order the whole list by this column; empty cells last"),
        descending: bool = Query(False),
        filters: PageFilters = None,
    ) -> prs_catalog.PrsScorePage:
        """PGS Catalog scores to choose from (GRCh38, quarantined ones left out): curated ones first, each saying whether it gives a percentile."""
        with filter_errors():
            return prs_catalog.search_scores(query, limit, offset, sort, descending,
                                             lambda schema: filter_expr(filters or [], schema))

    @app.get("/api/prs/traits", tags=["prs"], operation_id="searchPrsTraits")
    def search_prs_traits(
        query: str = Query("", max_length=200, description="Words to find in a trait's label or any of its scores"),
        group_by: prs_catalog.TraitGroupBy = Query("concept", description="concept (the PRS tab's default), ontology or reported"),
        limit: int = Query(50, ge=1, le=500),
        offset: int = Query(0, ge=0),
        sort: Optional[prs_catalog.TraitSort] = Query(None, description="Order the whole list by this column; empty cells last"),
        descending: bool = Query(False),
        filters: PageFilters = None,
    ) -> prs_catalog.PrsTraitPage:
        """The catalog's traits, each with its scores, grouped by trait, largest
        first; a trait is kept whole when its label or any of its scores matches."""
        with filter_errors():
            return prs_catalog.search_traits(query, group_by, limit, offset, sort, descending,
                                             lambda schema: filter_expr(filters or [], schema))

    @app.get("/api/users/{user}/cohorts/{cohort_id}/prs/summary", tags=["cohorts"], operation_id="getCohortPrsSummary")
    def get_cohort_prs_summary(
        user: str,
        cohort_id: str,
        pgs_ids: Annotated[str, Query(description="Comma-separated PGS Catalog ids, usually one trait's")],
        names: Annotated[Optional[list[str]], Query(description="One name per member, in order")] = None,
        basis: Basis = DEFAULT_BASIS,
        models: ModelsCounted = "high_moderate",
    ) -> cohort_prs.TraitSummary:
        """Each member's summary cards for these scores (the PRS tab's trait report): median percentile over the High
        and Moderate models, spread, most reliable model, absolute risk or why there is none."""
        _public_only(safe_component(user, "user"))
        with ops_errors(status.HTTP_422_UNPROCESSABLE_CONTENT):
            return cohort_ops.cohort_summary(user, cohort_id, pgs_ids.split(","), names, basis, models)

    @app.get("/api/samples/{user}/{sample}/prs/summary", tags=["samples"], operation_id="getSamplePrsSummary")
    def get_sample_prs_summary(
        user: str,
        sample: str,
        pgs_ids: Annotated[str, Query(description="Comma-separated PGS Catalog ids, usually one trait's")],
        names: Annotated[Optional[list[str]], Query(description="The sample's name")] = None,
        basis: Basis = DEFAULT_BASIS,
        models: ModelsCounted = "high_moderate",
    ) -> cohort_prs.TraitSummary:
        """This sample's summary cards for these scores, as for a cohort's."""
        _public_only(safe_component(user, "user"))
        with ops_errors(status.HTTP_422_UNPROCESSABLE_CONTENT):
            return cohort_ops.sample_summary(user, sample, pgs_ids.split(","), names, basis, models)

    @app.get("/api/users/{user}/cohorts/{cohort_id}/prs", tags=["cohorts"], operation_id="getCohortPrs")
    def get_cohort_prs(user: str, cohort_id: str, basis: Basis = DEFAULT_BASIS) -> cohort_prs.CohortPrs:
        """Every polygenic score any member has, side by side: from a cohort PRS job, else from the old UI's PRS tab,
        each cell saying which. Reading scores nothing."""
        _public_only(safe_component(user, "user"))
        with ops_errors():
            return cohort_ops.cohort_scores(user, cohort_id, basis)

    @app.get("/api/users/{user}/cohorts/{cohort_id}/prs/chart", tags=["cohorts"], operation_id="getCohortPrsChart")
    def get_cohort_prs_chart(
        user: str,
        cohort_id: str,
        pgs_ids: Annotated[str, Query(description="Comma-separated PGS Catalog ids, usually one trait's")],
        names: Annotated[Optional[list[str]], Query(description="The series' names, one per member in order (repeat the parameter); default each sample's name")] = None,
        basis: Basis = DEFAULT_BASIS,
    ) -> dict[str, Any]:
        """just-prs's distribution chart (a Vega-Lite spec, the PRS tab's chart) of these scores, each member's
        results as their own series; a trait's ids from ``GET .../prs`` ``traits`` make its By trait chart. 422 when
        no member has one of them scored against a reference distribution."""
        _public_only(safe_component(user, "user"))
        with ops_errors(status.HTTP_422_UNPROCESSABLE_CONTENT):
            return cohort_ops.cohort_chart(user, cohort_id, pgs_ids.split(","), names, basis)

    @app.get("/api/samples/{user}/{sample}/prs", tags=["samples"], operation_id="getSamplePrs")
    def get_sample_prs(user: str, sample: str, basis: Basis = DEFAULT_BASIS) -> cohort_prs.CohortPrs:
        """One sample's polygenic scores, as a cohort of one: its cohort-job scores, else the old UI's PRS tab's,
        grouped by trait. Reading scores nothing."""
        _public_only(safe_component(user, "user"))
        with ops_errors():
            return cohort_ops.sample_scores(user, sample, basis)

    @app.get("/api/samples/{user}/{sample}/prs/{pgs_id}/question", tags=["samples"], operation_id="getPrsQuestion")
    def get_prs_question(user: str, sample: str, pgs_id: str, basis: Basis = DEFAULT_BASIS) -> PrsQuestion:
        """The question about this sample's saved result for one score, to send to ``POST /api/explain-local``. 404
        when it is not scored. Nothing is sent anywhere by this."""
        _public_only(safe_component(user, "user"))
        with ops_errors(status.HTTP_422_UNPROCESSABLE_CONTENT):
            return PrsQuestion(question=cohort_ops.sample_question(user, sample, pgs_id, basis))

    @app.get("/api/samples/{user}/{sample}/prs/{pgs_id}/variants", tags=["samples"], operation_id="downloadPrsVariants")
    def download_prs_variants(
        user: str,
        sample: str,
        pgs_id: str,
        background: BackgroundTasks,
        top: int = Query(100, ge=0, le=100_000, description="How many, largest effect on this person's score first; 0 is all"),
        file_format: Literal["csv", "parquet"] = Query("csv", alias="format"),
        basis: Basis = DEFAULT_BASIS,
    ) -> FileResponse:
        """The variants that move this sample's score most, each with its weight, the copies the person has and what it
        adds: all of them add up to the score. 404 when the score has no saved result."""
        _public_only(safe_component(user, "user"))
        with ops_errors(status.HTTP_422_UNPROCESSABLE_CONTENT):
            table = cohort_ops.score_variants(user, sample, pgs_id, top or None, f".{file_format}", basis)
        background.add_task(shutil.rmtree, table.parent, ignore_errors=True)
        return FileResponse(table, filename=table.name, background=background,
                            media_type="text/csv" if file_format == "csv" else "application/vnd.apache.parquet")

    @app.get("/api/samples/{user}/{sample}/prs/chart", tags=["samples"], operation_id="getSamplePrsChart")
    def get_sample_prs_chart(
        user: str,
        sample: str,
        pgs_ids: Annotated[str, Query(description="Comma-separated PGS Catalog ids, usually one trait's")],
        names: Annotated[Optional[list[str]], Query(description="The series' names, one per member in order (repeat the parameter); default each sample's name")] = None,
        basis: Basis = DEFAULT_BASIS,
    ) -> dict[str, Any]:
        """just-prs's distribution chart (Vega-Lite) of these scores for this sample; 422 as for a cohort's."""
        _public_only(safe_component(user, "user"))
        with ops_errors(status.HTTP_422_UNPROCESSABLE_CONTENT):
            return cohort_ops.sample_chart(user, sample, pgs_ids.split(","), names, basis)

    @app.post(
        "/api/users/{user}/cohorts/{cohort_id}/prs",
        tags=["cohorts"],
        operation_id="scoreCohortPrs",
        status_code=status.HTTP_202_ACCEPTED,
        dependencies=[refuse_when_immutable("Scoring polygenic scores")],
    )
    def score_cohort_prs(user: str, cohort_id: str, body: PrsStart, response: Response) -> JobView:
        """Score the ids for every member in a worker process (each against their own inferred ancestry, about 40 s
        a score uncached); answers at once with the job. A file nothing has read yet is read first; a member
        whose file is not on this machine is refused, naming it."""
        with ops_errors():
            record = cohort_ops.start_cohort_scoring(safe_component(user, "user"), cohort_id, body.pgs_ids, body.basis)
        log_message(message_type="api:cohort_prs_started", job_id=record.job_id, cohort=cohort_id,
                    pgs_ids=record.prs.pgs_ids if record.prs else [])
        response.headers["Location"] = f"/api/jobs/{record.job_id}"
        return server._view(record)

    @app.post(
        "/api/samples/{user}/{sample}/prs",
        tags=["samples"],
        operation_id="scoreSamplePrs",
        status_code=status.HTTP_202_ACCEPTED,
        dependencies=[refuse_when_immutable("Scoring polygenic scores")],
    )
    def score_sample_prs(user: str, sample: str, body: PrsStart, response: Response) -> JobView:
        """Score the ids for this genome in a worker process, as a cohort of one; answers at once with the job."""
        with ops_errors():
            record = cohort_ops.start_sample_scoring(safe_component(user, "user"), sample, body.pgs_ids, body.basis)
        response.headers["Location"] = f"/api/jobs/{record.job_id}"
        return server._view(record)

    @app.delete(
        "/api/users/{user}/cohorts/{cohort_id}/prs",
        tags=["cohorts"],
        operation_id="removeCohortPrs",
        dependencies=[refuse_when_immutable("Removing polygenic scores")],
    )
    def remove_cohort_prs(
        user: str, cohort_id: str, pgs_ids: Annotated[str, Query(description="Comma-separated PGS Catalog ids")],
    ) -> list[str]:
        """Remove these scores' saved results of every member and answer with the ids removed; genomes and written
        reports stay. 404 when nobody had one, 400 while an analysis of a member runs."""
        with ops_errors():
            return cohort_ops.remove_cohort_scores(safe_component(user, "user"), cohort_id, pgs_ids.split(","))

    @app.delete(
        "/api/samples/{user}/{sample}/prs",
        tags=["samples"],
        operation_id="removeSamplePrs",
        dependencies=[refuse_when_immutable("Removing polygenic scores")],
    )
    def remove_sample_prs(
        user: str, sample: str, pgs_ids: Annotated[str, Query(description="Comma-separated PGS Catalog ids")],
    ) -> list[str]:
        """Remove these scores' saved results of one sample, as for a cohort."""
        with ops_errors():
            return cohort_ops.remove_sample_scores(safe_component(user, "user"), sample, pgs_ids.split(","))

    @app.delete(
        "/api/users/{user}/cohorts/{cohort_id}",
        tags=["cohorts"],
        operation_id="deleteCohort",
        status_code=status.HTTP_204_NO_CONTENT,
        dependencies=[refuse_when_immutable("Changing a cohort")],
    )
    def delete_cohort(user: str, cohort_id: str) -> Response:
        """Remove a cohort from the list; the comparisons written for it stay."""
        with ops_errors():
            cohort_ops.delete_cohort(safe_component(user, "user"), cohort_id)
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

        When a module's version differs between the samples, the job annotates the outdated ones again with the
        modules installed now, then compares; ``allow_mismatch`` compares them as they are.
        """
        with ops_errors():
            record = cohort_ops.start_comparison(safe_component(user, "user"), body.samples, body.labels,
                                                 body.allow_mismatch)
        log_message(message_type="api:comparison_started", job_id=record.job_id, samples=body.samples)
        response.headers["Location"] = f"/api/jobs/{record.job_id}"
        return server._view(record)

    @app.get("/api/users/{user}/comparisons", tags=["cohorts"], operation_id="listComparisons")
    def list_comparisons(user: str) -> list[ComparisonFile]:
        """The user's written comparisons, newest first."""
        _public_only(safe_component(user, "user"))
        with ops_errors():
            return cohort_ops.list_comparisons(user)

    @app.get(
        "/api/users/{user}/comparisons/{name}",
        tags=["cohorts"],
        operation_id="getComparison",
        response_class=FileResponse,
        responses={200: {"content": {"text/html": {}}, "description": "The comparison as it was written"}},
    )
    def get_comparison(user: str, name: str) -> Response:
        """One comparison's HTML: byte for byte, or with the Local model button while a local model is set up."""
        return local_model.serve_report(resolve_comparison_file(user, name))

    app.include_router(predictions.router)
    app.include_router(ancestry.router)
    app.include_router(kinship.router)
    app.include_router(local_model.router)
    app.include_router(registry.router)
    app.include_router(registry_account.router)
    app.include_router(own_modules.router)
    app.include_router(reruns.router)
    app.include_router(site.router)

    dist = ui_dist if ui_dist is not None else default_ui_dist()
    if (dist / "index.html").is_file():
        # Mounted last, so every route above (and /docs, /openapi.json) is matched before the files.
        app.mount("/", SitePages(directory=dist, html=True), name="ui")
    return app


app = create_app()
