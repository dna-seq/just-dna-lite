"""A user's samples over HTTP: upload and delete, as the Reflex UI does them (`UploadState.handle_upload`,
`delete_file`), so both UIs see the same samples (Anton, 2026-12-21: "a sample management part").

An upload is written under ``<input>/<user>/<file name>`` through a temp name in the same folder and renamed once
complete, so a listing never shows half a file, and registered as a ``user_vcf_source`` materialization of its
partition ``<user>/<sample>``, the record the Reflex UI writes and reads. The file is a VCF or a genotyping-chip
export (`input_formats`): a name the app does not look at is refused, and a chip-named file (``.txt``,
``.txt.gz``, ``.zip``) is read for what it holds before it is placed, so a text file that is no genotype file is
never listed as a genome (`NotASample`, whose message is the sentence to show). A delete removes the VCF only, as the
Reflex UI does: the sample's outputs and reports stay, and a cohort that lists it says so (``Cohort.missing``).
"""

from __future__ import annotations

import os
import re
import shutil
import threading
import uuid
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, BinaryIO, Iterable, Mapping, Optional

from dagster import AssetKey, AssetMaterialization, AssetRecordsFilter, DagsterInstance, MetadataValue
from filelock import FileLock
from pydantic import BaseModel, Field, field_validator

from just_dna_pipelines.annotation.annotation_runner import ensure_dagster_home, sample_name_from_vcf
from just_dna_pipelines.annotation.assets import user_vcf_partitions
from just_dna_pipelines.annotation.resources import (
    download_vcf_from_zenodo,
    get_user_input_dir,
    get_user_output_dir,
    validate_zenodo_record,
)
from just_dna_pipelines.input_formats import (
    INPUT_SUFFIXES,
    describe_unreadable,
    is_candidate_name,
    is_vcf_name,
    recognise,
    sample_file_for,
    sample_stem,
)
from just_dna_pipelines.family import FAMILY_KEYS, FamilyLabels, FamilyRole, normal_role
from just_dna_pipelines.module_config import get_immutable_config

DETAIL_TEXT_MAX = 200
NOTES_MAX = 4000

#: The details a person edits, under the keys the Reflex UI writes to ``user_vcf_source`` (`_build_dagster_metadata`;
#: ``notes`` is stored as ``description``, custom fields as ``custom_metadata`` plus one ``custom/<key>`` each).
BIRTH_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
DETAIL_KEYS = ("species", "reference_genome", "subject_id", "sex", "birth_date", "tissue", "study_name", "vcf_sample")
#: A sample id (``user/sample``) or nothing: a pedigree link names another sample.
SAMPLE_LINK_PATTERN = r"^$|^[^/\\]+/[^/\\]+$"


class SampleDetails(BaseModel):
    """What the Reflex UI's sample form edits; an empty string is a field not given."""

    species: str = Field("", max_length=DETAIL_TEXT_MAX)
    reference_genome: str = Field("", max_length=DETAIL_TEXT_MAX)
    subject_id: str = Field("", max_length=DETAIL_TEXT_MAX)
    sex: str = Field("", max_length=DETAIL_TEXT_MAX)
    birth_date: str = Field("", description="Optional, YYYY-MM-DD: draws the person's age in the report's Ages and risks")
    tissue: str = Field("", max_length=DETAIL_TEXT_MAX)
    study_name: str = Field("", max_length=DETAIL_TEXT_MAX)
    vcf_sample: str = Field("", max_length=DETAIL_TEXT_MAX,
                            description="The sample column to read when the VCF holds several samples")
    notes: str = Field("", max_length=NOTES_MAX)
    custom_fields: dict[str, str] = Field(default_factory=dict)
    # Family labels (`just_dna_pipelines.family`): what the person says of the sample's place in a family. The
    # relatedness check sets them against the DNA. Records written before them read as empty.
    family_id: str = Field("", max_length=DETAIL_TEXT_MAX, description="Free text; samples of one family share it")
    family_role: FamilyRole = Field("", description="father, mother, child, sibling, grandparent, other_relative, "
                                    "unrelated, unknown, or empty")
    family_note: str = Field("", max_length=DETAIL_TEXT_MAX, description="Free text beside the role")
    father: str = Field("", max_length=DETAIL_TEXT_MAX, description="The father's sample id (user/sample), or empty")
    mother: str = Field("", max_length=DETAIL_TEXT_MAX, description="The mother's sample id (user/sample), or empty")

    def family(self) -> FamilyLabels:
        return FamilyLabels(**{key: getattr(self, key) for key in FAMILY_KEYS})


