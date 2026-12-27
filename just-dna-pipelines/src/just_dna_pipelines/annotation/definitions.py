"""
Dagster Definitions for annotation pipelines.

This module exports the main Definitions object that Dagster uses
to discover all assets, jobs, and resources.
"""

from pathlib import Path
from dagster import Definitions, define_asset_job, AssetSelection

from just_dna_pipelines.annotation.utils import resource_summary_hook
from just_dna_pipelines.annotation.assets import (
    ensembl_hf_dataset,
    ensembl_annotations,
    quality_filters_config,
    user_vcf_source,
    user_vcf_normalized,
    user_annotated_vcf,
)
from just_dna_pipelines.annotation.duckdb_assets import (
    ensembl_duckdb,
    user_annotated_vcf_duckdb,
)
from just_dna_pipelines.annotation.hf_assets import (
    installed_modules,
    user_hf_module_annotations,
    hf_module_source_assets,
)
from just_dna_pipelines.annotation.report_assets import user_longevity_report
from just_dna_pipelines.annotation.compare_assets import compare_samples_job, user_comparison_report
from just_dna_pipelines.annotation.prs_assets import score_prs_job, user_prs_scores
from just_dna_pipelines.annotation.ancestry_assets import compute_ancestry_job, user_ancestry
from just_dna_pipelines.annotation.kinship_assets import estimate_kinship_job, user_kinship_estimates
from just_dna_pipelines.annotation.module_build_assets import build_module_job, registered_custom_module
from just_dna_pipelines.annotation.vcf_export_assets import user_vcf_exports
from just_dna_pipelines.annotation.jobs import (
    annotate_vcf_job, 
    annotate_vcf_duckdb_job,
    build_ensembl_duckdb_job,
)
from just_dna_pipelines.annotation.sensors import discover_user_vcf_sensor
from just_dna_pipelines.annotation.io_managers import (
    source_metadata_io_manager,
    annotation_cache_io_manager,
    user_asset_io_manager,
)
from just_dna_pipelines.annotation.registry import load_module_definitions
from just_dna_pipelines.predictions.assets import (
    grch38_reference_fasta,
    predict_variant_effects_job,
    user_variant_effect_predictions,
)


# Job for normalizing user VCF to parquet (triggered on upload)
normalize_vcf_job = define_asset_job(
    name="normalize_vcf_job",
    selection=AssetSelection.assets("quality_filters_config", "user_vcf_normalized"),
    description="Normalize user VCF (strip chr prefix, compute genotype, apply quality filters) and persist as parquet.",
    tags={"normalization": "vcf", "multi-user": "true"},
    hooks={resource_summary_hook},
)

# Job for HF module annotation
annotate_with_hf_modules_job = define_asset_job(
    name="annotate_with_hf_modules_job",
    selection=AssetSelection.assets("user_hf_module_annotations"),
    description="Annotate user VCF with HuggingFace modules (longevitymap, lipidmetabolism, vo2max, etc.)",
    tags={"annotation": "hf_modules", "multi-user": "true"},
    hooks={resource_summary_hook},
)

# Job for generating longevity report (depends on module annotations)
generate_longevity_report_job = define_asset_job(
    name="generate_longevity_report_job",
    selection=AssetSelection.assets("user_ancestry", "user_longevity_report"),
    description="Generate HTML longevity report from annotated module parquets.",
    tags={"report": "longevity", "multi-user": "true"},
    hooks={resource_summary_hook},
)

# Job for VCF export only (depends on module annotations + normalized VCF)
export_vcf_job = define_asset_job(
    name="export_vcf_job",
    selection=AssetSelection.assets("user_vcf_exports"),
    description="Export annotated parquets to VCF format (per-module + combined).",
    tags={"export": "vcf", "multi-user": "true"},
    hooks={resource_summary_hook},
)

# Job for full pipeline: normalize + annotate + report
annotate_and_report_job = define_asset_job(
    name="annotate_and_report_job",
    selection=AssetSelection.assets(
        "quality_filters_config", "user_vcf_normalized",
        "user_hf_module_annotations", "user_ancestry", "user_longevity_report",
    ),
    description="Full pipeline: normalize VCF, annotate with HF modules, and generate longevity report.",
    tags={"annotation": "hf_modules", "report": "longevity", "multi-user": "true"},
    hooks={resource_summary_hook},
)

