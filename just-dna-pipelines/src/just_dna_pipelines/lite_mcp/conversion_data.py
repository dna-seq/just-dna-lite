"""The human conversion data as the app offers it (GitHub issue 75): which files wait for it, and its one download.

A GRCh37 file and a genotyping-chip export cannot be read without it (`annotation.liftover`), and only a terminal command
fetched it, so in an installed app such a file was a dead end. The page asks once, with the size; nothing here starts the
download by itself. Once it is done the worker reads the files that waited (`lite_mcp.conversion_data_worker`).
"""

from __future__ import annotations

import shutil
import sys
import threading
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, Field

from just_dna_pipelines.annotation.liftover import (
    FASTA_URLS, STORE_BYTES_PER_BUILD, default_liftover_inputs, liftover_problems, missing_downloads, space_needed,
)
from just_dna_pipelines.annotation.normalization import waits_for_conversion_data
from just_dna_pipelines.lite_mcp import jobs
from just_dna_pipelines.lite_mcp.catalog import sample_refs
from just_dna_pipelines.lite_mcp.cohort_ops import Invalid
from just_dna_pipelines.lite_mcp.jobs import JobRecord
from just_dna_pipelines.lite_mcp.prediction_ops import Busy


class ConversionData(BaseModel):
    """What the page needs to ask once, or to show the download going."""

    ready: bool = Field(description="The data is on this computer: files on GRCh37 and chip files can be read")
    waiting: list[str] = Field(default_factory=list, description="Sample ids whose last reading stopped for want of it")
    download_bytes: int = Field(0, description="What is still to be fetched")
    disk_bytes: int = Field(STORE_BYTES_PER_BUILD * len(FASTA_URLS), description="What it takes on this computer once in place")
    job_id: Optional[str] = Field(None, description="The download going on now")
    problem: Optional[str] = Field(None, description="Why the last download ended without it")


def waiting_files() -> dict[str, list[str]]:
    """The samples still here whose latest reading failed for want of the data, by the user whose reading it was."""
    here = {ref.sample_id for ref in sample_refs()}
    seen: set[str] = set()
    waiting: dict[str, list[str]] = {}
    for job in jobs.list_jobs(limit=sys.maxsize):       # newest first
        if job.kind != "normalize":
            continue
        for sample in job.samples:
            sample_id = sample.sample_id or sample.requested
            if sample_id in seen or sample_id not in here:
                continue
            seen.add(sample_id)
            if sample.status == "failed" and waits_for_conversion_data(sample.error):
                waiting.setdefault(job.request.user, []).append(sample_id)
    return waiting


def going_on() -> Optional[JobRecord]:
    return next((job for job in jobs.active_jobs() if job.kind == "conversion_data"), None)


def state() -> ConversionData:
    inputs = default_liftover_inputs()
    if not liftover_problems(inputs):
        return ConversionData(ready=True)
    active = going_on()
    last = next((job for job in jobs.list_jobs(limit=sys.maxsize) if job.kind == "conversion_data"), None)
    return ConversionData(
        ready=False, waiting=[s for ids in waiting_files().values() for s in ids],
        download_bytes=sum(missing_downloads(inputs).values()), job_id=active.job_id if active else None,
        problem=last.error if active is None and last is not None and last.status == "failed" else None)


_starting = threading.Lock()


def _existing(path: Path) -> Path:
    return next(p for p in (path, *path.parents) if p.exists())


def start() -> JobRecord:
    """Start the download. `Busy` while one goes on or when the data is here already, `Invalid` when the disk is too full."""
    with _starting:
        if (active := going_on()) is not None:
            raise Busy(f"The conversion data is already being downloaded (job {active.job_id})")
        inputs = default_liftover_inputs()
        if not liftover_problems(inputs):
            raise Busy("The conversion data is already on this computer")
        needed, free = space_needed(inputs), shutil.disk_usage(_existing(inputs.reference)).free
        if free < needed:
            raise Invalid(f"The conversion data needs {needed / 1e9:.1f} GB of free space while it is put in place, and this "
                          f"disk has {free / 1e9:.1f} GB. Free some space and try again.")
        return jobs.create_conversion_data_job()
