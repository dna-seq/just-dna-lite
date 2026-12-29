"""
Dagster assets for annotation pipelines.

Assets represent persistent data products that can be materialized,
tracked, and lineage-aware.
"""

from pathlib import Path

from dagster import (
    asset,
    AssetExecutionContext,
    Output,
    MetadataValue,
    DynamicPartitionsDefinition,
    AssetIn,
    AssetKey,
    AssetMaterialization,
    AssetRecordsFilter,
    AssetSpec,
    DagsterInstance,
    DataVersion,
)

import polars as pl
from pydantic import BaseModel
from just_dna_enricher.download import ensure_snapshot
from just_dna_enricher.locations import SNAPSHOT_REPO_IDS, ensembl_release_label

from just_dna_pipelines.runtime import resource_tracker
from just_dna_pipelines.module_config import (
    QualityFilters,
    _load_config,
    unstated_metric_counts,
)
from just_dna_pipelines.annotation.liftover import default_liftover_inputs
from just_dna_pipelines.annotation.normalization import normalize_vcf
from just_dna_pipelines.annotation.species_assemblies import has_table
from just_dna_pipelines.input_formats import sample_files
from just_dna_pipelines.species import resolve_species
from just_dna_pipelines.annotation.configs import (
    EnsemblAnnotationsConfig,
    AnnotationConfig,
    NormalizeVcfConfig,
)
from just_dna_pipelines.annotation.resources import (
    get_default_ensembl_cache_dir,
    get_user_input_dir,
    get_user_output_dir,
    ensure_vcf_in_user_input_dir,
)
from just_dna_pipelines.annotation.logic import annotate_vcf_with_ensembl, ensembl_group_dirs

#: The Ensembl snapshot's repository, as just-dna-enricher pulls it (its `ensembl` lane).
ENSEMBL_REPO_ID: str = SNAPSHOT_REPO_IDS["ensembl"]


# ============================================================================
# SOURCE ASSETS - HUGGINGFACE REPOS AS REMOTE DATA SOURCES
# ============================================================================

# External source asset representing the HuggingFace dataset.
# This establishes the data lineage: HF Repo → Local Cache → User Analysis
ensembl_hf_dataset = AssetSpec(
    key="ensembl_hf_dataset",
    description=f"Remote Ensembl variation snapshot on HuggingFace Hub ({ENSEMBL_REPO_ID}), "
                "the enricher's `ensembl` lane. The external source of truth for Ensembl variation data.",
    metadata={
        "source": "HuggingFace Hub",
        "repo_id": ENSEMBL_REPO_ID,
        "type": "external_dataset",
        "url": f"https://huggingface.co/datasets/{ENSEMBL_REPO_ID}",
    },
)


# ============================================================================
# DYNAMIC PARTITIONS FOR USER VCF FILES
# ============================================================================

# Dynamic partitions allow tracking each user's annotated file as a separate asset instance
# New users/files can be added at runtime without code changes
user_vcf_partitions = DynamicPartitionsDefinition(name="user_vcf_files")


def get_vcf_source_observation_data(partition_key: str) -> tuple[DataVersion, dict]:
    """Helper to get data version and metadata for user VCF source.
    
    Partition key can be:
    - "{user_name}" (backward compatibility)
    - "{user_name}/{sample_name}" (modern multi-sample approach)
    """
    if "/" in partition_key:
        user_name, sample_name = partition_key.split("/", 1)
    else:
        user_name = partition_key
        sample_name = None
        
    user_vcf_dir = get_user_input_dir() / user_name
    
    if not user_vcf_dir.exists():
        return DataVersion("not_found"), {
            "user_name": MetadataValue.text(user_name),
            "sample_name": MetadataValue.text(sample_name or "all"),
            "status": MetadataValue.text("directory_not_found"),
        }
    
    # Find VCF files
    if sample_name:
        # Match specific sample name (e.g. sample1 matches sample1.vcf or sample1.vcf.gz)
        vcf_files = [f for f in sample_files(user_vcf_dir) if f.name.startswith(sample_name)]
    else:
        vcf_files = sample_files(user_vcf_dir)
    
    if not vcf_files:
        return DataVersion("no_vcf_files"), {
            "user_name": MetadataValue.text(user_name),
            "sample_name": MetadataValue.text(sample_name or "all"),
            "status": MetadataValue.text("no_vcf_files"),
        }
    
    # Use latest modification time as version for staleness detection
    latest_mtime = max(f.stat().st_mtime for f in vcf_files)
    total_size_mb = sum(f.stat().st_size for f in vcf_files) / (1024 * 1024)
    version = f"mtime_{int(latest_mtime)}"
    
    metadata = {
        "user_name": MetadataValue.text(user_name),
        "vcf_count": MetadataValue.int(len(vcf_files)),
        "vcf_files": MetadataValue.text(", ".join(f.name for f in vcf_files)),
        "total_size_mb": MetadataValue.float(round(total_size_mb, 2)),
        "latest_modified": MetadataValue.float(latest_mtime),
        "status": MetadataValue.text("found"),
    }
    
    if sample_name:
        metadata["sample_name"] = MetadataValue.text(sample_name)
        
    return DataVersion(version), metadata


