"""Relatedness over HTTP: a cohort's stored pairs beside the family labels, and a run as a job of kind ``kinship``.

The checks and the answers are ``lite_mcp.kinship_ops``'s; the run is its worker's (``lite_mcp.kinship_worker``),
never this process. Reading computes nothing. docs/KINSHIP.md has what the estimate is and is not.
"""

from __future__ import annotations

from eliot import log_message
from fastapi import APIRouter, Response, status
from just_dna_pipelines.lite_mcp import kinship_ops, server
from just_dna_pipelines.lite_mcp.kinship_ops import CohortKinship, KinshipStart, KinshipVocabulary
from just_dna_pipelines.lite_mcp.server import JobView

from just_dna_lite.api.ancestry import ops_errors
from just_dna_lite.api.guards import public_only, refuse_when_immutable, safe_component

router = APIRouter(tags=["kinship"])


@router.get("/api/kinship/vocabulary", operation_id="getKinshipVocabulary")
def get_kinship_vocabulary() -> KinshipVocabulary:
    """The family roles a sample may be labelled with, the relations an estimate or a label names, and the ways
    the two can stand to each other, each with its words."""
    return kinship_ops.vocabulary()


@router.get("/api/users/{user}/cohorts/{cohort_id}/kinship", operation_id="getCohortKinship")
def get_cohort_kinship(user: str, cohort_id: str) -> CohortKinship:
    """Every pair of the cohort's members: the stored DNA estimate (``computed``, ``not_assessed`` with the
    reason, or ``not_computed``), the relation the samples' family labels imply, and whether the two agree.
    Reading computes nothing."""
    public_only(safe_component(user, "user"))
    with ops_errors():
        return kinship_ops.cohort_kinship(user, safe_component(cohort_id, "cohort"))


@router.post(
    "/api/users/{user}/cohorts/{cohort_id}/kinship",
    operation_id="runCohortKinship",
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[refuse_when_immutable("Estimating relatedness")],
)
def run_cohort_kinship(user: str, cohort_id: str, response: Response, body: KinshipStart | None = None) -> JobView:
    """Estimate every pair of the cohort's members in a worker process; answers at once with the job (kind
    ``kinship``). A file nothing has read yet is read first; a member whose file is not on this machine is skipped with
    the reason. 400 when fewer than two members are on this machine."""
    with ops_errors():
        record = kinship_ops.start_cohort_kinship(safe_component(user, "user"), safe_component(cohort_id, "cohort"),
                                                  body or KinshipStart())
    log_message(message_type="api:cohort_kinship_started", job_id=record.job_id, cohort=cohort_id)
    response.headers["Location"] = f"/api/jobs/{record.job_id}"
    return server._view(record)
