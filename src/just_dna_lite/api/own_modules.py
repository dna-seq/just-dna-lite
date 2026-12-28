"""Your own module over HTTP: upload a module as a zip, have it checked, and get it compiled or installed.

Two shapes are accepted, told apart by what the zip holds (at its top or in its one folder):

* **A spec** (``module_spec.yaml`` and a lead table such as ``variants.csv``): validated at once with the
  compiler's ``validate_spec`` (``module_registry.validate_module_spec``), and the findings come back. An invalid
  spec answers 422 with them and keeps nothing. A valid one is compiled and registered by
  ``module_registry.register_custom_module`` (the old Module Creator's *Add*) in a worker process, a job of kind
  ``module_build``: the compile can provision the Ensembl resolver and runs Polars and DuckDB, so never here.
* **A compiled module** (a lead parquet such as ``weights.parquet`` and its ``manifest.json``): installed as the
  MCP's ``install_module`` installs a directory (copied, never recompiled; a name another source supplies, or a
  store install, is refused).

The archive is read with limits (size, entry count, unpacked size) and extracted entry by entry: an absolute
name, a ``..`` component, a link or a device is refused before anything is written.
"""

from __future__ import annotations

import shutil
import stat
import tempfile
import uuid
import zipfile
from pathlib import Path, PurePosixPath
from typing import IO, Annotated, Any, Literal

from eliot import log_message
from fastapi import APIRouter, File, HTTPException, Query, Response, UploadFile, status
from just_dna_pipelines.lite_mcp import catalog, jobs, server
from just_dna_pipelines.lite_mcp.catalog import (
    InstallError,
    InstallResult,
    lite_mcp_dir,
)
from just_dna_pipelines.lite_mcp.server import JobView
from just_dna_pipelines.module_config import LEAD_TABLE_CSVS, find_lead_table
from just_dna_pipelines.module_registry import validate_module_spec
from pydantic import BaseModel, Field

from just_dna_lite.api.guards import refuse_when_immutable, safe_component

#: The largest zip accepted (a compiled ClinVar panel with its parquets is tens of MB).
MAX_UPLOAD_BYTES: int = 200 * 1024 * 1024
#: The most it may unpack to, and the most entries it may hold.
MAX_UNPACKED_BYTES: int = 1024 * 1024 * 1024
MAX_ENTRIES: int = 2000
SPEC_FILE = "module_spec.yaml"
#: Folders archivers add that are never part of a module.
IGNORED_TOP = frozenset({"__MACOSX"})

router = APIRouter(tags=["modules"])


class UploadRefused(ValueError):
    """The archive cannot be taken as it is; the message says why."""


class SpecFindings(BaseModel):
    """What the compiler's validation said about a spec."""

    valid: bool
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    info: list[str] = Field(default_factory=list)
    stats: dict[str, Any] = Field(default_factory=dict, description="module_name, variant_count, gene_count, ...")


class ModuleUpload(BaseModel):
    """What became of an uploaded module."""

    kind: Literal["spec", "compiled"]
    module_name: str
    validation: SpecFindings | None = Field(None, description="A spec's findings (valid, since it was accepted)")
    job: JobView | None = Field(None, description="A spec's compile job (kind module_build); follow /api/jobs/{id}")
    install: InstallResult | None = Field(None, description="A compiled module's install")


def uploads_dir() -> Path:
    """Staging for uploads, beside the jobs (one file system, so a spec moves into its job without a copy)."""
    return lite_mcp_dir() / "uploads"


def _copy_limited(source: IO[bytes], target: Path, limit: int) -> int:
    """Copy *source* to *target*, refusing once more than *limit* bytes have come."""
    written = 0
    with target.open("wb") as out:
        while chunk := source.read(1024 * 1024):
            written += len(chunk)
            if written > limit:
                raise UploadRefused(f"The upload is larger than {limit // (1024 * 1024)} MB")
            out.write(chunk)
    return written


def _member_path(info: zipfile.ZipInfo) -> PurePosixPath:
    """The entry's relative path, or UploadRefused for one that could land outside the folder or is not a file."""
    name = info.filename
    path = PurePosixPath(name)
    if not name or name.startswith(("/", "\\")) or "\\" in name or "\x00" in name or (
            len(name) > 1 and name[1] == ":"):
        raise UploadRefused(f"The archive entry {name!r} has an absolute or unsafe name")
    if any(part in ("..", "") for part in path.parts):
        raise UploadRefused(f"The archive entry {name!r} leads out of the archive's folder")
    # A zip written without Unix attributes states no file type; one that does may only be a file or a folder.
    file_type = stat.S_IFMT(info.external_attr >> 16)
    if file_type and file_type not in (stat.S_IFREG, stat.S_IFDIR):
        raise UploadRefused(f"The archive entry {name!r} is a link or a device, not a file")
    return path


def safe_extract(archive: Path, target: Path) -> None:
    """Extract a zip into *target* (which must exist) entry by entry, within the limits."""
    try:
        bundle = zipfile.ZipFile(archive)
    except zipfile.BadZipFile as exc:
        raise UploadRefused("The upload is not a zip archive") from exc
    with bundle:
        members = bundle.infolist()
        if len(members) > MAX_ENTRIES:
            raise UploadRefused(f"The archive holds {len(members)} entries; at most {MAX_ENTRIES} are accepted")
        if sum(m.file_size for m in members) > MAX_UNPACKED_BYTES:
            raise UploadRefused(f"The archive unpacks to more than {MAX_UNPACKED_BYTES // (1024 * 1024)} MB")
        root = target.resolve()
        budget = MAX_UNPACKED_BYTES
        for info in members:
            relative = _member_path(info)
            if relative.parts[0] in IGNORED_TOP:
                continue
            destination = (target / Path(*relative.parts)).resolve()
            if not destination.is_relative_to(root):
                raise UploadRefused(f"The archive entry {info.filename!r} leads out of the archive's folder")
            if info.is_dir():
                destination.mkdir(parents=True, exist_ok=True)
                continue
            destination.parent.mkdir(parents=True, exist_ok=True)
            with bundle.open(info) as source:
                # The stated size can lie; the copy counts what actually comes out.
                budget -= _copy_limited(source, destination, budget)


