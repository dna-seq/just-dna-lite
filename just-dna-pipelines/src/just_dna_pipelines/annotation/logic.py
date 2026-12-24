"""
Shared business logic for VCF annotation.

This module contains the core annotation logic that is used by
Dagster assets and ops.
"""

from pathlib import Path
from typing import Optional

import duckdb
import polars as pl
from dagster import MetadataValue

from just_dna_pipelines.runtime import resource_tracker
from just_dna_pipelines.annotation.chromosomes import (
    rewrite_chromosome_column_to_chr_prefixed,
    get_input_chrom_style_and_values,
)
from just_dna_pipelines.annotation.builds import UnsupportedBuildError, build_metadata, require_analysable
from just_dna_pipelines.species import capability_refusal
from just_dna_pipelines.annotation.configs import AnnotationConfig, remove_duckdb_temp_dir
from just_dna_enricher.locations import EnsemblGroupReleaseError, ensembl_group_dir
from just_dna_pipelines.annotation.resources import get_user_output_dir, get_ensembl_parquet_dir

#: A temporary number for each sample row while the DuckDB engine merges its core matches (issue 40).
SAMPLE_ROW = "_sample_row"

#: The column a split Ensembl group joins the core on, with `chrom` (enricher RM437). Within one release only.
ENSEMBL_ROW_KEY = "row_idx"


def ensembl_group_dirs(ensembl_cache: Path, groups: list[str]) -> tuple[dict[str, Path], dict[str, str]]:
    """The directory of each named group attested at the core's release, and why each other one is not.

    `locations.ensembl_group_dir` is the one reader of the layout and holds the check that the group was
    pulled at the core's release (its `row_idx` would otherwise point at other variants). A group not
    pulled, half pulled or from another release is left out with the enricher's sentence as the reason.
    """
    ready: dict[str, Path] = {}
    missing: dict[str, str] = {}
    for group in groups:
        try:
            ready[group] = ensembl_group_dir(ensembl_cache, group)
        except EnsemblGroupReleaseError as error:
            missing[group] = str(error)
    return ready, missing


def merge_matches_per_sample_row(annotated_lf: pl.LazyFrame, sample_columns: list[str]) -> pl.LazyFrame:
    """One row per sample row again, after the core join gave a variant one row per dbSNP id (issue 40).

    `annotated_lf` carries `SAMPLE_ROW`; `sample_columns` are the sample's own (kept from its first
    row). Every other column came from Ensembl and is merged as `_merge_expr` says for DuckDB: distinct
    texts joined with ";" in sorted order, numbers by max, anything else its first value.
    """
    schema = annotated_lf.collect_schema()
    merged: list[pl.Expr] = []
    for name, dtype in schema.items():
        if name == SAMPLE_ROW:
            continue
        if name in sample_columns:
            merged.append(pl.col(name).first())
        elif dtype == pl.String:
            joined = pl.col(name).drop_nulls().unique().sort().str.join(";")
            merged.append(pl.when(pl.col(name).is_not_null().any()).then(joined).otherwise(None).alias(name))
        elif dtype.is_numeric():
            merged.append(pl.col(name).max())
        else:
            merged.append(pl.col(name).first())
    return (
        annotated_lf.group_by(SAMPLE_ROW).agg(merged)
        .sort(SAMPLE_ROW).drop(SAMPLE_ROW)
        .select([c for c in schema.names() if c != SAMPLE_ROW])
    )


def _merge_expr(column: str, duckdb_type: str) -> str:
    """How one Ensembl column is merged over the core rows a sample variant matched (issue 40).

    Text: the distinct values joined with ";" in sorted order, so two dbSNP ids for one allele read
    as the VCF writes them and a value only one row carries is kept. Numbers: the maximum (a
    frequency or a score, where the rows disagree at most by rounding). Anything else: any value.
    """
    numeric = ("TINYINT", "SMALLINT", "INTEGER", "BIGINT", "HUGEINT", "FLOAT", "DOUBLE", "DECIMAL", "UTINYINT",
               "USMALLINT", "UINTEGER", "UBIGINT", "REAL")
    if duckdb_type.upper() == "VARCHAR":
        return f"string_agg(DISTINCT {column}, ';' ORDER BY {column}) AS {column}"
    if duckdb_type.upper().startswith(numeric):
        return f"max({column}) AS {column}"
    return f"any_value({column}) AS {column}"


