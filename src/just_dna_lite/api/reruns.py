"""A finished run started again over HTTP (``lite_mcp.rerun``): the Analysis runs tab's *Run again*."""

from __future__ import annotations

from eliot import log_message
from fastapi import APIRouter, HTTPException, Response, status
from fastmcp.exceptions import ToolError
from just_dna_pipelines.lite_mcp import rerun, server
from just_dna_pipelines.lite_mcp.cohort_ops import Invalid, NotForSpecies, NotFound
from just_dna_pipelines.lite_mcp.prediction_ops import Busy
from just_dna_pipelines.lite_mcp.server import JobView
from pydantic import BaseModel, Field

from just_dna_lite.api.guards import refuse_when_immutable, safe_component

router = APIRouter(tags=["jobs"])


class RunAgain(BaseModel):
    read_file_again: bool = Field(False, description="An annotation's alone: normalize each file anew, reusing nothing")


@router.post(
    "/api/jobs/{job_id}/again",
    operation_id="runJobAgain",
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[refuse_when_immutable("Starting a run")],
)
def run_job_again(job_id: str, body: RunAgain, response: Response) -> JobView:
    """Start a finished annotation, comparison, scoring, ancestry or prediction again with what it was asked for;
    answers at once with the new job. Every check is made again: 400 (or 409 for a species) names what no longer
    holds, 409 while the job is still going, 404 for no such job."""
    try:
        record = rerun.run_again(safe_component(job_id, "job id"), body.read_file_again)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"No job {job_id!r}") from exc
    except NotFound as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except (Busy, NotForSpecies) as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except (Invalid, ToolError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    log_message(message_type="api:run_again", job_id=record.job_id, kind=record.kind, earlier=job_id)
    response.headers["Location"] = f"/api/jobs/{record.job_id}"
    return server._view(record)