# ============================================================================
# SOURCE ASSET - USER VCF FILES
# ============================================================================

@asset(
    partitions_def=user_vcf_partitions,
    description="User-uploaded VCF files for annotation. Materializes metadata about available VCF files.",
    io_manager_key="source_metadata_io_manager",  # Lightweight metadata-only IO manager
    metadata={
        "storage": "input",
        "format": "vcf",
        "location": "data/input/users/{user_name}/{sample_name}.vcf",
    },
)
def user_vcf_source(context: AssetExecutionContext) -> Output[dict]:
    """
    Source asset representing user VCF uploads.
    
    Materializes metadata about the user's VCF files, enabling proper
    partition tracking and staleness detection for downstream assets.
    """
    partition_key = context.partition_key
    version, metadata = get_vcf_source_observation_data(partition_key)
    
    # Add data version to metadata for tracking
    metadata["data_version"] = MetadataValue.text(version.value)
    
    return Output(
        value={"partition_key": partition_key, "data_version": version.value},
        metadata=metadata
    )


# ============================================================================
# QUALITY FILTERS CONFIG ASSET
# ============================================================================

@asset(
    description="Quality filter settings from modules.yaml. Re-materialize to pick up config changes. "
                "Downstream assets (user_vcf_normalized) depend on this for staleness tracking.",
    compute_kind="config",
)
def quality_filters_config(context: AssetExecutionContext) -> Output[dict]:
    """
    Lightweight asset that materializes the current quality filter settings.

    Reads modules.yaml at materialization time (not import time) so edits
    to the YAML are picked up on re-materialization. The DataVersion is a
    hash of the filter config — when it changes, Dagster marks downstream
    assets as stale.
    """

    config = _load_config()
    filters = config.quality_filters
    logger = context.log

    logger.info(f"Quality filters loaded: {filters.model_dump()}")
    logger.info(f"Config hash: {filters.config_hash()}")

    dump = filters.model_dump()
    metadata_dict: dict = {
        "config_hash": MetadataValue.text(filters.config_hash()),
        "is_active": MetadataValue.bool(filters.is_active),
    }
    if filters.pass_filters:
        metadata_dict["pass_filters"] = MetadataValue.text(", ".join(filters.pass_filters))
    if filters.min_depth is not None:
        metadata_dict["min_depth"] = MetadataValue.int(filters.min_depth)
    if filters.min_qual is not None:
        metadata_dict["min_qual"] = MetadataValue.float(filters.min_qual)

    return Output(
        value=dump,
        data_version=DataVersion(filters.config_hash()),
        metadata=metadata_dict,
    )


# ============================================================================
# NORMALIZED VCF ASSET
# ============================================================================