def _chrom_of_parquet(path: Path) -> str:
    """`homo_sapiens-chr1.parquet` -> `1`: the chromosome part after the last hyphen, `chr` stripped."""
    return path.stem.lower().rsplit("-", 1)[-1].replace("chr", "")


def join_ensembl_groups(
    annotated_lf: pl.LazyFrame,
    group_dirs: dict[str, Path],
    chroms: set[str],
) -> pl.LazyFrame:
    """Left-join each group's columns onto rows already joined to the core, on `(chrom, row_idx)`.

    The core join comes first, so each group is joined to the sample's matched rows, not to the whole
    release. A group holds at most one row per core row (`per_transcript` false for every group joined
    here), and a core row a group says nothing about keeps nulls. Only the files of the sample's
    chromosomes are scanned. A group column whose name the sample already uses gets `_ensembl`.
    """
    keys = ["chrom", ENSEMBL_ROW_KEY]
    matched_keys = annotated_lf.select(keys).drop_nulls().unique()
    for group_dir in group_dirs.values():
        files = sorted(p for p in group_dir.glob("*.parquet") if _chrom_of_parquet(p) in chroms)
        if not files:
            continue
        # Cut the group to the matched rows first (semi join, hashed on the matched keys), so the
        # left join never hashes a whole chromosome's group (see the DuckDB engine's step 2).
        group_lf = pl.scan_parquet(files).join(matched_keys, on=keys, how="semi")
        annotated_lf = annotated_lf.join(group_lf, on=keys, how="left", suffix="_ensembl")
    return annotated_lf


