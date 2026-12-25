"""Ancestry over HTTP: the models, what is stored for a sample or a cohort, and a run as a job of kind ``ancestry``.

The checks and the answers are ``lite_mcp.ancestry_ops``'s; the run is its worker's (``lite_mcp.ancestry_worker``),
never this process. Reading computes nothing. docs/ANCESTRY.md has what each model's answer means.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from eliot import log_message
from fastapi import APIRouter, HTTPException, Response, status
from just_dna_pipelines.ancestry.results import SampleAncestry
from just_dna_pipelines.lite_mcp import ancestry_ops, server
from just_dna_pipelines.lite_mcp import cohorts as cohorts_store
from just_dna_pipelines.lite_mcp.ancestry_ops import AncestryModelView, AncestryStart, CohortAncestry
from just_dna_pipelines.lite_mcp.cohort_ops import Invalid, NotForSpecies, NotFound
from just_dna_pipelines.lite_mcp.server import JobView

from just_dna_lite.api.guards import public_only, refuse_when_immutable, safe_component

router = APIRouter(tags=["ancestry"])


@contextmanager
def ops_errors() -> Iterator[None]:
    """`ancestry_ops`'s refusals as HTTP: 404 no such sample or cohort, 400 a request it cannot meet (an unknown
    model, one not installed, a sample not prepared), 409 a run for a sample of a species without ancestry."""
    try:
        yield
    except NotFound as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except Invalid as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except NotForSpecies as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except cohorts_store.CohortFileBroken as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.get("/api/ancestry/models", operation_id="listAncestryModels")
def list_ancestry_models() -> list[AncestryModelView]:
    """The ancestry models: what each is, its groups, its caveats (to be shown with every result) and whether
    its files are on this machine."""
    return ancestry_ops.list_models()


@router.get("/api/samples/{user}/{sample}/ancestry", operation_id="getSampleAncestry")
def get_sample_ancestry(user: str, sample: str) -> SampleAncestry:
    """What each model has stored for this sample; reading computes nothing. A sample of a species ancestry is
    not offered for answers 200 with ``species_refusal`` and every model ``not_assessed``."""
    public_only(safe_component(user, "user"))
    with ops_errors():
        return ancestry_ops.sample_ancestry(user, safe_component(sample, "sample"))


@router.post(
    "/api/samples/{user}/{sample}/ancestry",
    operation_id="runSampleAncestry",
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[refuse_when_immutable("Running an ancestry model")],
)
def run_sample_ancestry(user: str, sample: str, body: AncestryStart, response: Response) -> JobView:
    """Run the models for this genome in a worker process; answers at once with the job (kind ``ancestry``).
    A file nothing has read yet is read first. 400 for an unknown model or one whose files are not installed; 409 for a
    sample of a species ancestry is not offered for."""
    with ops_errors():
        record = ancestry_ops.start_sample_ancestry(safe_component(user, "user"), safe_component(sample, "sample"), body)
    log_message(message_type="api:ancestry_started", job_id=record.job_id, sample=f"{user}/{sample}",
                models=record.ancestry.model_ids if record.ancestry else [])
    response.headers["Location"] = f"/api/jobs/{record.job_id}"
    return server._view(record)


@router.get("/api/users/{user}/cohorts/{cohort_id}/ancestry", operation_id="getCohortAncestry")
def get_cohort_ancestry(user: str, cohort_id: str) -> CohortAncestry:
    """Each member's state as the sample route gives it, in member order; reading computes nothing."""
    public_only(safe_component(user, "user"))
    with ops_errors():
        return ancestry_ops.cohort_ancestry(user, cohort_id)


@router.post(
    "/api/users/{user}/cohorts/{cohort_id}/ancestry",
    operation_id="runCohortAncestry",
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[refuse_when_immutable("Running an ancestry model")],
)
def run_cohort_ancestry(user: str, cohort_id: str, body: AncestryStart, response: Response) -> JobView:
    """One job over every member, each an entry of its own: a member of another species, or whose file is not
    on this machine, is skipped with the reason, a file nothing has read yet is read first, one that fails says why, and the job is then ``partial``. 409 when no member is of
    a species ancestry is offered for."""
    with ops_errors():
        record = ancestry_ops.start_cohort_ancestry(safe_component(user, "user"), cohort_id, body)
    log_message(message_type="api:cohort_ancestry_started", job_id=record.job_id, cohort=cohort_id,
                models=record.ancestry.model_ids if record.ancestry else [])
    response.headers["Location"] = f"/api/jobs/{record.job_id}"
    return server._view(record)
