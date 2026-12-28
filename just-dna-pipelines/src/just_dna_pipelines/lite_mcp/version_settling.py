"""Bringing the samples of a comparison to one version of every module, before they are compared, and annotating the
ones nothing was run on yet.

``annotation.compare_update`` decides who is behind; this runs those annotations, each a Dagster run of its own. The
comparison worker and ``pipelines compare-report`` both start here, so neither ever asks a person to update by hand
(Anton, 2026-12-25). What cannot be brought up to date is compared as it is, with the reason in its ``note``, and the
report marks the module.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Optional

from dagster import DagsterInstance
from pydantic import BaseModel, Field

from just_dna_pipelines.annotation.annotation_runner import AnnotationOutcome, AnnotationRequest, run_annotation
from just_dna_pipelines.annotation.compare_update import plan_updates
from just_dna_pipelines.annotation.definitions import defs
from just_dna_pipelines.annotation.hf_modules import MODULE_INFOS
from just_dna_pipelines.lite_mcp.worker import SampleResolutionError, annotation_request


class Settled(BaseModel):
    """What was done for one sample: ``run_id`` where it was annotated again, ``error`` where that run failed."""

    note: str
    run_id: Optional[str] = None
    error: Optional[str] = None
    place: int = Field(0, description="Which of the annotations needed this is, from 1; 0 where none is made")
    needed: int = Field(0, description="How many samples are annotated in all")
    outcome: Optional[AnnotationOutcome] = Field(None, description="Set once the annotation has ended")


def settle_versions(sample_ids: Sequence[Optional[str]], sample_dirs: Sequence[Path], user: str,
                    instance: DagsterInstance, on_change: Callable[[int, Settled], None]) -> dict[int, Settled]:
    """Annotate the outdated samples again, one after another, and say by place what was done; a sample left alone
    has no entry. *sample_ids* has None for a folder that is no sample of this app. *on_change* hears of each entry
    as its run starts and again when it ends. Stops at a run that fails: its entry carries the error."""
    plan = plan_updates(list(sample_dirs), MODULE_INFOS)
    blocked = dict(plan.blocked)
    requests: dict[int, AnnotationRequest] = {}
    for i, update in plan.updates.items():
        sample_id = sample_ids[i]
        if sample_id is None:
            blocked[i] = "its folder is not one of this app's samples"
            continue
        try:
            requests[i] = annotation_request(sample_id, user, update.modules, source_tag="comparison")
        except SampleResolutionError:
            blocked[i] = "its genome file is no longer on this machine"

    settled: dict[int, Settled] = {}
    for i, reason in blocked.items():
        first = i in plan.updates and plan.updates[i].first
        settled[i] = Settled(note=(f"Nothing was run on this sample, and it cannot be annotated now: {reason}." if first else
                                   f"Not on the module versions installed now, and this sample was compared as it is: {reason}."),
                             error=reason if first else None)
        on_change(i, settled[i])
        if first:
            return settled                             # there is nothing of this person to compare
    if blocked:
        requests = {i: request for i, request in requests.items() if plan.updates[i].first}

    for place, (i, request) in enumerate(requests.items(), start=1):
        changes = plan.updates[i].changes
        entry = settled[i] = Settled(run_id=str(uuid.uuid4()), place=place, needed=len(requests), note=(
            "Nothing had been run on this sample yet: it was annotated first." if plan.updates[i].first else
            "Annotated again with the installed modules first, so that everyone is compared on the versions installed now"
            + (f" ({', '.join(changes)})" if changes else "") + "."))
        on_change(i, entry)
        outcome = entry.outcome = run_annotation(request, instance, defs, run_id=entry.run_id)
        left_out = {**outcome.skipped_modules, **outcome.failed_modules}
        if left_out:
            entry.note += " Not read this time: " + "; ".join(f"{name}: {why}" for name, why in left_out.items()) + "."
        if not outcome.success:
            entry.error = outcome.error or "the annotation failed without a reason"
        on_change(i, entry)
        if entry.error:
            break
    return settled