class SampleDetailsChange(BaseModel):
    """A change to a sample's details: what is given replaces, what is left out stays."""

    species: Optional[str] = Field(None, max_length=DETAIL_TEXT_MAX)
    reference_genome: Optional[str] = Field(None, max_length=DETAIL_TEXT_MAX)
    subject_id: Optional[str] = Field(None, max_length=DETAIL_TEXT_MAX)
    sex: Optional[str] = Field(None, max_length=DETAIL_TEXT_MAX)
    birth_date: Optional[str] = Field(None, description="YYYY-MM-DD, or empty to clear it")
    tissue: Optional[str] = Field(None, max_length=DETAIL_TEXT_MAX)
    study_name: Optional[str] = Field(None, max_length=DETAIL_TEXT_MAX)
    vcf_sample: Optional[str] = Field(None, max_length=DETAIL_TEXT_MAX)
    notes: Optional[str] = Field(None, max_length=NOTES_MAX)
    custom_fields: Optional[dict[str, str]] = None
    family_id: Optional[str] = Field(None, max_length=DETAIL_TEXT_MAX)
    family_role: Optional[FamilyRole] = None
    family_note: Optional[str] = Field(None, max_length=DETAIL_TEXT_MAX)
    father: Optional[str] = Field(None, max_length=DETAIL_TEXT_MAX, pattern=SAMPLE_LINK_PATTERN)
    mother: Optional[str] = Field(None, max_length=DETAIL_TEXT_MAX, pattern=SAMPLE_LINK_PATTERN)

    @field_validator("birth_date")
    @classmethod
    def _a_past_date(cls, value: Optional[str]) -> Optional[str]:
        text = (value or "").strip()
        if not text:
            return value if value is None else ""
        if not BIRTH_DATE.fullmatch(text) or not date(1890, 1, 1) <= date.fromisoformat(text) <= date.today():
            raise ValueError("a birth date is a past day written YYYY-MM-DD")
        return text


COPY_CHUNK_BYTES = 8 * 1024 * 1024


class SampleExists(FileExistsError):
    """A sample of that file name is already in the user's folder."""


class NotASample(ValueError):
    """The file is not one the app takes as a sample: its name is none it looks at, or (a chip-named file) its
    content is no genotype file in an accepted format. The message is the sentence to show."""


NAMES_TAKEN = (
    "The app takes a VCF (.vcf, .vcf.gz) or a genotyping-chip export of 23andMe or AncestryDNA "
    "(.txt, .txt.gz, or the .zip as downloaded)"
)


#: The most a chip-named upload (.txt, .txt.gz, .zip) may hold. The largest export seen is 19 MB of text
#: (docs/CHIP_FILES.md); a text file or archive far over it is no chip export, and is not written to disk whole
#: before its content is read. A VCF has no such cap: a whole genome's is gigabytes.
MAX_CHIP_UPLOAD_BYTES = 200 * 1024 * 1024


def _copy_capped(source: BinaryIO, out: BinaryIO, filename: str) -> None:
    written = 0
    while chunk := source.read(1024 * 1024):
        written += len(chunk)
        if written > MAX_CHIP_UPLOAD_BYTES:
            raise NotASample(
                f"{filename} is larger than {MAX_CHIP_UPLOAD_BYTES // (1024 * 1024)} MB, which no genotyping-chip "
                f"export is. {NAMES_TAKEN}."
            )
        out.write(chunk)


def vcf_path(user: str, filename: str) -> Path:
    return get_user_input_dir() / user / filename


