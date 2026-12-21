"""A user's samples over HTTP: upload and delete, as the Reflex UI does them (`UploadState.handle_upload`,
`delete_file`), so both UIs see the same samples (Anton, 2026-12-21: "a sample management part").

An upload is written under ``<input>/<user>/<file name>`` through a temp name in the same folder and renamed once
complete, so a listing never shows half a file, and registered as a ``user_vcf_source`` materialization of its
partition ``<user>/<sample>``, the record the Reflex UI writes and reads. A delete removes the VCF only, as the
Reflex UI does: the sample's outputs and reports stay, and a cohort that lists it says so (``Cohort.missing``).
"""

from __future__ import annotations

import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import BinaryIO

from dagster import AssetMaterialization, DagsterInstance

from just_dna_pipelines.annotation.annotation_runner import ensure_dagster_home, sample_name_from_vcf
from just_dna_pipelines.annotation.assets import user_vcf_partitions
from just_dna_pipelines.annotation.resources import get_user_input_dir

VCF_SUFFIXES = (".vcf", ".vcf.gz")
COPY_CHUNK_BYTES = 8 * 1024 * 1024


class SampleExists(FileExistsError):
    """A sample of that file name is already in the user's folder."""


class NotAVcf(ValueError):
    """The file name does not end in .vcf or .vcf.gz."""


def vcf_path(user: str, filename: str) -> Path:
    return get_user_input_dir() / user / filename


def store_upload(user: str, filename: str, source: BinaryIO, replace: bool = False) -> Path:
    """Copy *source* to the user's folder under *filename*; NotAVcf, or SampleExists unless *replace*."""
    if not filename.endswith(VCF_SUFFIXES):
        raise NotAVcf(filename)
    target = vcf_path(user, filename)
    if target.exists() and not replace:
        raise SampleExists(filename)
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(f".{filename}.uploading")
    with partial.open("wb") as out:
        shutil.copyfileobj(source, out, COPY_CHUNK_BYTES)
    partial.replace(target)
    return target


def register_source(user: str, path: Path) -> str:
    """Record the upload as the Reflex UI does: the partition, and a ``user_vcf_source`` materialization."""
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
                "uploaded_via": "api",
                "upload_date": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M"),
            },
        ))
    return partition_key


def delete_vcf(path: Path) -> None:
    """Remove the sample's VCF; its outputs stay, as in the Reflex UI."""
    path.unlink()
