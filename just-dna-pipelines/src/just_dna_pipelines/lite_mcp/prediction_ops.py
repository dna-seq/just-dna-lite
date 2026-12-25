"""Prediction runs (KronGenome and any later model in ``predictions.models``) for one sample, behind the HTTP API.

The same checks the Reflex *Run a prediction* panel makes (``webui.predictions_state``), in the same order: the
sample's normalized parquet is on GRCh38 (`builds.prediction_refusal`, read from the parquet's own record), it is
prepared, the analysis matches exist when they are the variant set, the region parses and spans at most
``MAX_REGION_BP``, and no other prediction of the sample is queued or running. The run itself is a job of kind
``prediction`` whose worker (``lite_mcp.predict_worker``) executes ``predict_variant_effects_job``; nothing here
imports ONNX Runtime, Dagster definitions or the model.
"""

from __future__ import annotations

import threading

from typing import Literal

from pydantic import BaseModel, Field

from just_dna_pipelines.annotation.builds import prediction_refusal, read_parquet_build
from just_dna_pipelines.annotation.resources import get_user_output_dir
from just_dna_pipelines.lite_mcp import jobs
from just_dna_pipelines.lite_mcp.cohort_ops import Invalid, listed_sample
from just_dna_pipelines.lite_mcp.jobs import JobRecord, PredictionRequest
from just_dna_pipelines.predictions.download import model_files_present
from just_dna_pipelines.predictions.models import (
    DEFAULT_PREDICTION_MODEL,
    PREDICTION_MODELS,
    PredictionModel,
    is_superseded,
    model_refusal,
)
from just_dna_pipelines.predictions.run_config import (
    DEFAULT_MAX_VARIANTS,
    MAX_REGION_BP,
    VARIANT_SET_ANNOTATED,
    VARIANT_SET_REGION,
    RegionError,
    parse_region,
)

#: The old panel's ceiling: a run is scored variant by variant, about a minute each on a CPU (each model's
#: own figure is its card's `seconds_per_variant`).
MAX_VARIANTS_LIMIT = 200
NORMALIZED_PARQUET = "user_vcf_normalized.parquet"


_START_LOCK = threading.Lock()


class Busy(Invalid):
    """A prediction of this sample is already queued or running."""


class ModelCard(BaseModel):
    """One prediction model, as the panel's model card shows it."""

    id: str
    title: str
    summary: str
    author: str
    licence: str
    licence_url: str
    card_url: str = Field(description="The model's HuggingFace page")
    research_note: str
    window: int = Field(description="Bases the model reads around each variant")
    checkpoint_step: int
    output_stem: str = Field(description="A report of this model is named <output_stem>_<timestamp>.html")
    cached: bool = Field(description="The model's files are on this machine; else the first run fetches them")
    heads: list[str] = Field(description="The model outputs a run reads; a score exists only for a head listed here")
    seconds_per_variant: int = Field(description="Measured CPU time to score one variant with this model")
    superseded: bool = Field(description="Another model has replaced this one as the default; it still runs")
    collection_url: str | None = Field(None, description="The HuggingFace collection the model belongs to")


class PredictionModels(BaseModel):
    """The models and the limits a run is held to."""

    models: list[ModelCard]
    default_model: str = DEFAULT_PREDICTION_MODEL
    default_max_variants: int = DEFAULT_MAX_VARIANTS
    max_variants_limit: int = MAX_VARIANTS_LIMIT
    max_region_bp: int = MAX_REGION_BP


class PredictionStart(BaseModel):
    """What to score: the variants the sample's latest analysis matched, or every variant in a region."""

    model_id: str = Field(DEFAULT_PREDICTION_MODEL, description="An id from GET /api/predictions/models")
    variant_set: Literal["annotated", "region"] = Field(
        VARIANT_SET_ANNOTATED, description="`annotated`: the analysis matches; `region`: every variant in `region`")
    region: str | None = Field(None, max_length=200, description="chrom:start-end, at most max_region_bp bases")
    max_variants: int = Field(DEFAULT_MAX_VARIANTS, ge=1, le=MAX_VARIANTS_LIMIT,
                              description="Score at most this many variants (the model's seconds_per_variant each)")


def model_card(model: PredictionModel) -> ModelCard:
    return ModelCard(
        id=model.id, title=model.title, summary=model.summary, author=model.author, licence=model.licence,
        licence_url=model.licence_url, card_url=model.model_card_url, research_note=model.research_note,
        window=model.window, checkpoint_step=model.checkpoint_step, output_stem=model.output_stem,
        cached=model_files_present(model), heads=list(model.heads), seconds_per_variant=model.seconds_per_variant,
        superseded=is_superseded(model), collection_url=model.collection_url,
    )


def list_models() -> PredictionModels:
    return PredictionModels(models=[model_card(m) for m in PREDICTION_MODELS.values()])


def is_prediction_report(name: str) -> bool:
    """Was this report written by a prediction model (named after the model's output, not a module run)?"""
    return any(name.startswith(f"{model.output_stem}_") for model in PREDICTION_MODELS.values())


def start_prediction(user: str, sample: str, body: PredictionStart) -> JobRecord:
    """A prediction job for ``user/sample``, after the panel's checks; NotFound when no such sample."""
    info = listed_sample(user, sample)
    refused_model = model_refusal(body.model_id)  # unknown, or registered but not published yet
    if refused_model:
        raise Invalid(refused_model)
    sample_dir = get_user_output_dir() / user / sample
    refused = prediction_refusal(info.species, info.declared_build, read_parquet_build(sample_dir))
    if refused:
        raise Invalid(refused)
    if not (sample_dir / NORMALIZED_PARQUET).is_file():
        raise Invalid(f"The file of {info.sample_id} has not been read yet: a prediction can start once the app has read it")
    region: str | None = None
    if body.variant_set == VARIANT_SET_REGION:
        region = (body.region or "").strip()
        if not region:
            raise Invalid("Give a region such as 7:117,559,000-117,560,000")
        try:
            parse_region(region)
        except RegionError as exc:
            raise Invalid(str(exc)) from exc
    elif not (sample_dir / "modules" / "manifest.json").is_file():
        raise Invalid(f"No analysis found for {info.sample_id}. Run an analysis first, or choose a region.")
    with _START_LOCK:  # the check and the job together: two requests at once both started (the review, 2026-12-22)
        running = [j.job_id for j in jobs.active_jobs()
                   if j.kind == "prediction" and j.prediction is not None and j.prediction.sample_id == info.sample_id]
        if running:
            raise Busy(f"A prediction of {info.sample_id} is already in progress (job {running[0]})")
        return jobs.create_prediction_job(PredictionRequest(
            user=user, sample_id=info.sample_id, model_id=body.model_id, variant_set=body.variant_set, region=region,
            max_variants=body.max_variants,
        ))