def store_upload(user: str, filename: str, source: BinaryIO, replace: bool = False) -> Path:
    """Copy *source* to the user's folder under *filename*; NotASample, or SampleExists unless *replace*.

    One sample has one file: a name that would be the sample another file of the folder already is (``a.txt``
    beside ``a.vcf``) is SampleExists whatever *replace* says, since replacing would leave both.
    """
    if not is_candidate_name(filename):
        raise NotASample(f"{filename!r} is not taken by its name. {NAMES_TAKEN}.")
    target = vcf_path(user, filename)
    if target.exists() and not replace:
        raise SampleExists(filename)
    other = sample_file_for(target.parent, sample_stem(filename))
    if other is not None and other.name != filename:
        raise SampleExists(other.name)
    target.parent.mkdir(parents=True, exist_ok=True)
    # A name per upload: two uploads of one file name once wrote into one shared partial file (the review, 2026-12-22).
    partial = target.with_name(f".{filename}.{uuid.uuid4().hex}.uploading")
    try:
        with partial.open("wb") as out:
            if is_vcf_name(filename):
                shutil.copyfileobj(source, out, COPY_CHUNK_BYTES)
            else:
                _copy_capped(source, out, filename)
        # A VCF's name is taken on its word, as ever (normalization reads it). Any other name says nothing of
        # the content, so the content is read now, and a file that is no accepted genotype file is not kept.
        if not is_vcf_name(filename) and not recognise(partial):
            raise NotASample(describe_unreadable(partial, shown_as=filename))
        if replace:
            partial.replace(target)
        else:
            try:
                os.link(partial, target)  # fails if another upload placed the name meanwhile; replace never would
            except FileExistsError as exc:
                raise SampleExists(filename) from exc
    finally:
        partial.unlink(missing_ok=True)
    return target


def register_source(user: str, path: Path, uploaded_via: str = "api",
                    extra: Optional[Mapping[str, str]] = None) -> str:
    """Record the upload as the Reflex UI does: the partition, and a ``user_vcf_source`` materialization. *extra*
    adds metadata under the Reflex UI's own keys (a Zenodo import's ``source``, ``zenodo_url``, ...)."""
    ensure_dagster_home()
    partition_key = f"{user}/{sample_name_from_vcf(path)}"
    with DagsterInstance.get() as instance:
        if partition_key not in instance.get_dynamic_partitions(user_vcf_partitions.name):
            instance.add_dynamic_partitions(user_vcf_partitions.name, [partition_key])
        instance.report_runless_asset_event(AssetMaterialization(
            asset_key="user_vcf_source",
            partition=partition_key,
            metadata={
                "path": str(path.absolute()),
                "size_bytes": path.stat().st_size,
                "uploaded_via": uploaded_via,
                "upload_date": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M"),
                **(extra or {}),
            },
        ))
    return partition_key


class ZenodoSizeMismatch(ValueError):
    """The downloaded file is not the size the record states: cut short, or another record's file."""


def import_zenodo_record(user: str, record_url: str) -> str:
    """Fetch the VCF of the Zenodo record at *record_url* into *user*'s folder under the record's own file name and
    register it as the Reflex UI's Zenodo import does (``UploadState.handle_zenodo_import``: source, record address,
    DOI, licence, creator, title). The record must be open access under a permissive licence and hold a VCF
    (``validate_zenodo_record``). Returns the sample id. ``SampleExists`` when the folder has a file of that name:
    it is never replaced. The download is cached per record and checked against the size the record states."""
    meta = validate_zenodo_record(record_url)
    filename = meta["vcf_filename"]
    if Path(filename).name != filename or filename.startswith("."):
        raise ValueError(f"Zenodo record {meta['record_id']} names its VCF {filename!r}, which is no plain file name")
    if vcf_path(user, filename).exists():
        raise SampleExists(filename)
    cached = download_vcf_from_zenodo(meta["record_url"], filename=filename, per_record=True)
    stated = int(meta.get("vcf_size_bytes") or 0)
    if stated and cached.stat().st_size != stated:
        found = cached.stat().st_size
        cached.unlink()
        raise ZenodoSizeMismatch(f"{filename} came as {found} bytes; record {meta['record_id']} states {stated}. "
                                 "The copy was removed; start the import again.")
    with cached.open("rb") as source:
        placed = store_upload(user, filename, source)
    return register_source(user, placed, uploaded_via="zenodo_import", extra={
        "source": "zenodo",
        "zenodo_url": meta["record_url"],
        "zenodo_doi": meta.get("doi", ""),
        "zenodo_license": meta.get("license", ""),
        "zenodo_creator": meta.get("creator", ""),
        "zenodo_title": meta.get("title", ""),
        "study_name": meta.get("title", "")[:DETAIL_TEXT_MAX],
        "description": f"Imported from Zenodo: {meta['record_url']} (licence: {meta.get('license') or 'not stated'})",
    })


