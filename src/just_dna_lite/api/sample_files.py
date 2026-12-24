"""A sample's files for the HTTP API: the run's data files (what the Reflex UI's Files tab lists), their table
preview, their download, export to VCF, and the input preview of the normalized genome.

Every path here is built from a user and a sample that `app.safe_component` already checked, and a file is
served only when it is one this module lists (so a name is never joined onto a directory unchecked) and it
resolves inside the sample's folder (so a symlink cannot lead out of it).

Table pages are O(page) (CLAUDE.md, "Grid pages must be O(page)"): an unsorted page is a ``slice`` of a
``scan_parquet``; a sorted one is sorted once into a cached parquet, keyed on the source's path, size, mtime
and the sort, and then sliced. The cache lives under the MCP's interim folder, never ``/tmp`` (often RAM).
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import polars as pl
from just_dna_pipelines.annotation.module_prs import NORMALIZED_PARQUET_NAME
from just_dna_pipelines.annotation.resources import get_user_output_dir
from just_dna_pipelines.annotation.restoration import (
    FILTERED_OUT_SITES_NAME,
    UNREAD_SITES_SUFFIX,
)
from just_dna_pipelines.annotation.vcf_export_logic import (
    VCF_EXPORTS_DIRNAME,
    VCF_EXTENSIONS,
)
from just_dna_pipelines.lite_mcp import jobs
from just_dna_pipelines.lite_mcp.catalog import lite_mcp_dir
from just_dna_pipelines.lite_mcp.jobs import JobRecord
from just_dna_pipelines.lite_mcp.sample_qc import normalization_record
from pydantic import BaseModel, Field

from just_dna_lite.api.table_filters import BadFilter, filter_expr

#: Rows one table page may hold.
MAX_PAGE_ROWS = 1000
DEFAULT_PAGE_ROWS = 100
#: Sorted copies kept; the least recently read go first.
SORT_CACHE_MAX_FILES = 32
SORT_CACHE_DIRNAME = "table_sort_cache"
MODULES_DIRNAME = "modules"

OutputKind = Literal["weights", "phenotypes", "annotations", "studies", "data", "ensembl", "vcf_export"]
OutputFolder = Literal["modules", "sample", "vcf_exports"]

_LOCKS: dict[str, threading.Lock] = {}
_LOCKS_GUARD = threading.Lock()


class NotFound(Exception):
    """No such file of this sample."""


class Invalid(Exception):
    """A request this module cannot meet (an unknown column, a file that is not a table)."""


class Busy(Exception):
    """An export of this sample is already being written."""


class OutputFile(BaseModel):
    """One data file of a sample's runs."""

    name: str
    kind: OutputKind = Field(description="weights, phenotypes, annotations, studies, data (a module's parquet), "
                                         "ensembl (the Ensembl annotation) or vcf_export")
    module: str = Field(description="The module the file belongs to (`ensembl`, `all` for the combined VCF)")
    folder: OutputFolder = Field(description="Where it lies in the sample's folder")
    size_bytes: int
    modified_at: str = Field(description="ISO-8601, UTC")
    url: str = Field(description="Download (attachment)")
    table_url: str | None = Field(None, description="Paged table preview; parquet files only")


class TableColumn(BaseModel):
    name: str
    dtype: str = Field(description="The Polars dtype, as Polars prints it")


class TablePage(BaseModel):
    """A page of a parquet table. ``total`` is the count of the rows the filters keep (the table's row count
    without filters, which ``unfiltered_total`` always is); ``rows`` holds rows ``offset`` up to
    ``offset + limit`` of those in ``sort`` order (the file's own order when ``sort`` is null). NaN and
    infinite numbers read as null, binary values as hex, dates and times as text."""

    columns: list[TableColumn]
    rows: list[dict[str, Any]]
    total: int
    unfiltered_total: int
    offset: int
    limit: int
    sort: str | None = None
    descending: bool = False
    filters: list[str] = Field(default_factory=list, description="The filters applied, as given "
                                                                 "(`column:op[:value]`, joined with AND)")


