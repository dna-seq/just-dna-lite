"""
Shared business logic for VCF annotation.

This module contains the core annotation logic that is used by
Dagster assets and ops.
"""

import tempfile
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
from just_dna_pipelines.annotation.ensembl_lookup import ALLELE, SAMPLE_ROW, SEQUENCES, match_sample_to_core
from just_dna_enricher.locations import EnsemblGroupReleaseError, ensembl_group_dir
from just_dna_pipelines.annotation.resources import get_user_output_dir, get_ensembl_parquet_dir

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


#: For a record with several alternatives: each one's numbers, `column:first|second`, columns separated by `/`.
NUMBERS_BY_ALTERNATIVE = "numbers_by_alternative"


def _is_number(duckdb_type: str) -> bool:
    return duckdb_type.upper().startswith((
        "TINYINT", "SMALLINT", "INTEGER", "BIGINT", "HUGEINT", "FLOAT", "DOUBLE", "DECIMAL", "UTINYINT", "USMALLINT",
        "UINTEGER", "UBIGINT", "REAL"))


def _merge_expr(column: str, duckdb_type: str) -> str:
    """How one Ensembl column is merged over the core rows a sample variant matched (issue 40).

    Text: the distinct values joined with ";" in sorted order, so two dbSNP ids for one allele read
    as the VCF writes them and a value only one row carries is kept. Numbers: the maximum (a
    frequency or a score, where the rows disagree at most by rounding). Anything else: any value.
    """
    if duckdb_type.upper() == "VARCHAR":
        return f"string_agg(DISTINCT {column}, ';' ORDER BY {column}) AS {column}"
    if _is_number(duckdb_type):
        return f"max({column}) AS {column}"
    return f"any_value({column}) AS {column}"


def _by_alternative_expr(column: str, duckdb_type: str) -> str:
    """One Ensembl column for a record with several alternatives.

    Text: each alternative's value in the order of `alt`, joined with `|` as `alt` is, empty where the list says nothing
    about it; null when it says nothing about any. A number has no such form in a number column, and one figure would be
    read as every alternative's, so the column is null and the figures stand in `NUMBERS_BY_ALTERNATIVE`.
    """
    if duckdb_type.upper() == "VARCHAR":
        return (f"CASE WHEN count(p.{column}) > 0 THEN string_agg(coalesce(p.{column}, ''), '|' ORDER BY w.{ALLELE}) END "
                f"AS {column}")
    return f"CAST(NULL AS {duckdb_type}) AS {column}"


def _numbers_by_alternative_expr(types: dict[str, str]) -> str:
    """Every number column of a record with several alternatives, in one text (`NUMBERS_BY_ALTERNATIVE`)."""
    figures = [
        f"CASE WHEN count(p.{c}) > 0 THEN '{c}:' || string_agg(coalesce(p.{c}::VARCHAR, ''), '|' ORDER BY w.{ALLELE}) END"
        for c, duckdb_type in types.items() if _is_number(duckdb_type)
    ]
    return f"nullif(concat_ws('/', {', '.join(figures or ['NULL'])}), '') AS {NUMBERS_BY_ALTERNATIVE}"


def _chrom_of_parquet(path: Path) -> str:
    """`homo_sapiens-chr1.parquet` -> `1`: the chromosome part after the last hyphen, `chr` stripped."""
    return path.stem.lower().rsplit("-", 1)[-1].replace("chr", "")


def _require_ensembl_analysable(vcf_path: Path, config: AnnotationConfig, normalized_parquet: Optional[Path]):
    """The build of a sample the Ensembl step may read; raises, before the cache is opened, for one it may not."""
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
    return parquet_build


