"""The public demo prepares itself: a visitor may start nothing, so the server fetches the configured public genomes
and compares each example cohort once, before anybody asks. The Reflex app fetched them at its start too
(`webui.default_samples`); without this a fresh demo listed two genomes "to download" that nobody could download.

Only the launchers ask for it (``uv run start --immutable``, ``uv run serve --immutable``, through
:data:`PREPARE_DEMO_ENV`), never an API built by a test or started alone.
"""

from __future__ import annotations

import os
import threading
import time

from eliot import log_message

from just_dna_pipelines.lite_mcp import catalog, cohort_ops, examples, jobs, server
from just_dna_pipelines.lite_mcp.examples import PUBLIC_USER
from just_dna_pipelines.module_config import is_immutable_mode

PREPARE_DEMO_ENV = "JUST_DNA_PREPARE_DEMO"
POLL_SECONDS: float = 5.0


def _going_on(kind: str, samples: set[str]) -> jobs.JobRecord | None:
    """A job of this kind for exactly these samples that an earlier start of the server left waiting or running."""
    return next((job for job in jobs.list_jobs(limit=100) if job.kind == kind and job.status in jobs.ACTIVE
                 and {s.sample_id for s in job.samples} == samples), None)


def _ended(job: jobs.JobRecord, poll_seconds: float) -> jobs.JobRecord:
    while job.status in jobs.ACTIVE:
        time.sleep(poll_seconds)
        job = server.read_job(job.job_id)
    return job


def prepare_demo(poll_seconds: float = POLL_SECONDS) -> None:
    """Fetch the public genomes not on this machine, then write the comparison each example cohort still lacks.

    A comparison annotates whom nothing was run on first, so each person's own report comes with it. What is there
    already is left alone, so a restart costs nothing; what failed is tried again at the next start.
    """
    missing = set(examples.pending_public_samples(PUBLIC_USER, catalog.sample_refs()))
    if missing:
        job = _going_on("download", missing) or cohort_ops.start_download(PUBLIC_USER, sorted(missing))
        ended = _ended(job, poll_seconds)
        log_message(message_type="demo:genomes_fetched", status=ended.status, error=ended.error, samples=sorted(missing))
    written = [set(c.samples) for c in cohort_ops.list_comparisons(PUBLIC_USER)]
    for example in cohort_ops.list_example_cohorts(PUBLIC_USER):
        here = [m for m in example.members if m.on_this_machine]
        ids = {m.sample_id for m in here}
        if len(here) < 2 or ids in written or _going_on("comparison", ids):
            continue
        started = cohort_ops.start_comparison(PUBLIC_USER, [m.sample_id for m in here], [m.label for m in here])
        log_message(message_type="demo:comparison_started", job_id=started.job_id, example=example.example_id)


def prepare_demo_in_background() -> threading.Thread | None:
    """Start :func:`prepare_demo` beside the server where a launcher asked for it and this is a public demo."""
    if os.getenv(PREPARE_DEMO_ENV) != "true" or not is_immutable_mode():
        return None
    thread = threading.Thread(target=prepare_demo, name="prepare-demo", daemon=True)
    thread.start()
    return thread