class NormalizationCounts(BaseModel):
    """What normalization recorded on its ``user_vcf_normalized`` materialization; null where it did not."""

    rows_before_filter: int | None = Field(None, description="VCF records before the quality filter")
    rows_after_filter: int | None = Field(None, description="Records the quality filter kept")
    rows_removed: int | None = None
    kept_depth_unstated: int | None = Field(None, description="Kept with no depth stated (judged by FILTER)")
    kept_qual_unstated: int | None = Field(None, description="Kept with no QUAL stated (judged by FILTER)")
    quality_filters_hash: str | None = None
    normalization_version: int | None = None


class InputPreview(BaseModel):
    """The sample's normalized genome, the input every annotation reads."""

    sample_id: str
    status: Literal["ready", "not_normalized"]
    normalization: NormalizationCounts = Field(default_factory=NormalizationCounts)
    filtered_out_sites: int | None = Field(
        None, description="Positions whose records the quality filter dropped; null when the file predates the "
                          "record (restoration is then off for the sample)")
    filtered_out_url: str | None = Field(None, description="Paged table of those positions, when recorded")
    table: TablePage | None = None


class VcfExportRequest(BaseModel):
    """The body of ``POST /api/samples/{user}/{sample}/vcf-exports``; the ``user_vcf_exports`` asset's config."""

    modules: list[str] | None = Field(None, description="Only these modules' weights; default every one")
    compression: Literal["gz", "bgz", "none"] = "gz"
    combined: bool = Field(True, description="Also all_annotations: every call of the genome with each module's "
                                             "columns joined in (reads the whole genome: slow on a WGS)")


def _lock_for(key: str) -> threading.Lock:
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(key, threading.Lock())


def sample_dir(user: str, sample: str) -> Path:
    return get_user_output_dir() / user / sample


def _modified_at(stat: os.stat_result) -> str:
    return datetime.fromtimestamp(stat.st_mtime, tz=UTC).isoformat()


def _module_parquet_kind(name: str) -> tuple[OutputKind, str]:
    """The Reflex UI's reading of a ``modules/`` file name (`UploadState._apply_output_files`)."""
    stem = name.removesuffix(".parquet")
    for suffix in ("weights", "phenotypes", "annotations", "studies"):
        if f"_{suffix}" in stem:
            module = (stem.replace("_weights", "").replace("_phenotypes", "")
                      .replace("_annotations", "").replace("_studies", ""))
            return suffix, module  # type: ignore[return-value]
    return "data", stem


def _candidates(folder: Path) -> list[tuple[Path, OutputKind, str, OutputFolder]]:
    """Every output file of a sample's folder, with its kind, module and place."""
    found: list[tuple[Path, OutputKind, str, OutputFolder]] = []
    modules = folder / MODULES_DIRNAME
    if modules.is_dir():
        for path in sorted(modules.glob("*.parquet")):
            if path.name.endswith(UNREAD_SITES_SUFFIX) or path.name.startswith("."):
                continue  # the run's record of why a position has no row, not an output to browse
            kind, module = _module_parquet_kind(path.name)
            found.append((path, kind, module, "modules"))
    if folder.is_dir():
        for path in sorted(folder.glob("*_ensembl_annotated.parquet")):
            found.append((path, "ensembl", "ensembl", "sample"))
    exports = folder / VCF_EXPORTS_DIRNAME
    if exports.is_dir():
        for path in sorted(exports.iterdir()):
            if path.name.startswith(".") or not path.name.endswith(VCF_EXTENSIONS):
                continue  # a dot name is an export still being written
            module = path.name.split(".vcf")[0].removesuffix("_annotated")
            found.append((path, "vcf_export", "all" if module == "all_annotations" else module, "vcf_exports"))
    return [item for item in found if item[0].is_file()]


def _inside(path: Path, folder: Path) -> bool:
    return path.resolve().is_relative_to(folder.resolve())