def annotate_vcf_with_ensembl(
    logger,
    vcf_path: Path,
    ensembl_cache: Path,
    config: AnnotationConfig,
    user_name: str,
    sample_name: Optional[str] = None,
    normalized_parquet: Optional[Path] = None,
) -> tuple[Path, dict]:
    """`annotate_vcf_with_duckdb` straight from the Ensembl cache folder, with no catalog made beforehand.

    Writes `<vcf stem>_annotated.parquet` unless the config names an output. There is one lookup, so the two jobs
    cannot answer differently.
    """
    _require_ensembl_analysable(vcf_path, config, normalized_parquet)
    folder = get_user_output_dir() / user_name / (sample_name or "")
    output = Path(config.output_path) if config.output_path else folder / f"{vcf_path.stem}_annotated.parquet"
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent, prefix=".ensembl_catalog_") as folder_of_catalog:
        catalog = Path(folder_of_catalog) / "ensembl_variations.duckdb"
        with duckdb.connect(str(catalog)) as con:
            con.execute("CREATE VIEW ensembl_variations AS SELECT * FROM read_parquet("
                        f"'{get_ensembl_parquet_dir(ensembl_cache) / '*.parquet'}', union_by_name = true)")
        return annotate_vcf_with_duckdb(
            logger, vcf_path, catalog, config.model_copy(update={"output_path": str(output)}), user_name, sample_name,
            normalized_parquet=normalized_parquet, ensembl_cache=ensembl_cache,
        )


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
        chrom_col = "chrom"

        parquet_build = _require_ensembl_analysable(vcf_path, config, normalized_parquet)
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
        
        core_types = {row[0]: row[1] for row in con.execute(f"DESCRIBE {view_name}").fetchall()}

        # Each column group joins the core's row on (chrom, row_idx), read straight from its attested
        # files for the sample's chromosomes (enricher RM437); the catalog's view stays the core's.
        # The DuckDB catalog lives in the lane's directory (`ensembl_duckdb`), hence its parent.
        input_chroms_normalized = {c.lower().replace("chr", "") for c in input_chrom_values}
        group_dirs, groups_missing = (
            ensembl_group_dirs(ensembl_cache or duckdb_path.parent, config.ensembl_groups)
            if ENSEMBL_ROW_KEY in core_types else ({}, {"all": f"the core view has no {ENSEMBL_ROW_KEY}"})
        )
        for group, reason in groups_missing.items():
            logger.warning(f"Ensembl group '{group}' not joined: {reason}")
        group_files: dict[str, list[str]] = {}
        for group, group_dir in group_dirs.items():
            files = sorted(str(f) for f in group_dir.glob("*.parquet") if _chrom_of_parquet(f) in input_chroms_normalized)
            if files:
                group_files[group] = files
        compression = config.compression.upper()

        logger.info(f"Looking the sample's changes up in {view_name}...")
        # Step 1, the core: each alternative of each sample row with the core rows that are the same change (an allele
        # can carry several dbSNP ids, one core row each).
        core_extra = [c for c in core_types if c not in ("chrom", "start", "ref", "alt")]
        match_sample_to_core(con, vcf_parquet_for_duckdb, view_name, core_extra)

        # Step 2: one row per sample row (GitHub issue 40: 818 sites of one genome came out twice or more, once per
        # dbSNP id), with the groups joined, one chromosome at a time. Each group is first cut to the rows the sample
        # matched and kept as a temporary table, so DuckDB plans the joins from its real size. As one query it expected
        # 555 million rows where 4 million matched, and spilled 87 GB under an 8 GB cap (2026-12-16; ~96 GB, Slurm 6677247).
        sample_names = {
            row[0] for row in con.execute(f"DESCRIBE SELECT * FROM read_parquet('{vcf_parquet_for_duckdb}')").fetchall()
        }
        types: dict[str, str] = {}
        sources: list[str] = []

        def take(column: str, dtype: str, table: str) -> None:
            """Keep an Ensembl column, as `<name>_ensembl` where the sample has one of that name."""
            name = f"{column}_ensembl" if column in sample_names else column
            types[name] = dtype
            sources.append(f"{table}.{column} AS {name}")

        for column in core_extra:
            if column != ENSEMBL_ROW_KEY:
                take(column, core_types[column], "m")
        taken = set(core_extra)
        for index, files in enumerate(group_files.values()):
            for column, dtype, *_ in con.execute(f"DESCRIBE SELECT * FROM read_parquet('{files[0]}')").fetchall():
                if column not in ("chrom", ENSEMBL_ROW_KEY) and column not in taken:
                    taken.add(column)
                    take(column, dtype, f"g{index}")
        joins = "".join(
            f" LEFT JOIN g{index} ON g{index}.{ENSEMBL_ROW_KEY} = m.{ENSEMBL_ROW_KEY}" for index in range(len(group_files))
        )
        values = "".join(f", {source}" for source in sources)
        merged = "".join(f", {_merge_expr(c, t)}" for c, t in types.items())
        by_alternative = "".join(f", {_by_alternative_expr(c, t)}" for c, t in types.items())

        # A contig no group has a file for goes with the others of its kind, in one last pass.
        file_of = [{_chrom_of_parquet(Path(f)): f for f in files} for files in group_files.values()]
        contigs = [row[0] for row in con.execute(
            f"SELECT DISTINCT chrom FROM read_parquet('{vcf_parquet_for_duckdb}') ORDER BY chrom").fetchall()]
        covered = [c for c in contigs if any(str(c).lower().replace("chr", "") in files for files in file_of)]
        passes = [[c] for c in covered] + [[c for c in contigs if c not in covered]]
        parts: list[Path] = []
        for number, chroms in enumerate([chroms for chroms in passes if chroms] or [[]]):
            here = "chrom IN (SELECT unnest(?::VARCHAR[]))"
            con.execute(f"CREATE OR REPLACE TEMP TABLE m AS SELECT * FROM matched WHERE {here}", [chroms])
            for index, files in enumerate(file_of):
                mine = files.get(str(chroms[0]).lower().replace("chr", "")) if chroms else None
                source, rows = (mine, "") if mine else (next(iter(files.values())), " LIMIT 0")
                con.execute(
                    f"CREATE OR REPLACE TEMP TABLE g{index} AS SELECT * FROM read_parquet('{source}') "
                    f"SEMI JOIN (SELECT DISTINCT {ENSEMBL_ROW_KEY} FROM m) USING ({ENSEMBL_ROW_KEY}){rows}"
                )
            part = final_output_path.with_name(f"{final_output_path.stem}.{number}.tmp.parquet")
            parts.append(part)
            # Most sample rows are one alternative that is one core row (`whole`). Where one alternative is several core
            # rows (784 of 4,657,289 on a whole genome), the values are merged per column (`_merge_expr`). Where the
            # record has several alternatives, each one's values stand in the order of `alt` (`_by_alternative_expr`).
            con.execute(f"""
                CREATE OR REPLACE TEMP TABLE answers AS
                WITH counted AS (SELECT {SAMPLE_ROW}, count(*) AS n FROM m GROUP BY {SAMPLE_ROW}),
                j AS (SELECT m.{SAMPLE_ROW}, m.{ALLELE}, m.{SEQUENCES}, counted.n AS _n{values}
                      FROM m JOIN counted USING ({SAMPLE_ROW}){joins}),
                whole AS (SELECT * EXCLUDE ({ALLELE}, {SEQUENCES}, _n) FROM j WHERE _n = 1 AND {SEQUENCES} = 1),
                per_alternative AS (
                    SELECT {SAMPLE_ROW}, {ALLELE}, any_value({SEQUENCES}) AS {SEQUENCES}{merged}
                    FROM j WHERE _n > 1 OR {SEQUENCES} > 1 GROUP BY {SAMPLE_ROW}, {ALLELE}
                ),
                listed_twice AS (
                    SELECT * EXCLUDE ({ALLELE}, {SEQUENCES}) FROM per_alternative WHERE {SEQUENCES} = 1
                ),
                several AS (
                    SELECT w.{SAMPLE_ROW}{by_alternative}, {_numbers_by_alternative_expr(types)}
                    FROM wanted w LEFT JOIN per_alternative p USING ({SAMPLE_ROW}, {ALLELE})
                    WHERE w.{SAMPLE_ROW} IN (SELECT {SAMPLE_ROW} FROM per_alternative WHERE {SEQUENCES} > 1)
                    GROUP BY w.{SAMPLE_ROW}
                )
                SELECT * FROM several UNION ALL BY NAME SELECT * FROM whole UNION ALL BY NAME SELECT * FROM listed_twice
            """)
            con.execute(f"""
                COPY (
                    SELECT v.* RENAME (file_row_number AS {SAMPLE_ROW}), a.* EXCLUDE ({SAMPLE_ROW})
                    FROM read_parquet('{vcf_parquet_for_duckdb}', file_row_number = true) v
                    LEFT JOIN answers a ON v.file_row_number = a.{SAMPLE_ROW}
                    WHERE v.{here}
                ) TO '{part}' (FORMAT PARQUET, COMPRESSION '{compression}')
            """, [chroms])
        for table in ["wanted", "matched", "m", "answers", *(f"g{index}" for index in range(len(file_of)))]:
            con.execute(f"DROP TABLE IF EXISTS {table}")
        part_list = ", ".join(f"'{part}'" for part in parts)
        con.execute(f"""
            COPY (SELECT * EXCLUDE ({SAMPLE_ROW}) FROM read_parquet([{part_list}]) ORDER BY {SAMPLE_ROW})
            TO '{final_output_path}' (FORMAT PARQUET, COMPRESSION '{compression}')
        """)
        for part in parts:
            part.unlink()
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