# What `user_vcf_normalized` derives from a VCF beyond the quality filters. Bump it whenever the same
# VCF and the same filters would now be written differently, so `normalized_parquet_is_current` stops
# reusing parquets written by the older code. 2: rows of a VCF split one per ALT carry their site's
# genotype. 3: the positions the quality filter dropped are kept beside the parquet
# (FILTERED_OUT_SITES_NAME), so restoration never reads a rejected call as an absent site (GitHub issue
# 39). 4: just-vcf reads the file (RM15): a split file's rows are rejoined into sites, `MT` names the
# mitochondrion, `DP` is FORMAT/DP only, and just-vcf's facet is kept beside the parquet
# (VCF_FACET_NAME). 5: a GRCh37 file is lifted to GRCh38 (RM15 liftover), any other non-GRCh38 build
# refused. 6: the dropped records themselves are kept with the caller's numbers
# (FILTERED_OUT_CALLS_NAME), so a page can say what was set aside. 7: just-vcf 0.2.2 lifts a GRCh37 file without
# 0.1.0's faults (RM335: an indel in a repeat of another length on the two assemblies got a wrong genotype; a lifted
# reference block covered a base where the assemblies differ; GitHub issue 58). 8: a VCF whose calls just-vcf reads
# as an array (a chip export converted to VCF) is recorded as a chip, so nothing is inferred for it. 9: in a file
# of two callers' columns a position the callers disagree on is set aside into the dropped records
# (`CallerConflict`) and the rows are in position order; the dropped records are written in a total order (every
# column a sort key). 10: a human file's build is told from its rows (`build_from_rows`, GitHub issue 57): one whose
# header names no build is no longer read as GRCh38 on trust (a GRCh37 one is lifted, an undecided one refused), a
# header the rows contradict is refused, and the facet record keeps the counts (`build_from_rows`). 11: a site a split file
# states as reference once per ALT is one row. A materialization that records none is version 1.
NORMALIZATION_VERSION = 11


class SampleStatement(BaseModel):
    """What a sample's saved details say that decides how its file is read; `""` where nothing was saved."""

    species: str = ""
    reference_genome: str = ""
    vcf_sample: str = ""


def _source_metadata(instance: DagsterInstance, partition_key: str) -> dict:
    records = instance.fetch_materializations(
        records_filter=AssetRecordsFilter(asset_key=AssetKey("user_vcf_source"), asset_partitions=[partition_key]),
        limit=1,
    ).records
    found = records[0].asset_materialization if records else None
    return dict(found.metadata) if found is not None and found.metadata else {}


def saved_sample_statement(instance: DagsterInstance, partition_key: str) -> SampleStatement:
    """The species, the assembly and the sample column the sample's details state: the newest
    `user_vcf_source` materialization's `species`, `reference_genome` and `vcf_sample`, as both UIs, the API
    and `save_vcf_sample` write them.

    **The one source for both normalization and its staleness test** (`normalized_parquet_is_current`): no
    way of starting normalization passes these in its run config (the select-time run, Start Analysis, the CLI
    and the MCP worker give the VCF's path alone), and a value only the config carried would be read by the
    asset and unknown to the test, which would then call the parquet stale after every run.
    """
    metadata = _source_metadata(instance, partition_key)

    def text(name: str) -> str:
        value = metadata.get(name)
        return str(getattr(value, "value", value) or "").strip()

    return SampleStatement(
        species=text("species"), reference_genome=text("reference_genome"), vcf_sample=text("vcf_sample")
    )


def save_vcf_sample(instance: DagsterInstance, partition_key: str, vcf_sample: str) -> None:
    """Save which sample column of a several-sample VCF this sample is, in its details: a new
    `user_vcf_source` materialization holding the last one's metadata with `vcf_sample` replaced, so later
    runs read the same column without being told again. Nothing is written when it is already saved so."""
    if saved_sample_statement(instance, partition_key).vcf_sample == vcf_sample.strip():
        return
    metadata = {**_source_metadata(instance, partition_key), "vcf_sample": vcf_sample.strip()}
    if partition_key not in instance.get_dynamic_partitions(user_vcf_partitions.name):
        instance.add_dynamic_partitions(user_vcf_partitions.name, [partition_key])
    instance.report_runless_asset_event(
        AssetMaterialization(asset_key="user_vcf_source", partition=partition_key, metadata=metadata)
    )


def normalization_species(species_text: str | None) -> str:
    """The species a file is normalized as when that changes how it is read (`species_assemblies`: its own
    chromosomes and assemblies), else `""`: human, no species given, and species without a table alike.

    Recorded on each `user_vcf_normalized` materialization (`normalized_as_species`) and compared by
    `annotation_runner.normalized_parquet_is_current`, so a sample whose species was set after its file was
    prepared is prepared again, without a `NORMALIZATION_VERSION` bump that would redo every human genome.
    """
    species_id = resolve_species(species_text).species_id
    return species_id if species_id is not None and has_table(species_id) else ""


