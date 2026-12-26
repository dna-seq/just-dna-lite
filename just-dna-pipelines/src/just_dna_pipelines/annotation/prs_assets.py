"""Dagster asset and job for a sample's polygenic scores by PGS Catalog id (RM20 part d).

``user_prs_scores`` scores one sample for the ids it is asked for, against the sample's own inferred superpopulation
(``sample_ancestry``, cached beside the sample; EUR when inconclusive, as the report does). Every score is a file of
its own under ``<sample>/prs_scores/`` (``module_prs.score_ids_cached``, in chunks), so a score already there for this
file is not computed again and a run stopped halfway keeps its finished chunks. The web UI's PRS tab keeps its own
results and its own asset key, ``prs_results``.
"""

from pathlib import Path
from typing import Any

from dagster import (
    AssetExecutionContext,
    AssetSelection,
    Failure,
    MetadataValue,
    Output,
    asset,
    define_asset_job,
)

from just_dna_pipelines.annotation.assets import saved_sample_statement, user_vcf_normalized, user_vcf_partitions
from just_dna_pipelines.annotation.configs import PrsScoresConfig
from just_dna_pipelines.annotation.module_prs import PRS_SCORES_DIRNAME, ScoredIds, score_ids_cached
from just_dna_pipelines.annotation.resources import get_user_output_dir
from just_dna_pipelines.annotation.run_progress import SHORTFALL_KEY, report_progress
from just_dna_pipelines.annotation.utils import resource_summary_hook
from just_dna_pipelines.runtime import resource_tracker
from just_dna_pipelines.sample_ancestry import sample_ancestry, usable_superpopulation
from just_dna_pipelines.species import capability_refusal

PRS_ASSET = "user_prs_scores"
PRS_JOB = "score_prs_job"
DEFAULT_ANCESTRY = "EUR"


def prs_run_config(pgs_ids: list[str], sample_dir: str) -> dict[str, Any]:
    """The ``ops``-keyed run config of ``score_prs_job``."""
    return {"ops": {PRS_ASSET: {"config": {"pgs_ids": list(pgs_ids), "sample_dir": sample_dir}}}}


def shortfall(scored: ScoredIds) -> str:
    """The ids left without a score: the scorer's own answers ("not scored") apart from the failures."""
    return "; ".join(filter(None, [
        "not scored: " + "; ".join(f"{i} ({why})" for i, why in scored.unscored.items()) if scored.unscored else "",
        "scoring failed: " + "; ".join(f"{i} ({why})" for i, why in scored.failed.items()) if scored.failed else "",
    ]))


@asset(
    name=PRS_ASSET,
    description="Polygenic scores of one sample by PGS Catalog id, each with its percentile in the sample's own "
                "inferred ancestry, one cache file per score.",
    compute_kind="prs",
    group_name="user_scores",
    partitions_def=user_vcf_partitions,
    deps=[user_vcf_normalized],
    io_manager_key="user_asset_io_manager",
    metadata={"partition_type": "user", "output_format": "json", "storage": "output"},
)
def user_prs_scores(context: AssetExecutionContext, config: PrsScoresConfig) -> Output[Path]:
    sample_dir = Path(config.sample_dir) if config.sample_dir else get_user_output_dir() / context.partition_key
    refusal = capability_refusal(saved_sample_statement(context.instance, context.partition_key).species or None, "prs")
    if refusal:
        raise Failure(description=refusal)

    def settled(done: int, total: int) -> None:
        context.log.info(f"{done} of {total} scores settled")
        report_progress(done, total, "scores")

    with resource_tracker("Polygenic scores", context=context):
        ancestry = usable_superpopulation(sample_ancestry(sample_dir)) or DEFAULT_ANCESTRY
        context.log.info(f"Scoring {len(config.pgs_ids)} PGS Catalog ids against {ancestry}")
        scored = score_ids_cached(sample_dir, config.pgs_ids, ancestry, on_progress=settled)
    missing = shortfall(scored)
    if scored.failed and not scored.rows:
        raise Failure(description=missing)   # scoring itself failed and there is nothing to show for the run
    if missing:
        context.log.warning(missing)
    scores_dir = sample_dir / PRS_SCORES_DIRNAME
    return Output(
        scores_dir,
        metadata={
            "partition_key": MetadataValue.text(context.partition_key),
            "scores_dir": MetadataValue.path(str(scores_dir.absolute())),
            "ancestry": MetadataValue.text(ancestry),
            "pgs_ids": MetadataValue.text(", ".join(config.pgs_ids)),
            "scores_requested": MetadataValue.int(len(config.pgs_ids)),
            "scores_available": MetadataValue.int(len(scored.rows)),
            **({SHORTFALL_KEY: MetadataValue.text(missing)} if missing else {}),
        },
    )


score_prs_job = define_asset_job(
    name=PRS_JOB,
    selection=AssetSelection.assets(PRS_ASSET),
    description="Compute one sample's polygenic scores for the given PGS Catalog ids, from its normalized genome.",
    tags={"scores": "prs", "multi-user": "true"},
    hooks={resource_summary_hook},
)
