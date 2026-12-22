"""Prediction runs over HTTP: the models, and a run for one sample as a job of kind ``prediction``.

The checks are ``lite_mcp.prediction_ops``'s (the Reflex *Run a prediction* panel's); the run is its worker's
(``lite_mcp.predict_worker``), never this process. The report it writes is listed with the sample's reports,
marked ``kind: prediction``.
"""

from __future__ import annotations

from eliot import log_message
from fastapi import APIRouter, HTTPException, Response, status
from just_dna_pipelines.lite_mcp import prediction_ops, server
from just_dna_pipelines.lite_mcp.cohort_ops import Invalid, NotFound
from just_dna_pipelines.lite_mcp.prediction_ops import PredictionModels, PredictionStart
from just_dna_pipelines.lite_mcp.server import JobView

from just_dna_lite.api.guards import refuse_when_immutable, safe_component

router = APIRouter(tags=["predictions"])


@router.get("/api/predictions/models", operation_id="listPredictionModels")
def list_prediction_models() -> PredictionModels:
    """The prediction models this installation can run, whether each is on this machine, and a run's limits."""
    return prediction_ops.list_models()


@router.post(
    "/api/samples/{user}/{sample}/predictions",
    operation_id="startPrediction",
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[refuse_when_immutable("Running a prediction model")],
)
def start_prediction(user: str, sample: str, body: PredictionStart, response: Response) -> JobView:
    """Score the sample's variants with a prediction model in a worker process; answers at once with the job
    (kind ``prediction``). 400 names why a sample cannot run (not on GRCh38, not prepared, no analysis for the
    ``annotated`` set, a bad region); 409 while another prediction of it is queued or running."""
    try:
        record = prediction_ops.start_prediction(safe_component(user, "user"), safe_component(sample, "sample"), body)
    except NotFound as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except prediction_ops.Busy as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except Invalid as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    log_message(message_type="api:prediction_started", job_id=record.job_id, sample=f"{user}/{sample}",
                model=body.model_id, variant_set=body.variant_set)
    response.headers["Location"] = f"/api/jobs/{record.job_id}"
    return server._view(record)