def module_root(extracted: Path) -> tuple[Literal["spec", "compiled"], Path]:
    """Where the module is in the extracted archive (its top, or its one folder), and which shape it has."""
    candidates = [extracted]
    entries = [p for p in extracted.iterdir() if p.name not in IGNORED_TOP]
    if len(entries) == 1 and entries[0].is_dir():
        candidates.append(entries[0])
    for folder in candidates:
        if (folder / SPEC_FILE).is_file():
            names = {p.name for p in folder.iterdir() if p.is_file()}
            if not names.intersection(LEAD_TABLE_CSVS):
                raise UploadRefused(f"The spec has no lead table (one of {', '.join(LEAD_TABLE_CSVS)})")
            return "spec", folder
        if find_lead_table(folder) is not None:
            return "compiled", folder
    raise UploadRefused(
        f"Neither a module spec ({SPEC_FILE} and a lead table such as variants.csv) nor a compiled module "
        "(a lead parquet such as weights.parquet) was found at the archive's top or in its one folder")


def pack_module(folder: Path) -> Path:
    """A zip of every file in a module's folder, its tables included, so `POST /api/modules/uploads` can install it
    elsewhere. Written to a temporary file, which the caller removes: a ClinVar module holds tens of megabytes."""
    with tempfile.NamedTemporaryFile(suffix=".zip", delete=False) as out:
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, strict_timestamps=False) as packed:
            for file in sorted(p for p in folder.rglob("*") if p.is_file()):
                packed.write(file, file.relative_to(folder).as_posix())
    return Path(out.name)


def refuse_taken_name(name: str, replace: bool) -> None:
    """Refuse a spec whose name another source supplies (discovery would keep that one), and, unless *replace*, one
    whose name a module on this machine already has: the build writes over that module's folder."""
    existing = catalog.module_infos().get(name)
    if existing is None:
        return
    if catalog.local_module_dir(existing) != catalog.CUSTOM_MODULES_DIR / name:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=(
            f"A module named {name} already comes from another source, and that one would be used instead of yours. "
            "Give yours another name in module_spec.yaml."))
    if not replace:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                            detail=f"A module named {name} is already on this machine")


def findings(result: Any) -> SpecFindings:
    return SpecFindings(valid=bool(result.valid), errors=list(result.errors), warnings=list(result.warnings),
                        info=list(getattr(result, "info", []) or []), stats=dict(result.stats or {}))


@router.post(
    "/api/modules/uploads",
    operation_id="uploadModule",
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[refuse_when_immutable("Adding your own module")],
    responses={201: {"description": "A compiled module, installed"},
               409: {"description": "`replace=false` and a module of this name is on this machine"},
               422: {"description": "A spec that does not validate; `detail.validation` holds the findings"}},
)
def upload_module(
    response: Response,
    file: Annotated[UploadFile, File(description="A zip of a module spec folder, or of a compiled module folder")],
    name: Annotated[str | None, Query(description="A compiled module's install name; default its folder's name")] = None,
    replace: Annotated[bool, Query(description="Replace a module of this name added earlier; false answers 409 instead")] = True,
) -> ModuleUpload:
    """Upload your own module. A spec is validated now and compiled in a job (202, with the findings and the
    job); a compiled module is installed now (201). 400 says why an archive is refused, 413 when it is too large."""
    staging = uploads_dir() / uuid.uuid4().hex
    staging.mkdir(parents=True)
    try:
        archive = staging / "upload.zip"
        try:
            _copy_limited(file.file, archive, MAX_UPLOAD_BYTES)
        except UploadRefused as exc:
            raise HTTPException(status_code=status.HTTP_413_CONTENT_TOO_LARGE, detail=str(exc)) from exc
        extracted = staging / "module"
        extracted.mkdir()
        try:
            safe_extract(archive, extracted)
            shape, folder = module_root(extracted)
        except UploadRefused as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        archive.unlink()

        if shape == "compiled":
            # A zip of the folder names the module by the folder; a zip of its files, by the zip's own name.
            default_name = folder.name if folder != extracted else Path(file.filename or "").stem
            install_name = safe_component(name or default_name, "module name")
            if not replace and (catalog.CUSTOM_MODULES_DIR / install_name).exists():
                raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                                    detail=f"A module named {install_name} is already on this machine")
            try:
                result = catalog.install_module(folder, name=install_name, replace=replace)
            except InstallError as exc:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
            log_message(message_type="api:module_uploaded", kind="compiled", module=result.name)
            response.status_code = status.HTTP_201_CREATED
            return ModuleUpload(kind="compiled", module_name=result.name, install=result)

        checked = findings(validate_module_spec(folder))
        if not checked.valid:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail={
                "message": "The module spec does not validate; nothing was kept.",
                "validation": checked.model_dump(mode="json"),
            })
        module_name = safe_component(str(checked.stats.get("module_name") or ""), "module name")
        refuse_taken_name(module_name, replace)
        record = jobs.create_module_build_job(module_name, folder)
        log_message(message_type="api:module_uploaded", kind="spec", module=module_name, job_id=record.job_id)
        response.headers["Location"] = f"/api/jobs/{record.job_id}"
        return ModuleUpload(kind="spec", module_name=module_name, validation=checked, job=server._view(record))
    finally:
        shutil.rmtree(staging, ignore_errors=True)