@asset(
    description="Normalized VCF as parquet, read by just-vcf: canonical contig names, split "
                "multi-allelic rows rejoined into sites, genotype from the call, quality-filtered "
                "per modules.yaml settings.",
    compute_kind="polars",
    partitions_def=user_vcf_partitions,
    io_manager_key="user_asset_io_manager",
    ins={
        "user_vcf_source": AssetIn(),
        "quality_filters_config": AssetIn(),
    },
    metadata={
        "partition_type": "user",
        "output_format": "parquet",
        "storage": "output",
    },
)
def user_vcf_normalized(
    context: AssetExecutionContext,
    user_vcf_source: dict,
    quality_filters_config: dict,
    config: NormalizeVcfConfig,
) -> Output[Path]:
    """
    Read a raw VCF, normalise it, apply quality filters, and persist as parquet.

    The work is `normalization.normalize_vcf` (its docstring describes the frame written):
    1. Read the file with just-vcf (`just_vcf.load`); rejoin rows of a VCF split one per ALT
       (`bcftools norm -m-`) into their sites (`just_vcf.rejoin_split`): a split `1/2` reads `1/0` +
       `0/1`, whose `0` is the other ALT, not REF
    2. Apply quality filters from modules.yaml (FILTER, min depth from FORMAT/DP, min qual)
    3. Keep the (chrom, start) of every record the filter dropped in `FILTERED_OUT_SITES_NAME` beside
       the parquet: the caller emitted them, so restoration must not read them as absent
    4. Keep just-vcf's facet (build, callset type, what an absent position means) in `VCF_FACET_NAME`

    If sex="Female" is set, logs a warning when chrY variants are present
    (informational only — never removes chrY).
    """

    logger = context.log
    partition_key = context.partition_key

    logger.info(f"Normalizing VCF for partition: {partition_key}")
    logger.info(f"VCF source metadata: {user_vcf_source}")

    if "/" in partition_key:
        user_name, sample_name = partition_key.split("/", 1)
    else:
        user_name = partition_key
        sample_name = config.sample_name

    user_name = config.user_name or user_name
    sample_name = config.sample_name or sample_name

    vcf_path = Path(config.vcf_path)
    vcf_path = ensure_vcf_in_user_input_dir(vcf_path, user_name, logger)

    filters = QualityFilters.model_validate(quality_filters_config)
    logger.info(f"Quality filters: {filters.model_dump()}")

    # The sample's saved details, and nothing from the run config: what the staleness test can also read.
    statement = saved_sample_statement(context.instance, partition_key)
    species_text = statement.species
    logger.info(f"Saved details: species {statement.species!r}, assembly {statement.reference_genome!r}, "
                f"sample column {statement.vcf_sample!r}")

    with resource_tracker("Normalize VCF to Parquet", context=context):
        result = normalize_vcf(
            vcf_path,
            filters,
            get_user_output_dir() / partition_key,
            run_tag=context.run.run_id,
            compression=config.compression,
            liftover=default_liftover_inputs(),
            species=species_text,
            stated_build=statement.reference_genome or None,
            vcf_sample=statement.vcf_sample or None,
        )
    output_path = result.output_path
    row_count = result.row_count
    rows_before_filter = result.rows_before_filter
    filtered_out_count = result.filtered_out_sites
    if rows_before_filter is not None:
        logger.info(f"Quality filter applied: {rows_before_filter} rows before filter")
    if result.split_rows_flagged:
        logger.info(
            f"Split multi-allelic rows: {result.split_rows_flagged} flagged, rejoined into sites; "
            f"{result.split_rows_left_as_written} left as written (just-vcf could not read them as one site)"
        )
    if result.caller_conflict_sites:
        logger.info(
            f"Two callers' columns: {result.caller_conflict_sites} positions where they state another record or "
            "genotype were set aside with the dropped records"
        )
    for warning in result.warnings:
        logger.info(f"just-vcf: {warning}")
    logger.info(f"VCF facet: {result.facet}")
    if result.species_id is not None:
        logger.info(
            f"Read as a {result.species_id} file on {result.facet.get('assembly_label')}, "
            f"{result.facet.get('assembly_known_from_words')}; contigs renamed: {len(result.contigs_renamed)}, "
            f"rewritten before reading: {result.contigs_rewritten}, on no chromosome: {result.contigs_unmapped}"
        )
    if result.lifted_from is not None:
        logger.info(
            f"Lifted from {result.lifted_from} to {result.facet.get('assembly_label')}: {result.rows_lifted} rows carried, "
            f"left behind by reason: {result.unlifted_reasons}; restoration stays off for this sample"
        )

    # --- chrY informational warning for female-labeled samples ---
    if config.sex and config.sex.strip().lower() == "female":
        y_count = (
            pl.scan_parquet(str(output_path))
            .filter(pl.col("chrom").is_in(["Y", "chrY"]))
            .select(pl.len())
            .collect()
            .item()
        )
        if y_count > 0:
            logger.warning(
                f"WARNING: {y_count} chrY variants found in female-labeled "
                f"sample '{sample_name}'. These are likely sequencing noise "
                f"but are NOT removed. Quality filters may reduce this count."
            )

    file_size_mb = output_path.stat().st_size / (1024 * 1024)

    if rows_before_filter is not None:
        rows_removed = rows_before_filter - row_count
        logger.info(
            f"Quality filter result: {row_count} rows after filter "
            f"({rows_removed} removed, {rows_removed / rows_before_filter * 100:.1f}% filtered)"
        )

    metadata_dict: dict = {
        "partition_key": MetadataValue.text(partition_key),
        "output_path": MetadataValue.path(str(output_path)),
        "row_count": MetadataValue.int(row_count),
        "size_mb": MetadataValue.float(round(file_size_mb, 2)),
    }
    if rows_before_filter is not None:
        metadata_dict["rows_before_filter"] = MetadataValue.int(rows_before_filter)
        metadata_dict["rows_after_filter"] = MetadataValue.int(row_count)
        metadata_dict["rows_removed"] = MetadataValue.int(rows_before_filter - row_count)
    metadata_dict["quality_filters_hash"] = MetadataValue.text(filters.config_hash())
    metadata_dict["normalization_version"] = MetadataValue.int(NORMALIZATION_VERSION)
    metadata_dict["filtered_out_sites"] = MetadataValue.int(filtered_out_count)
    metadata_dict["split_rows_flagged"] = MetadataValue.int(result.split_rows_flagged)
    metadata_dict["split_rows_left_as_written"] = MetadataValue.int(result.split_rows_left_as_written)
    metadata_dict["reference_rows_folded"] = MetadataValue.int(result.reference_rows_folded)
    metadata_dict["caller_conflict_sites"] = MetadataValue.int(result.caller_conflict_sites)
    metadata_dict["reference_blocks"] = MetadataValue.int(result.reference_blocks)
    metadata_dict["vcf_facet"] = MetadataValue.json(result.facet)
    metadata_dict["lifted_from"] = MetadataValue.text(result.lifted_from or "")
    metadata_dict["normalized_as_species"] = MetadataValue.text(normalization_species(species_text))
    metadata_dict["vcf_sample"] = MetadataValue.text(statement.vcf_sample)
    if result.assembly_known_from:
        metadata_dict["assembly"] = MetadataValue.text(str(result.facet.get("assembly_label")))
        metadata_dict["assembly_known_from"] = MetadataValue.text(result.assembly_known_from)
    if result.lifted_from is not None:
        metadata_dict["rows_lifted"] = MetadataValue.int(result.rows_lifted or 0)
        metadata_dict["unlifted_reasons"] = MetadataValue.json(result.unlifted_reasons)
    metadata_dict["just_vcf_warnings"] = MetadataValue.json(result.warnings)

    # Records the caller passed that state no depth/QUAL survive by the threshold abstaining
    # (QualityFilters.unstated_metrics). Say how many, so the policy is visible rather than silent.
    for key, count in unstated_metric_counts(filters, pl.scan_parquet(str(output_path))).items():
        metadata_dict[key] = MetadataValue.int(count)
        if count:
            logger.info(f"Quality filter kept {count} record(s) that state no value for this threshold ({key})")

    return Output(output_path, metadata=metadata_dict)