def annotate_vcf_with_ensembl(
    logger,
    vcf_path: Path,
    ensembl_cache: Path,
    config: AnnotationConfig,
    user_name: str,
    sample_name: Optional[str] = None,
    normalized_parquet: Optional[Path] = None,
) -> tuple[Path, dict]:
    """
    Core VCF annotation logic used by Dagster assets and ops.
    
    Args:
        logger: Logger instance (can be Dagster context.log or Python logging)
        vcf_path: Path to the input VCF file (names the output; never read)
        ensembl_cache: Path to the Ensembl reference cache
        config: AnnotationConfig with annotation parameters
        user_name: User identifier for output organization
        sample_name: Optional sample name for output organization
        normalized_parquet: The user_vcf_normalized parquet (quality-filtered); required, a missing
            one raises FileNotFoundError.
        
    Returns:
        Tuple of (output_path, metadata_dict)
    """
    # Organize output by user and optionally sample
    if config.output_path:
        final_output_path = Path(config.output_path)
    else:
        if sample_name:
            user_dir = get_user_output_dir() / user_name / sample_name
        else:
            user_dir = get_user_output_dir() / user_name
            
        user_dir.mkdir(parents=True, exist_ok=True)
        final_output_path = user_dir / f"{vcf_path.stem}_annotated.parquet"
        logger.info(f"Output for user '{user_name}' (sample: {sample_name or 'default'}): {final_output_path}")
    
    with resource_tracker("Annotate VCF with Ensembl") as tracker:
        join_columns = config.join_columns or ["chrom", "start", "ref", "alt"]
        chrom_col = "chrom" if "chrom" in join_columns else "chrom"

        if normalized_parquet is None or not normalized_parquet.exists():
            raise FileNotFoundError(
                f"No normalized parquet for {vcf_path.name}: every annotation reads the quality-filtered "
                "user_vcf_normalized parquet, never the raw VCF. Normalize the sample first "
                "(normalize_vcf_job, or select it in the web UI)."
            )
        parquet_build = require_analysable(config.species, config.reference_genome, normalized_parquet.parent)
        # The Ensembl snapshot is the human one: joined to another species' positions it would annotate a dog's
        # variant with whatever human variant sits at the same number.
        no_ensembl = capability_refusal(config.species, "ensembl")
        if no_ensembl:
            raise UnsupportedBuildError(no_ensembl)
        logger.info(f"Using normalized parquet: {normalized_parquet}")
        input_dataframe = pl.scan_parquet(normalized_parquet)

        parquet_dir = get_ensembl_parquet_dir(ensembl_cache)

        # Get input chromosome style and values
        _, input_chrom_values = get_input_chrom_style_and_values(input_dataframe, chrom_col)

        # Determine files to scan based on input chromosomes
        input_chroms_normalized = {c.lower().replace("chr", "") for c in input_chrom_values}
        
        relevant_parquet_files = []
        for p in parquet_dir.glob("*.parquet"):
            if _chrom_of_parquet(p) in input_chroms_normalized:
                relevant_parquet_files.append(p)
        
        if not relevant_parquet_files:
            logger.warning(f"No relevant parquet files found for chromosomes: {input_chrom_values}")
            final_output_path.parent.mkdir(parents=True, exist_ok=True)
            input_dataframe.sink_parquet(final_output_path, compression=config.compression, engine="streaming")
            
            file_size_mb = final_output_path.stat().st_size / (1024 * 1024)
            num_columns = len(pl.scan_parquet(final_output_path).collect_schema())
            
            return final_output_path, {
                "output_file": MetadataValue.path(str(final_output_path.absolute())),
                "file_size_mb": MetadataValue.float(round(file_size_mb, 2)),
                "num_columns": MetadataValue.int(num_columns),
                "compression": MetadataValue.text(config.compression),
            }

        logger.info(f"Scanning {len(relevant_parquet_files)} relevant Ensembl files...")
        ensembl_lf = pl.scan_parquet(relevant_parquet_files)

        # Detect chromosome naming style from reference
        reference_sample = ensembl_lf.select(pl.col(chrom_col).head(10)).collect().get_column(chrom_col).to_list()
        reference_has_chr = any(c.lower().startswith("chr") for c in reference_sample if c)

        # The normalized parquet names primary contigs without `chr`; match a reference that uses it.
        input_lf = input_dataframe
        if reference_has_chr:
            input_lf = rewrite_chromosome_column_to_chr_prefixed(input_lf, chrom_col=chrom_col)

        # Rename Ensembl 'id' column to 'rsid'
        if "id" in ensembl_lf.collect_schema().names():
            ensembl_lf = ensembl_lf.rename({"id": "rsid"})

        # Left join on the core, then each column group on the core's row (enricher RM437); then back
        # to one row per sample row, merging the core rows one variant matched (issue 40)
        input_lf = input_lf.with_row_index(SAMPLE_ROW)
        sample_columns = input_lf.collect_schema().names()
        annotated_lf = input_lf.join(
            ensembl_lf,
            on=join_columns,
            how="left",
            suffix="_ensembl"
        )
        group_dirs, groups_missing = ensembl_group_dirs(ensembl_cache, config.ensembl_groups)
        for group, reason in groups_missing.items():
            logger.warning(f"Ensembl group '{group}' not joined: {reason}")
        annotated_lf = join_ensembl_groups(annotated_lf, group_dirs, input_chroms_normalized)
        if ENSEMBL_ROW_KEY in annotated_lf.collect_schema().names():
            annotated_lf = annotated_lf.drop(ENSEMBL_ROW_KEY)
        annotated_lf = merge_matches_per_sample_row(annotated_lf, sample_columns)

        # Reorder columns
        columns = annotated_lf.collect_schema().names()
        if "rsid" in columns and "id" in columns:
            id_idx = columns.index("id")
            columns.remove("rsid")
            columns.insert(id_idx, "rsid")
            annotated_lf = annotated_lf.select(columns)

        final_output_path.parent.mkdir(parents=True, exist_ok=True)
        annotated_lf.sink_parquet(
            final_output_path, 
            compression=config.compression, 
            engine="streaming"
        )
    
    # Get file stats and resource metrics for metadata
    file_size_mb = final_output_path.stat().st_size / (1024 * 1024)
    num_columns = len(pl.scan_parquet(final_output_path).collect_schema())
    
    metadata_dict = {
        "user_name": MetadataValue.text(user_name),
        "sample_name": MetadataValue.text(sample_name or "default"),
        "sample_description": MetadataValue.text(config.sample_description or "No description provided"),
        "sequencing_type": MetadataValue.text(config.sequencing_type),
        "species": MetadataValue.text(config.species),
        **{k: MetadataValue.text(v) for k, v in build_metadata(config.reference_genome, parquet_build).items()},
        "source_vcf": MetadataValue.path(str(vcf_path.absolute())),
        "output_file": MetadataValue.path(str(final_output_path.absolute())),
        "file_size_mb": MetadataValue.float(round(file_size_mb, 2)),
        "num_columns": MetadataValue.int(num_columns),
        "compression": MetadataValue.text(config.compression),
        "ensembl_groups_joined": MetadataValue.text(", ".join(group_dirs) or "none"),
    }
    if groups_missing:
        metadata_dict["ensembl_groups_missing"] = MetadataValue.md(
            "\n".join(f"- **{group}**: {reason}" for group, reason in groups_missing.items())
        )
    
    # Add resource metrics if available
    if "report" in tracker:
        report = tracker["report"]
        metadata_dict.update({
            "duration_sec": MetadataValue.float(round(report.duration, 2)),
            "cpu_percent": MetadataValue.float(round(report.cpu_usage_percent, 1)),
            "peak_memory_mb": MetadataValue.float(round(report.peak_memory_mb, 2)),
            "memory_delta_mb": MetadataValue.float(round(report.memory_delta_mb, 2)),
        })
    
    return final_output_path, metadata_dict


