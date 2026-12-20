"""
Dagster assets for HuggingFace module annotation.

These assets annotate user VCF files with modules from the
just-dna-seq/annotators HuggingFace repository.

The modules are self-contained - they include all annotation data
and don't require Ensembl joins.

Modules are discovered dynamically by scanning the HF repository folders.
Each module gets its own asset group for clear lineage visualization.
"""

from pathlib import Path

from dagster import (
    asset,
    AssetExecutionContext,
    Output,
    MetadataValue,
    AssetIn,
    AssetSpec,
)

from just_dna_pipelines.annotation.assets import user_vcf_partitions
from just_dna_pipelines.annotation.configs import HfModuleAnnotationConfig
from just_dna_pipelines.annotation.hf_modules import (
    MODULE_TABLES,
    DISCOVERED_MODULES,
    MODULE_INFOS,
    AnnotationManifest,
    get_module_table_url,
)
from just_dna_pipelines.annotation.hf_logic import annotate_vcf_with_all_modules
from just_dna_pipelines.annotation.resources import ensure_vcf_in_user_input_dir


# ============================================================================
# SOURCE ASSET - THE MODULES INSTALLED ON THIS MACHINE
# ============================================================================

# The modules annotation reads: the module store's defaults (`module_store.install_default_modules`) and any the user
# installed or registered. The HuggingFace collection that used to be this source is retired (RM21, 2026-12-20).
installed_modules = AssetSpec(
    key="installed_modules",
    group_name="module_store",
    description="Annotation modules installed on this machine: the module store's default modules "
                "and any the user installed from the Catalog or registered locally.",
    metadata={
        "source": "module store and local modules",
        "type": "external_dataset",
        "modules": ", ".join(DISCOVERED_MODULES),
    },
)


# ============================================================================
# USER MODULE ANNOTATION ASSET
# ============================================================================

@asset(
    description="User VCF annotated with the installed modules. "
                "Produces one parquet file per selected module containing genotype-specific annotations.",
    compute_kind="polars",
    group_name="user_annotations",
    partitions_def=user_vcf_partitions,
    io_manager_key="user_asset_io_manager",
    ins={
        "user_vcf_source": AssetIn(),
        "user_vcf_normalized": AssetIn(),
    },
    deps=[installed_modules],
    metadata={
        "partition_type": "user",
        "output_format": "parquet",
        "storage": "output",
        "annotation_source": "installed_modules",
    },
)
def user_hf_module_annotations(
    context: AssetExecutionContext,
    user_vcf_source: dict,
    user_vcf_normalized: Path,
    config: HfModuleAnnotationConfig,
) -> Output[Path]:
    """
    Annotate user VCF with selected HuggingFace modules.
    
    This asset reads from the pre-normalized parquet produced by
    ``user_vcf_normalized`` (chromosomes stripped of 'chr', genotype
    computed, id renamed to rsid).  Falls back to raw VCF parsing if
    the normalized parquet is not available.
    
    Output structure:
    data/output/users/{user}/{sample}/modules/
    ├── longevitymap_weights.parquet
    ├── lipidmetabolism_weights.parquet
    ├── ...
    └── manifest.json
    """
    logger = context.log
    partition_key = context.partition_key
    
    logger.info(f"HF Module annotation for partition: {partition_key}")
    logger.info(f"VCF source metadata: {user_vcf_source}")
    logger.info(f"Normalized parquet: {user_vcf_normalized}")
    
    if "/" in partition_key:
        user_name, sample_name = partition_key.split("/", 1)
    else:
        user_name = partition_key
        sample_name = config.sample_name
    
    user_name = config.user_name or user_name
    sample_name = config.sample_name or sample_name
    
    # Resolve VCF path (supports local path or Zenodo URL)
    resolved_vcf_path = config.resolve_vcf_path(logger=logger)
    vcf_path = Path(resolved_vcf_path)
    
    if config.zenodo_url:
        logger.info(f"VCF source: Zenodo ({config.zenodo_url})")
    else:
        logger.info(f"VCF source: Local ({vcf_path})")
    
    vcf_path = ensure_vcf_in_user_input_dir(vcf_path, user_name, logger)
    
    # Use pre-normalized parquet when available
    normalized_path: Path | None = None
    if isinstance(user_vcf_normalized, Path) and user_vcf_normalized.exists():
        normalized_path = user_vcf_normalized
    
    manifest, metadata_dict = annotate_vcf_with_all_modules(
        logger=logger,
        vcf_path=vcf_path,
        config=config,
        user_name=user_name,
        sample_name=sample_name,
        normalized_parquet_path=normalized_path,
    )
    
    # Add partition metadata
    metadata_dict["partition_key"] = MetadataValue.text(partition_key)
    
    # Add source type metadata
    if config.zenodo_url:
        metadata_dict["vcf_source_type"] = MetadataValue.text("zenodo")
        metadata_dict["vcf_source_url"] = MetadataValue.url(config.zenodo_url)
    else:
        metadata_dict["vcf_source_type"] = MetadataValue.text("local")
    
    # Return the directory containing all module outputs. The manifest states it, so this holds
    # even when every selected module was skipped and there is no `modules[0]` to read it off.
    return Output(Path(manifest.output_dir), metadata=metadata_dict)


# ============================================================================
# DYNAMICALLY GENERATED MODULE SOURCE ASSETS
# ============================================================================

def create_module_source_assets() -> list[AssetSpec]:
    """
    Create source asset specs for each discovered HF module.
    
    Modules are discovered by scanning the HuggingFace repository folders.
    Each module gets its own asset group, with prefixed asset names for clarity.
    """
    assets = []
    for module_name, info in MODULE_INFOS.items():
        # Core tables, plus the module's own lead table when it is not weights — otherwise a
        # pharm_variants-led module contributes no assets at all, since the weights lookup below
        # raises and is skipped.
        tables = list(MODULE_TABLES)
        if info.lead_table not in tables:
            tables.append(info.lead_table)
        for table in tables:
            try:
                url = get_module_table_url(module_name, table)
                assets.append(
                    AssetSpec(
                        key=f"{module_name}_{table}",
                        group_name=module_name,
                        description=f"{module_name} {table} from HuggingFace (repo: {info.repo_id})",
                        metadata={
                            "module": module_name,
                            "repo": info.repo_id,
                            "table": table,
                            "url": url,
                        },
                        deps=[installed_modules],
                    )
                )
            except ValueError:
                # Table not available for this module
                continue
                
        # Logo and metadata as additional metadata on the weights asset if they exist
        # (Alternatively, we could create separate assets for them, but usually they are small)
    return assets


# Pre-create the module source assets for inclusion in Definitions
hf_module_source_assets = create_module_source_assets()