# ============================================================================
# REFERENCE DATA ASSETS
# ============================================================================

@asset(
    description="The Ensembl variation snapshot (just-dna-enricher's `ensembl` lane) in the local cache.",
    compute_kind="huggingface",
    io_manager_key="annotation_cache_io_manager",
    deps=[ensembl_hf_dataset],  # Depends on the HF source asset for staleness tracking
    metadata={
        "dataset": ENSEMBL_REPO_ID,
        "source": "Ensembl Variation Database",
        "storage": "cache",
    }
)
def ensembl_annotations(context: AssetExecutionContext, config: EnsemblAnnotationsConfig) -> Output[Path]:
    """
    Provision the Ensembl snapshot through just-dna-enricher (``download.ensure_snapshot``), with
    the column groups ``config.groups`` names (consequence, ClinVar, predictors, frequencies by
    default), each gated by its licence under ``config.declared_use``.

    The enricher owns this directory since format 0.8: it pulls ``ENSEMBL_REPO_ID``, writes a pull
    record before the first download, keeps a file only where the snapshot's ``manifest.json``
    attests it, removes and refetches a truncated parquet, and re-pulls a cache whose record names
    another repo. Our own downloader wrote the old repo's files into the same directory, which the
    enricher then reads as a cache that "mixes releases" and resolves nothing (INTEGRATION_0_8
    § 1.29), so it is gone rather than kept beside this.
    """
    logger = context.log
    cache_dir = Path(config.cache_dir) if config.cache_dir is not None else get_default_ensembl_cache_dir()
    logger.info(f"Ensembl cache directory: {cache_dir}")

    with resource_tracker("Provision Ensembl Reference", context=context) as tracker:
        ensure_snapshot(cache_dir, groups=config.groups, declared_use=config.declared_use)

    parquet_files = list((cache_dir / "data").glob("*.parquet"))
    total_size = sum(p.stat().st_size for p in parquet_files) / (1024 ** 3)

    metadata_dict: dict = {
        "cache_path": MetadataValue.path(str(cache_dir.absolute())),
        "num_files": MetadataValue.int(len(parquet_files)),
        "total_size_gb": MetadataValue.float(round(total_size, 2)),
        "repo_id": MetadataValue.text(ENSEMBL_REPO_ID),
        "release": MetadataValue.text(ensembl_release_label(cache_dir) or "not stated"),
        "groups_requested": MetadataValue.text(", ".join(config.groups) or "none"),
    }
    group_dirs, groups_missing = ensembl_group_dirs(cache_dir, config.groups)
    metadata_dict["groups_ready"] = MetadataValue.text(", ".join(group_dirs) or "none")
    if groups_missing:
        metadata_dict["groups_missing"] = MetadataValue.md(
            "\n".join(f"- **{group}**: {reason}" for group, reason in groups_missing.items())
        )
        logger.warning(f"Ensembl groups not ready: {groups_missing}")
    if "report" in tracker:
        report = tracker["report"]
        metadata_dict.update({
            "download_duration_sec": MetadataValue.float(round(report.duration, 2)),
            "download_cpu_percent": MetadataValue.float(round(report.cpu_usage_percent, 1)),
        })

    return Output(cache_dir, metadata=metadata_dict)