def annotate_vcf_with_duckdb(
    logger,
    vcf_path: Path,
    duckdb_path: Path,
    config: AnnotationConfig,
    user_name: str,
    sample_name: Optional[str] = None,
    normalized_parquet: Optional[Path] = None,
    ensembl_cache: Optional[Path] = None,
) -> tuple[Path, dict]:
    """
    Annotate VCF using DuckDB with memory-efficient streaming.
    
    This provides maximum memory efficiency by:
    - Reading VCF directly from Parquet/file into DuckDB
    - Using DuckDB's streaming join engine
    - Writing results directly to Parquet without collecting
    - Leveraging Parquet column statistics for filtering
    
    Args:
        logger: Logger instance
        vcf_path: Path to the input VCF file (names the output; never read)
        duckdb_path: Path to the DuckDB database
        config: AnnotationConfig with annotation parameters
        user_name: User identifier
        sample_name: Optional sample name
        normalized_parquet: The user_vcf_normalized parquet (quality-filtered); required, a missing
            one raises FileNotFoundError.
        ensembl_cache: The Ensembl lane directory whose column groups are joined; by default the
            directory holding the DuckDB catalog, where `ensembl_duckdb` writes it.
        
    Returns:
        Tuple of (output_path, metadata_dict)
    """
    # Organize output
    if config.output_path:
        final_output_path = Path(config.output_path)
    else:
        if sample_name:
            user_dir = get_user_output_dir() / user_name / sample_name
        else:
            user_dir = get_user_output_dir() / user_name
            
        user_dir.mkdir(parents=True, exist_ok=True)
        final_output_path = user_dir / f"{vcf_path.stem}_ensembl_annotated.parquet"
        logger.info(f"DuckDB output for user '{user_name}': {final_output_path}")
    
    with resource_tracker("Annotate VCF with DuckDB") as tracker:
        join_columns = config.join_columns or ["chrom", "start", "ref", "alt"]
        chrom_col = "chrom"

        if normalized_parquet is None or not normalized_parquet.exists():
            raise FileNotFoundError(
                f"No normalized parquet for {vcf_path.name}: every annotation reads the quality-filtered "
                "user_vcf_normalized parquet, never the raw VCF. Normalize the sample first "
                "(normalize_vcf_job, or select it in the web UI)."
            )
        parquet_build = require_analysable(config.species, config.reference_genome, normalized_parquet.parent)
        # The Ensembl snapshot is the human one: joined to another species' positions it would annotate a dog's
        # variant with whatever human variant sits at the same number.
        no_ensembl = capability_refusal(config.species, "ensembl")
        if no_ensembl:
            raise UnsupportedBuildError(no_ensembl)
        logger.info(f"Using normalized parquet: {normalized_parquet}")
        input_lf = pl.scan_parquet(normalized_parquet)
        
        # Get input chromosome style (minimal scan)
        _, input_chrom_values = get_input_chrom_style_and_values(input_lf, chrom_col)
        
        # Connect to DuckDB with memory-efficient settings
        logger.info(f"Connecting to DuckDB: {duckdb_path}")
        con = duckdb.connect(str(duckdb_path), read_only=True)
        
        # Configure for memory efficiency (auto-detect if not provided); it spills beside the output.
        from just_dna_pipelines.annotation.duckdb_assets import configure_duckdb_for_memory_efficiency
        spill = configure_duckdb_for_memory_efficiency(
            con, config.duckdb_config, logger, spill_beside=final_output_path.parent
        )
        configured_spill = config.duckdb_config.temp_directory if config.duckdb_config else None
        
        view_name = "ensembl_variations"
        available = [row[0] for row in con.execute("SHOW TABLES").fetchall()]
        
        if view_name not in available:
            logger.warning(f"View '{view_name}' not found. Available: {available}")
            con.close()
            remove_duckdb_temp_dir(spill, configured_spill)
            final_output_path.parent.mkdir(parents=True, exist_ok=True)
            input_lf.sink_parquet(final_output_path, compression=config.compression)
            
            file_size_mb = final_output_path.stat().st_size / (1024 * 1024)
            num_columns = len(pl.scan_parquet(final_output_path).collect_schema())
            
            return final_output_path, {
                "output_file": MetadataValue.path(str(final_output_path.absolute())),
                "file_size_mb": MetadataValue.float(round(file_size_mb, 2)),
                "num_columns": MetadataValue.int(num_columns),
                "warning": MetadataValue.text(f"View {view_name} not found"),
            }
        
        # Sample reference data to check chromosome style (only 10 rows)
        reference_sample = con.execute(f"SELECT {chrom_col} FROM {view_name} LIMIT 10").fetchall()
        reference_has_chr = any(
            str(c[0]).lower().startswith("chr") 
            for c in reference_sample
            if c and c[0] is not None
        )
        
        # The normalized parquet names primary contigs without `chr`; match a reference that uses it.
        if reference_has_chr:
            input_lf = rewrite_chromosome_column_to_chr_prefixed(input_lf, chrom_col=chrom_col)

        # DuckDB reads the normalized parquet directly, unless the reference names contigs with `chr`:
        # then the renamed copy is written into this run's spill folder, never the system temp folder.
        if not reference_has_chr:
            vcf_parquet_for_duckdb = normalized_parquet
            temp_vcf_parquet = None
            logger.info(f"DuckDB reading normalized parquet directly: {vcf_parquet_for_duckdb}")
        else:
            temp_vcf_parquet = Path(spill) / f"input_{final_output_path.stem}.parquet"
            logger.info("Writing input to temporary Parquet for DuckDB...")
            input_lf.sink_parquet(temp_vcf_parquet, compression="snappy")
            vcf_parquet_for_duckdb = temp_vcf_parquet
        
        # Build join query - DuckDB will stream this
        join_conditions = " AND ".join([f"v.{col} = e.{col}" for col in join_columns])
        core_columns = [row[0] for row in con.execute(f"DESCRIBE {view_name}").fetchall()]
        core_excluded = [*join_columns, *([ENSEMBL_ROW_KEY] if ENSEMBL_ROW_KEY in core_columns else [])]

        # Each column group joins the core's row on (chrom, row_idx), read straight from its attested
        # files for the sample's chromosomes (enricher RM437); the catalog's view stays the core's.
        # The DuckDB catalog lives in the lane's directory (`ensembl_duckdb`), hence its parent.
        input_chroms_normalized = {c.lower().replace("chr", "") for c in input_chrom_values}
        group_dirs, groups_missing = (
            ensembl_group_dirs(ensembl_cache or duckdb_path.parent, config.ensembl_groups)
            if ENSEMBL_ROW_KEY in core_columns else ({}, {"all": f"the core view has no {ENSEMBL_ROW_KEY}"})
        )
        for group, reason in groups_missing.items():
            logger.warning(f"Ensembl group '{group}' not joined: {reason}")
        group_files: dict[str, list[str]] = {}
        for group, group_dir in group_dirs.items():
            files = sorted(str(f) for f in group_dir.glob("*.parquet") if _chrom_of_parquet(f) in input_chroms_normalized)
            if files:
                group_files[group] = files
        compression = config.compression.upper()

        logger.info(f"Executing streaming DuckDB join on {view_name}...")
        # The core's own columns beyond the join key (its dbSNP `id`), and their types, for step 2.
        core_types = {row[0]: row[1] for row in con.execute(f"DESCRIBE {view_name}").fetchall()}
        core_extra = [c for c in core_types if c not in join_columns and c != ENSEMBL_ROW_KEY]
        two_steps = ENSEMBL_ROW_KEY in core_types
        # Step 1, the core: every sample row with its matching core rows (an allele can carry several
        # dbSNP ids, one core row each), row_idx kept for step 2.
        core_target = final_output_path.with_name(final_output_path.stem + ".core.tmp.parquet") if two_steps else final_output_path
        core_keep = [c for c in core_excluded if c != ENSEMBL_ROW_KEY] if two_steps else core_excluded
        # Each sample row is numbered so step 2 merges by sample row, never by site: a VCF that lists
        # one site twice keeps both rows.
        sample_source = (
            f"(SELECT *, row_number() OVER () AS {SAMPLE_ROW} FROM read_parquet('{vcf_parquet_for_duckdb}'))"
            if two_steps else f"read_parquet('{vcf_parquet_for_duckdb}')"
        )
        con.execute(f"""
            COPY (
                SELECT 
                    v.*,
                    e.* EXCLUDE ({', '.join(core_keep)})
                FROM {sample_source} v
                LEFT JOIN {view_name} e
                    ON {join_conditions}
            ) TO '{core_target}' 
            (FORMAT PARQUET, COMPRESSION '{compression}')
        """)

        # Step 2: back to one row per sample variant (GitHub issue 40: 818 sites of one genome came
        # out twice or more, once per dbSNP id), with the groups joined, one chromosome at a time.
        # Each group is first cut to the rows the sample matched and kept as a temporary table, so
        # DuckDB plans the joins from its real size. As one query it expected 555 million rows where
        # 4 million matched, and spilled 87 GB under an 8 GB cap (2026-12-16; ~96 GB, Slurm 6677247).
        if two_steps:
            key = SAMPLE_ROW
            core_source = f"read_parquet('{core_target}')"
            merged_types = {c: core_types[c] for c in core_extra}
            group_columns: list[str] = []
            for index, files in enumerate(group_files.values()):
                for name, dtype, *_ in con.execute(f"DESCRIBE SELECT * FROM read_parquet('{files[0]}')").fetchall():
                    if name not in ("chrom", ENSEMBL_ROW_KEY) and name not in merged_types:
                        merged_types[name] = dtype
                        group_columns.append(f"g{index}.{name}")
            sample_columns = [
                row[0] for row in con.execute(f"DESCRIBE SELECT * FROM {core_source}").fetchall()
                if row[0] not in (*core_extra, ENSEMBL_ROW_KEY)
            ]
            from_sample = ", ".join(f"m.{c}" for c in sample_columns)
            from_ensembl = "".join(f", m.{c}" for c in core_extra) + "".join(f", {c}" for c in group_columns)
            joins = "".join(
                f" LEFT JOIN g{index} ON g{index}.{ENSEMBL_ROW_KEY} = m.{ENSEMBL_ROW_KEY}" for index in range(len(group_files))
            )
            merged = "".join(f", {_merge_expr(c, t)}" for c, t in merged_types.items())

            # A contig no group has a file for goes with the others of its kind, in one last pass.
            file_of = [{_chrom_of_parquet(Path(f)): f for f in files} for files in group_files.values()]
            contigs = [row[0] for row in con.execute(f"SELECT DISTINCT chrom FROM {core_source} ORDER BY chrom").fetchall()]
            covered = [c for c in contigs if any(str(c).lower().replace("chr", "") in files for files in file_of)]
            passes = [[c] for c in covered] + [[c for c in contigs if c not in covered]]
            parts: list[Path] = []
            for number, chroms in enumerate([chroms for chroms in passes if chroms] or [[]]):
                con.execute(f"CREATE OR REPLACE TEMP TABLE m AS SELECT * FROM {core_source} WHERE chrom IN (SELECT unnest(?::VARCHAR[]))", [chroms])
                con.execute(f"CREATE OR REPLACE TEMP TABLE k AS SELECT DISTINCT {ENSEMBL_ROW_KEY} FROM m WHERE {ENSEMBL_ROW_KEY} IS NOT NULL")
                for index, files in enumerate(file_of):
                    mine = files.get(str(chroms[0]).lower().replace("chr", "")) if chroms else None
                    source, rows = (mine, "") if mine else (next(iter(files.values())), " LIMIT 0")
                    con.execute(
                        f"CREATE OR REPLACE TEMP TABLE g{index} AS "
                        f"SELECT * FROM read_parquet('{source}') SEMI JOIN k USING ({ENSEMBL_ROW_KEY}){rows}"
                    )
                part = final_output_path.with_name(f"{final_output_path.stem}.{number}.tmp.parquet")
                parts.append(part)
                # Where one variant matched several core rows (784 of 4,657,289 on a whole genome), the values
                # are merged per column: distinct texts joined with ";" in sorted order (the VCF ID
                # convention), numbers by max. Every other row is whole already and passes as it is.
                con.execute(f"""
                    COPY (
                        WITH several AS (
                            SELECT {key} FROM m WHERE {ENSEMBL_ROW_KEY} IS NOT NULL GROUP BY {key} HAVING count(*) > 1
                        ),
                        whole AS (
                            SELECT {from_sample}{from_ensembl} FROM m{joins} WHERE m.{key} NOT IN (SELECT {key} FROM several)
                        ),
                        j AS (
                            SELECT m.{key}{from_ensembl} FROM m{joins} WHERE m.{key} IN (SELECT {key} FROM several)
                        ),
                        a AS (SELECT {key}{merged} FROM j GROUP BY {key}),
                        base AS (
                            SELECT {from_sample} FROM m WHERE m.{key} IN (SELECT {key} FROM several)
                            QUALIFY row_number() OVER (PARTITION BY m.{key} ORDER BY m.{ENSEMBL_ROW_KEY} NULLS LAST) = 1
                        )
                        SELECT * FROM whole
                        UNION ALL BY NAME
                        SELECT base.*, a.* EXCLUDE ({key}) FROM base JOIN a ON base.{key} = a.{key}
                    ) TO '{part}' (FORMAT PARQUET, COMPRESSION '{compression}')
                """)
            for table in ["m", "k", *(f"g{index}" for index in range(len(file_of)))]:
                con.execute(f"DROP TABLE IF EXISTS {table}")
            part_list = ", ".join(f"'{part}'" for part in parts)
            con.execute(f"""
                COPY (SELECT * EXCLUDE ({key}) FROM read_parquet([{part_list}]) ORDER BY {key})
                TO '{final_output_path}' (FORMAT PARQUET, COMPRESSION '{compression}')
            """)
            for part in parts:
                part.unlink()
            core_target.unlink()
        con.close()
        
        if temp_vcf_parquet is not None and temp_vcf_parquet.exists():
            temp_vcf_parquet.unlink()
        remove_duckdb_temp_dir(spill, configured_spill)
        
        logger.info(f"Annotation complete, written to {final_output_path}")
    
    # Collect metadata (lazy scan, no collection)
    file_size_mb = final_output_path.stat().st_size / (1024 * 1024)
    output_schema = pl.scan_parquet(final_output_path).collect_schema()
    num_columns = len(output_schema)
    
    # Get row count efficiently (from Parquet metadata)
    num_rows = pl.scan_parquet(final_output_path).select(pl.len()).collect().item()
    
    metadata_dict = {
        "user_name": MetadataValue.text(user_name),
        "sample_name": MetadataValue.text(sample_name or "default"),
        "sample_description": MetadataValue.text(config.sample_description or "No description"),
        "sequencing_type": MetadataValue.text(config.sequencing_type),
        "species": MetadataValue.text(config.species),
        **{k: MetadataValue.text(v) for k, v in build_metadata(config.reference_genome, parquet_build).items()},
        "source_vcf": MetadataValue.path(str(vcf_path.absolute())),
        "output_file": MetadataValue.path(str(final_output_path.absolute())),
        "file_size_mb": MetadataValue.float(round(file_size_mb, 2)),
        "num_rows": MetadataValue.int(num_rows),
        "num_columns": MetadataValue.int(num_columns),
        "compression": MetadataValue.text(config.compression),
        "engine": MetadataValue.text("duckdb_streaming"),
        "ensembl_groups_joined": MetadataValue.text(", ".join(group_dirs) or "none"),
    }
    if groups_missing:
        metadata_dict["ensembl_groups_missing"] = MetadataValue.md(
            "\n".join(f"- **{group}**: {reason}" for group, reason in groups_missing.items())
        )
    
    # Add resource metrics if available
    if "report" in tracker:
        report = tracker["report"]
        metadata_dict.update({
            "duration_sec": MetadataValue.float(round(report.duration, 2)),
            "cpu_percent": MetadataValue.float(round(report.cpu_usage_percent, 1)),
            "peak_memory_mb": MetadataValue.float(round(report.peak_memory_mb, 2)),
            "memory_delta_mb": MetadataValue.float(round(report.memory_delta_mb, 2)),
        })
    
    return final_output_path, metadata_dict

