"""The process that runs one download job: ``python -m just_dna_pipelines.lite_mcp.download_worker <job_dir>``.

A download job fetches configured public genomes (``immutable_mode.default_samples``) a user does not have yet and
places each in the user's input folder (``resources.resolve_default_sample``: Zenodo, cached under
``<cache>/zenodo/``, then copied under its own file name), so a cohort member named by its future id becomes a sample
(Anton, 2026-12-21: a cohort with a genome not downloaded shows a warning, and clicking it downloads). A genome of
several hundred megabytes takes minutes, so it never runs in the API process. Like the other workers it owns
``job.json`` for its lifetime; each genome is its own entry, so one that fails names its reason and the rest go on
(the job is then ``partial``). What was placed is then read by a job of its own (``lite_mcp.reading``), as an upload is.
"""

from __future__ import annotations

import sys
import traceback
from pathlib import Path

from eliot import start_action

from just_dna_pipelines.annotation.resources import resolve_default_sample
from just_dna_pipelines.lite_mcp.reading import read_new_files
from just_dna_pipelines.lite_mcp.jobs import JobRecord, cancel_marker, read_job_at, save_job, utc_now
from just_dna_pipelines.lite_mcp.samples import SampleDetailsChange, SampleExists, import_zenodo_record, write_details
from just_dna_pipelines.runtime import load_env


def run_download(job_dir: Path) -> JobRecord:
    """Fetch and place each genome the job at *job_dir* asks for, recording each state change in its ``job.json``."""
    record = read_job_at(job_dir)
    if record.kind != "download" or record.download is None:
        raise ValueError(f"job {record.job_id} is not a download job")
    user = record.download.user
    record.status = "running"
    record.started_at = utc_now()
    save_job(record)

    with start_action(action_type="download_worker:run", job_id=record.job_id, user=user,
                      aliases=record.download.aliases):
        for sample in record.samples:
            if cancel_marker(job_dir).exists():
                sample.status = "canceled"
                continue
            sample.status = "running"
            sample.started_at = utc_now()
            save_job(record)
            try:
                if record.download.zenodo_url:
                    sample.sample_id = import_zenodo_record(user, record.download.zenodo_url)
                    if record.download.species:    # before anything reads the file
                        write_details(sample.sample_id, SampleDetailsChange(species=record.download.species))
                else:
                    resolve_default_sample(sample.requested, user_name=user, log=None)
            except SampleExists as exc:
                sample.status = "failed"
                sample.error = (f"{user} already has a file named {exc}; it was not replaced. Remove it in the "
                                "Sample editor first if this record should take its place.")
            except ValueError as exc:  # a refusal written for a person (closed record, licence, no VCF, no such record)
                sample.status = "failed"
                sample.error = str(exc)
            except Exception as exc:  # one genome's failure must not stop the others; each says why
                traceback.print_exc()
                sample.status = "failed"
                sample.error = f"{type(exc).__name__}: {exc}"
            else:
                sample.status = "succeeded"
            sample.finished_at = utc_now()
            save_job(record)

    placed = [s.sample_id for s in record.samples if s.status == "succeeded" and s.sample_id]
    if placed:
        read_new_files(user, placed)

    outcomes = {s.status for s in record.samples}
    if outcomes == {"succeeded"}:
        record.status = "succeeded"
    elif "succeeded" in outcomes:
        record.status = "partial"
    elif "canceled" in outcomes:
        record.status = "canceled"
    else:
        record.status = "failed"
        record.error = "; ".join(f"{s.requested}: {s.error}" for s in record.samples if s.error)
    record.finished_at = utc_now()
    save_job(record)
    return record


def main(job_dir: Path) -> int:
    load_env()
    run_download(job_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