def delete_vcf(path: Path) -> None:
    """Remove the sample's VCF; its outputs stay, as in the Reflex UI."""
    path.unlink()


def _plain(value: Any) -> Any:
    return value.value if hasattr(value, "value") else value


def _latest_source_metadata(instance: DagsterInstance, partition_key: str) -> dict[str, Any]:
    records = instance.fetch_materializations(
        records_filter=AssetRecordsFilter(asset_key=AssetKey("user_vcf_source"), asset_partitions=[partition_key]),
        limit=1,
    ).records
    mat = records[0].asset_materialization if records else None
    return {k: _plain(v) for k, v in (mat.metadata if mat and mat.metadata else {}).items()}


def _details_of(metadata: dict[str, Any]) -> SampleDetails:
    custom = metadata.get("custom_metadata")
    if not isinstance(custom, dict):
        custom = {k[len("custom/"):]: v for k, v in metadata.items() if k.startswith("custom/")}
    return SampleDetails(
        **{k: str(metadata.get(k) or "") for k in DETAIL_KEYS},
        **{k: str(metadata.get(k) or "") for k in FAMILY_KEYS if k != "family_role"},
        family_role=normal_role(metadata.get("family_role")),
        notes=str(metadata.get("description") or ""),
        custom_fields={str(k): str(v) for k, v in custom.items()},
    )


def read_details(partition_key: str) -> SampleDetails:
    """The sample's details as last saved by either UI; empty fields when never saved."""
    return read_details_many([partition_key])[partition_key]


#: This process's Dagster instance for reading sample details, by Dagster home (`_reading_instance`).
_reading_instances: dict[Path, DagsterInstance] = {}
_reading_lock = threading.Lock()


def _reading_instance() -> DagsterInstance:
    """One instance per process and Dagster home, kept open for reads. Opening one reads Dagster's 264 migration
    files, 0.3 to 14 s on a loaded shared disk; a read through an open one takes 7 ms. It holds no database
    connection between reads (Dagster connects per query), so what any other process writes is seen, and no file
    is kept locked."""
    dagster_home = ensure_dagster_home()
    with _reading_lock:
        if dagster_home not in _reading_instances:
            _reading_instances[dagster_home] = DagsterInstance.get()
        return _reading_instances[dagster_home]


def read_details_many(partition_keys: list[str]) -> dict[str, SampleDetails]:
    """Each sample's details, read through one Dagster instance (the sample listing asks for every sample)."""
    if not partition_keys:
        return {}
    instance = _reading_instance()
    return {key: _details_of(_latest_source_metadata(instance, key)) for key in partition_keys}


def species_by_partition(partition_keys: Iterable[str]) -> dict[str, str]:
    """The species text saved for each partition (`""` when none was), read through one Dagster instance and for
    these partitions only: what a request needs to know of the samples it names, never the whole listing."""
    keys = list(dict.fromkeys(partition_keys))
    return {key: details.species.strip() for key, details in read_details_many(keys).items()}


def configured_species(filename: str) -> str:
    """The species `modules.yaml` states for the public genome of this file name; `""` for any other file."""
    default = next((d for d in get_immutable_config().default_samples if d.filename and d.filename == filename), None)
    return (default.species or "").strip() if default is not None else ""