# ============================================================================
# USER OUTPUT ASSETS
# ============================================================================

@asset(
    description="User-specific annotated VCF variants with Ensembl variation database. "
                "Uses the normalized VCF (quality-filtered, chr-stripped) as input.",
    compute_kind="polars",
    partitions_def=user_vcf_partitions,
    io_manager_key="user_asset_io_manager",
    ins={
        "ensembl_annotations": AssetIn(input_manager_key="annotation_cache_io_manager"),
        "user_vcf_source": AssetIn(),
        "user_vcf_normalized": AssetIn(),
    },
    metadata={
        "partition_type": "user",
        "output_format": "parquet",
        "storage": "output",
    },
)
def user_annotated_vcf(
    context: AssetExecutionContext,
    ensembl_annotations: Path,
    user_vcf_source: dict,
    user_vcf_normalized: Path,
    config: AnnotationConfig,
) -> Output[Path]:
    """
    Dynamically partitioned asset for user VCF annotations.
    
    Reads from the normalized parquet (chr-stripped, quality-filtered)
    produced by user_vcf_normalized, and joins with Ensembl reference data.
    """
    logger = context.log
    partition_key = context.partition_key
    
    logger.info(f"Received VCF source metadata: {user_vcf_source}")
    
    if "/" in partition_key:
        user_name, sample_name = partition_key.split("/", 1)
    else:
        user_name = partition_key
        sample_name = config.sample_name
    
    user_name = config.user_name or user_name
    sample_name = config.sample_name or sample_name
    
    vcf_path = Path(config.vcf_path)
    vcf_path = ensure_vcf_in_user_input_dir(vcf_path, user_name, logger)
    
    final_output_path, metadata_dict = annotate_vcf_with_ensembl(
        logger=logger,
        vcf_path=vcf_path,
        ensembl_cache=ensembl_annotations,
        config=config,
        user_name=user_name,
        sample_name=sample_name,
        normalized_parquet=user_vcf_normalized,
    )
    
    metadata_dict["partition_key"] = MetadataValue.text(partition_key)
    
    return Output(final_output_path, metadata=metadata_dict)