def list_outputs(user: str, sample: str) -> list[OutputFile]:
    """A sample's data files, newest first (ties by name), as the Reflex UI's Files tab lists them."""
    folder = sample_dir(user, sample)
    base = f"/api/samples/{user}/{sample}/outputs"
    listed = [(path, path.stat(), kind, module, place) for path, kind, module, place in _candidates(folder)
              if _inside(path, folder)]
    listed.sort(key=lambda item: (-item[1].st_mtime, item[0].name))
    return [
        OutputFile(
            name=path.name, kind=kind, module=module, folder=place, size_bytes=stat.st_size,
            modified_at=_modified_at(stat), url=f"{base}/{path.name}",
            table_url=f"{base}/{path.name}/table" if path.suffix == ".parquet" else None,
        )
        for path, stat, kind, module, place in listed
    ]


def resolve_output(user: str, sample: str, name: str) -> Path:
    """The listed output file called *name*; NotFound for any other name."""
    folder = sample_dir(user, sample)
    for path, _, _, _ in _candidates(folder):
        if path.name == name and _inside(path, folder):
            return path
    raise NotFound(f"No output file {name!r} for {user}/{sample}")


def _sorted_copy(source: Path, column: str, descending: bool) -> Path:
    """*source* sorted by *column* (nulls last, ties in file order), written once and reused while the source
    is unchanged."""
    stat = source.stat()
    key = hashlib.sha256(json.dumps(
        [str(source.resolve()), stat.st_size, stat.st_mtime_ns, column, descending]).encode()).hexdigest()
    cache = lite_mcp_dir() / SORT_CACHE_DIRNAME
    target = cache / f"{key}.parquet"
    with _lock_for(str(target)):
        if target.is_file():
            os.utime(target)  # read recently: the pruning keeps it
            return target
        cache.mkdir(parents=True, exist_ok=True)
        partial = cache / f".{key}.{uuid.uuid4().hex}.parquet"
        try:
            (pl.scan_parquet(source)
             .sort(column, descending=descending, nulls_last=True, maintain_order=True)
             .sink_parquet(partial))
            os.replace(partial, target)
        finally:
            partial.unlink(missing_ok=True)
    _prune_sort_cache(cache)
    return target


def _prune_sort_cache(cache: Path) -> None:
    copies = sorted((p for p in cache.glob("*.parquet") if not p.name.startswith(".")),
                    key=lambda p: p.stat().st_mtime, reverse=True)
    for stale in copies[SORT_CACHE_MAX_FILES:]:
        stale.unlink(missing_ok=True)


def _json_rows(frame: pl.DataFrame) -> list[dict[str, Any]]:
    """Rows as JSON values: Polars writes NaN and infinity as null and dates as text; binary goes as hex."""
    binary = [name for name, dtype in frame.schema.items() if dtype == pl.Binary]
    if binary:
        frame = frame.with_columns(pl.col(binary).bin.encode("hex"))
    return json.loads(frame.write_json()) if frame.width else [{} for _ in range(frame.height)]


def table_page(path: Path, offset: int, limit: int, sort: str | None = None, descending: bool = False,
               filters: list[str] | None = None) -> TablePage:
    """Rows ``offset`` to ``offset + limit`` of the parquet at *path*, in *sort* order when given.

    *filters* (`table_filters`: ``column:op[:value]``, joined with AND) are applied lazily to the file, or to
    its sorted copy, before the page is cut: the copy is the whole file's, shared by every filter, and the
    scan stops once the page is full. The count of the rows kept is one scan of the filtered columns.
    """
    if path.suffix != ".parquet":
        raise Invalid(f"{path.name} is not a table (only parquet files have a preview)")
    limit = min(limit, MAX_PAGE_ROWS)
    lf = pl.scan_parquet(path)
    schema = lf.collect_schema()
    if sort is not None:
        if sort not in schema:
            raise Invalid(f"{path.name} has no column {sort!r}")
        if schema[sort].is_nested():
            raise Invalid(f"Column {sort!r} holds {schema[sort]} values, which have no order")
    given = list(filters or ())
    try:
        keep = filter_expr(given, schema)
    except BadFilter as refused:
        raise Invalid(f"{path.name}: {refused}") from refused
    unfiltered_total = int(lf.select(pl.len()).collect().item())
    total = unfiltered_total if keep is None else int(lf.filter(keep).select(pl.len()).collect().item())
    source = _sorted_copy(path, sort, descending) if sort is not None else path
    rows = pl.scan_parquet(source)
    if keep is not None:
        rows = rows.filter(keep)
    page = rows.slice(offset, limit).collect()
    return TablePage(
        columns=[TableColumn(name=name, dtype=str(dtype)) for name, dtype in schema.items()],
        rows=_json_rows(page), total=total, unfiltered_total=unfiltered_total, offset=offset, limit=limit,
        sort=sort, descending=descending, filters=given,
    )