# Annotate + report against an already-normalized parquet. `user_vcf_normalized` is not in the
# selection, so the IO manager hands the existing `user_vcf_normalized.parquet` to the module
# annotation asset instead of re-reading the whole VCF. Only valid when that parquet is current for
# the quality filters in force — `annotation_runner.normalized_parquet_is_current` decides, and the
# runner falls back to `annotate_and_report_job` when it is not.
annotate_modules_and_report_job = define_asset_job(
    name="annotate_modules_and_report_job",
    selection=AssetSelection.assets("user_hf_module_annotations", "user_ancestry", "user_longevity_report"),
    description="Annotate an already-normalized VCF with modules and generate the report (no re-normalization).",
    tags={"annotation": "hf_modules", "report": "longevity", "multi-user": "true"},
    hooks={resource_summary_hook},
)

# Job for full pipeline with Ensembl: normalize + HF modules + Ensembl DuckDB + report
annotate_all_job = define_asset_job(
    name="annotate_all_job",
    selection=AssetSelection.assets(
        "quality_filters_config", "user_vcf_normalized",
        "user_hf_module_annotations", "user_annotated_vcf_duckdb",
        "ensembl_duckdb", "ensembl_annotations",
        "user_ancestry", "user_longevity_report",
    ),
    description="Full pipeline: normalize VCF, annotate with HF modules + Ensembl (DuckDB), and generate report.",
    tags={"annotation": "all", "multi-user": "true"},
    hooks={resource_summary_hook},
)

# Job for Ensembl-only annotation: normalize + Ensembl DuckDB (no HF modules, no report)
annotate_ensembl_only_job = define_asset_job(
    name="annotate_ensembl_only_job",
    selection=AssetSelection.assets(
        "quality_filters_config", "user_vcf_normalized",
        "user_annotated_vcf_duckdb",
        "ensembl_duckdb", "ensembl_annotations",
    ),
    description="Ensembl-only pipeline: normalize VCF, annotate with Ensembl variations via DuckDB.",
    tags={"annotation": "ensembl", "multi-user": "true"},
    hooks={resource_summary_hook},
)


def _build_definitions() -> Definitions:
    """Build the combined definitions from core + discovered modules."""
    # 1. Core definitions (Ensembl-based, Polars)
    _core = Definitions(
        assets=[
            ensembl_hf_dataset,
            ensembl_annotations,
            quality_filters_config,
            user_vcf_source,
            user_vcf_normalized,
            user_annotated_vcf,
        ],
        jobs=[annotate_vcf_job, annotate_vcf_duckdb_job, normalize_vcf_job],
        sensors=[discover_user_vcf_sensor],
        resources={
            "source_metadata_io_manager": source_metadata_io_manager,
            "annotation_cache_io_manager": annotation_cache_io_manager,
            "user_asset_io_manager": user_asset_io_manager,
        },
    )
    
    # 2. DuckDB-based alternative assets for performance comparison
    _duckdb = Definitions(
        assets=[ensembl_duckdb, user_annotated_vcf_duckdb],
        jobs=[build_ensembl_duckdb_job],
    )
    
    # 3. HuggingFace module annotation assets (self-contained, no Ensembl needed)
    _hf_modules = Definitions(
        assets=[
            installed_modules,
            user_hf_module_annotations,
            *hf_module_source_assets,
        ],
        jobs=[annotate_with_hf_modules_job],
    )
    
    # 4. Report generation and VCF export assets (depend on module annotation outputs)
    _reports = Definitions(
        assets=[user_longevity_report, user_vcf_exports, user_comparison_report],
        jobs=[
            generate_longevity_report_job,
            export_vcf_job,
            annotate_and_report_job,
            annotate_modules_and_report_job,
            annotate_all_job,
            annotate_ensembl_only_job,
            compare_samples_job,
        ],
    )
    
    # 5. Genome prediction models (variant effects from a sequence model, own report)
    _predictions = Definitions(
        assets=[grch38_reference_fasta, user_variant_effect_predictions],
        jobs=[predict_variant_effects_job],
    )

    # 6. What a sample or a group of samples is asked for beside its annotation: scores, ancestry, relatedness
    _scores = Definitions(
        assets=[user_prs_scores, user_ancestry, user_kinship_estimates],
        jobs=[score_prs_job, compute_ancestry_job, estimate_kinship_job],
    )

    # 7. A person's own module, compiled and registered
    _own_modules = Definitions(assets=[registered_custom_module], jobs=[build_module_job])

    # 8. Discover and merge module definitions from data/modules/
    modules_dir = Path("data") / "modules"
    module_defs_list = load_module_definitions(modules_dir)
    
    # 9. Merge everything
    all_defs = [_core, _duckdb, _hf_modules, _reports, _predictions, _scores, _own_modules]
    if module_defs_list:
        all_defs.extend(module_defs_list)
    
    return Definitions.merge(*all_defs)


# Single Definitions object at module scope (required by Dagster)
defs = _build_definitions()