def sample_id_of(sample_dir: Path) -> Optional[str]:
    """``user/sample`` for a sample's output folder of this installation, else None: a folder elsewhere is no sample
    of the app's, so it has no saved details, no labels and no partition in Dagster."""
    resolved = sample_dir.resolve()
    if resolved.parent.parent != get_user_output_dir().resolve():
        return None
    return f"{resolved.parent.name}/{resolved.name}"


def member_species(sample_ids: Iterable[str]) -> dict[str, Optional[str]]:
    """Each sample's species text as the sample listing gives it (saved, else the configured one of the public
    genome of that name, else None), for these samples only and through one Dagster read: what a cohort's
    scores, a chart or a comparison asks of its members."""
    ids = list(dict.fromkeys(sample_ids))
    saved = species_by_partition(ids)
    return {m: saved[m] or next((c for suffix in INPUT_SUFFIXES
                                 if (c := configured_species(m.split("/", 1)[-1] + suffix))), "") or None
            for m in ids}


def vcf_partitions(path: Path, default_user: str) -> list[str]:
    """The partitions whose saved details describe a VCF named by its path: the sample it already is when it lies
    directly in a user's input folder (whoever's), then the one it is placed as, *default_user*'s under its own
    file name. A path is no way around what was saved for the sample (RM22)."""
    resolved = path.expanduser().resolve()
    sample = sample_name_from_vcf(resolved)
    keys = [f"{resolved.parent.name}/{sample}"] if resolved.parent.parent == get_user_input_dir().resolve() else []
    return list(dict.fromkeys([*keys, f"{default_user}/{sample}"]))


def first_stated_species(partitions: list[str], saved: Mapping[str, str], fallback: str = "") -> Optional[str]:
    """The first species saved among *partitions*, else *fallback* (a public genome's configured one), else None."""
    return next((saved[p] for p in partitions if saved.get(p)), "") or fallback or None


def vcf_species(path: Path, default_user: str) -> Optional[str]:
    """The species of a VCF given by path: saved for the sample it is or becomes (`vcf_partitions`), else the
    configured one of the public genome of that file name, else None (never stated: read as human)."""
    partitions = vcf_partitions(path, default_user)
    return first_stated_species(partitions, species_by_partition(partitions), configured_species(path.name))


def write_details(partition_key: str, change: SampleDetailsChange) -> SampleDetails:
    """Save a change as the Reflex UI saves its form: a new ``user_vcf_source`` materialization holding the last
    one's metadata with the changed fields replaced, so neither UI loses what the other wrote."""
    ensure_dagster_home()
    # One at a time, over processes too: each save reads the last record and writes it back whole, so of two started
    # together one was lost.
    with FileLock(Path(os.environ["DAGSTER_HOME"]) / ".sample_details.lock"), DagsterInstance.get() as instance:
        metadata = _latest_source_metadata(instance, partition_key)
        for key in (*DETAIL_KEYS, *FAMILY_KEYS):
            value = getattr(change, key)
            if value is not None:
                metadata[key] = value.strip()
        if change.notes is not None:
            metadata["description"] = change.notes.strip()
        if change.custom_fields is not None:
            metadata = {k: v for k, v in metadata.items() if not k.startswith("custom/")}
            metadata["custom_metadata"] = MetadataValue.json(dict(change.custom_fields))
            for key, value in change.custom_fields.items():
                safe_key = "".join(c if c.isalnum() or c == "_" else "_" for c in key)
                metadata[f"custom/{safe_key}"] = str(value)
        metadata = {k: v for k, v in metadata.items() if v != ""}
        metadata["saved_from"] = "api"
        if partition_key not in instance.get_dynamic_partitions(user_vcf_partitions.name):
            instance.add_dynamic_partitions(user_vcf_partitions.name, [partition_key])
        instance.report_runless_asset_event(
            AssetMaterialization(asset_key="user_vcf_source", partition=partition_key, metadata=metadata))
        return _details_of(_latest_source_metadata(instance, partition_key))