def _counts(record: dict[str, Any]) -> NormalizationCounts:
    after = record.get("rows_after_filter", record.get("row_count"))
    return NormalizationCounts(
        rows_before_filter=record.get("rows_before_filter"), rows_after_filter=after,
        rows_removed=record.get("rows_removed"), kept_depth_unstated=record.get("kept_depth_unstated"),
        kept_qual_unstated=record.get("kept_qual_unstated"),
        quality_filters_hash=record.get("quality_filters_hash"),
        normalization_version=record.get("normalization_version"),
    )


def input_preview(user: str, sample: str, offset: int, limit: int, sort: str | None,
                  descending: bool, filters: list[str] | None = None) -> InputPreview:
    """A page of the normalized genome, with normalization's counts and the positions the filter dropped."""
    sample_id = f"{user}/{sample}"
    folder = sample_dir(user, sample)
    normalized = folder / NORMALIZED_PARQUET_NAME
    if not normalized.is_file() or not _inside(normalized, folder):
        return InputPreview(sample_id=sample_id, status="not_normalized")
    filtered = folder / FILTERED_OUT_SITES_NAME
    recorded = filtered.is_file() and _inside(filtered, folder)
    return InputPreview(
        sample_id=sample_id, status="ready", normalization=_counts(normalization_record(sample_id)),
        filtered_out_sites=int(pl.scan_parquet(filtered).select(pl.len()).collect().item()) if recorded else None,
        filtered_out_url=f"/api/samples/{user}/{sample}/input/filtered-out" if recorded else None,
        table=table_page(normalized, offset, limit, sort, descending, filters),
    )


def filtered_out_page(user: str, sample: str, offset: int, limit: int, sort: str | None,
                      descending: bool, filters: list[str] | None = None) -> TablePage:
    folder = sample_dir(user, sample)
    filtered = folder / FILTERED_OUT_SITES_NAME
    if not filtered.is_file() or not _inside(filtered, folder):
        raise NotFound(f"{user}/{sample} has no record of the positions its quality filter dropped")
    return table_page(filtered, offset, limit, sort, descending, filters)


def export_vcfs(user: str, sample: str, request: VcfExportRequest) -> JobRecord:
    """Start a job writing the sample's VCF exports as the ``user_vcf_exports`` asset writes them, in a worker
    (``lite_mcp.vcf_export_worker``), never in the API: the combined export of a genome held 48 GB here
    (2026-12-22). NotFound when the sample has no module results; Busy while another export of it is active."""
    folder = sample_dir(user, sample)
    modules_dir = folder / MODULES_DIRNAME
    available = {p.name.removesuffix("_weights.parquet") for p in modules_dir.glob("*_weights.parquet")} \
        if modules_dir.is_dir() else set()
    if not available:
        raise NotFound(f"{user}/{sample} has no module results to export; annotate it first")
    missing = sorted(set(request.modules or ()) - available)
    if missing:
        raise Invalid(f"{user}/{sample} has no results for {', '.join(missing)}; it has {', '.join(sorted(available))}")
    sample_id = f"{user}/{sample}"
    with _lock_for(f"export:{folder}"):
        if any(r.kind == "vcf_export" and r.vcf_export is not None and r.vcf_export.sample_id == sample_id
               for r in jobs.active_jobs()):
            raise Busy(f"An export of {sample_id} is already being written")
        return jobs.create_vcf_export_job(jobs.VcfExportRequest(
            user=user, sample_id=sample_id, modules=request.modules, compression=request.compression,
            combined=request.combined))