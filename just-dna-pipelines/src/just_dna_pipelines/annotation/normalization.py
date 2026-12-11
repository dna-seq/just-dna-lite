"""A VCF read, quality-filtered and written as the normalized parquet every annotation path reads.

`normalize_vcf` is the whole of `user_vcf_normalized`'s work, without Dagster, so tests and scripts run
the same code the asset runs. The file is read by just-vcf (`just_vcf.load`), which spills its rows under
`JUST_VCF_CACHE_DIR` (set to `<cache>/just-vcf` here when unset). Three files are written into the output
directory, each through a temp name replaced at the end:

- the normalized parquet (`NORMALIZED_PARQUET_NAME`), in the frame every consumer reads (below);
- `restoration.FILTERED_OUT_SITES_NAME`, the positions of the records the quality filter dropped
  (restoration must not read them as absent);
- `restoration.VCF_FACET_NAME`, what just-vcf says about the file (build, callset type, what an absent
  position means, the fields it dropped), which the engine reads before restoring anything.

The build is decided here and nowhere else (`build_action`), from just-vcf's facet: a GRCh38 file is read
as it is, a GRCh37 file is lifted to GRCh38 (`just_vcf.resolve_ref`, then `just_vcf.liftover` through
`LiftoverInputs`), and any other build is refused with its reason (`UnsupportedBuildError`). A file whose
build just-vcf cannot tell is read as GRCh38, as before just-vcf read it. A lifted sample's facet record
says so (`lifted_from`), and restoration stays off for it: a row the chain could not carry leaves a hole
that restoration would read as a reference call. The lift path does not run `just_vcf.normalize`, which
splits multi-allelic sites: the frame's `genotype` is the site's called alleles, and a split site reads
its `0` as REF where it is the other ALT (the fault `rejoin_split` undoes).

The frame: `chrom` canonical (`MT` for the mitochondrion, `chr` gone from the primary contigs), `start`
and `end` UInt32 and 1-based, `rsid` the IDs joined with `;`, `ref` as the file wrote it, `alt` the ALTs
joined with `|` (a gVCF's `<NON_REF>` is `<*>`), `qual` Float64, `filter` joined with `;` (`""` for
`.`), `GT` as the file wrote it (rebuilt from the call where VCF 4.4+ withholds it), `GQ`, `DP` (FORMAT
only), `PS`, `AD`, and `genotype`, the called alleles sorted.
"""
import json
import os
from pathlib import Path

import just_vcf
import polars as pl
from pydantic import BaseModel, Field

from just_dna_pipelines.annotation.resources import get_cache_dir
from just_dna_pipelines.annotation.restoration import (
    FILTERED_OUT_SITES_NAME,
    VCF_FACET_NAME,
)
from just_dna_pipelines.module_config import QualityFilters, build_quality_filter_expr

NORMALIZED_PARQUET_NAME = "user_vcf_normalized.parquet"

#: The build every annotation path reads: module coordinates, the Ensembl snapshot, the GIAB mask.
TARGET_BUILD = "GRCh38"

#: Builds `normalize_vcf` lifts to `TARGET_BUILD`, each with the UCSC chain that carries it there.
LIFTABLE_BUILDS: dict[str, str] = {"GRCh37": "hg19ToHg38.over.chain.gz"}


class UnsupportedBuildError(ValueError):
    """The file's build is neither `TARGET_BUILD` nor one `normalize_vcf` can lift to it."""


class LiftoverInputs(BaseModel):
    """What a lift reads: the UCSC chain file, and the just-vcf reference store holding both assemblies."""

    chain: Path
    reference: Path


def default_liftover_inputs() -> LiftoverInputs:
    """Where `uv run pipelines prepare-liftover` puts the lift's inputs: the chain under
    `<cache>/liftover/`, the store at just-vcf's `reference_dir()` (`<cache>/just-vcf/reference` unless
    `JUST_VCF_REFERENCE_DIR` names another)."""
    ensure_just_vcf_cache_dir()
    return LiftoverInputs(
        chain=get_cache_dir() / "liftover" / LIFTABLE_BUILDS["GRCh37"],
        reference=just_vcf.reference_dir(),
    )


def build_action(assembly_label: str | None) -> str:
    """`"read"` for a file read as it is, `"lift"` for one lifted to `TARGET_BUILD`; raises for the rest.

    An unknown label (just-vcf could not tell the build from the header) is read as `TARGET_BUILD`,
    as every file was before just-vcf read them; the facet record keeps the label null so it shows.
    """
    if assembly_label is None or assembly_label == TARGET_BUILD:
        return "read"
    if assembly_label in LIFTABLE_BUILDS:
        return "lift"
    raise UnsupportedBuildError(
        f"the file is on {assembly_label} (just-vcf, from its contig lengths), and only {TARGET_BUILD} "
        f"is annotated; {', '.join(sorted(LIFTABLE_BUILDS))} is lifted to it, {assembly_label} is not"
    )

# The facet fields kept beside the parquet. `absence_means` gates restoration (hf_logic); the rest is
# provenance for the run's metadata and the liftover that will read `assembly_label`.
_FACET_FIELDS = (
    "assembly_label",
    "assembly_label_basis",
    "callset_type",
    "absence_means",
    "caller",
    "caller_version",
    "vcf_version",
    "dropped_fields",
)


class NormalizationResult(BaseModel):
    """What `normalize_vcf` wrote and counted."""

    output_path: Path
    filtered_out_path: Path
    facet_path: Path
    row_count: int
    rows_before_filter: int | None = None
    filtered_out_sites: int = 0
    split_rows_flagged: int = 0
    split_rows_left_as_written: int = 0
    reference_blocks: int = 0
    lifted_from: str | None = None
    rows_lifted: int | None = None
    unlifted_reasons: dict[str, int] = Field(default_factory=dict)
    facet: dict = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)


def _gt_text() -> pl.Expr:
    """GT as the file wrote it, else rebuilt from the call (VCF 4.4+, and rows rejoined from a split).

    The separator is the second slot's phase; a haploid call has none. A missing allele is `.`.
    """
    alleles = pl.col("gt").list.eval(pl.element().cast(pl.String).fill_null("."))
    separator = (
        pl.when(pl.col("phased").list.get(1, null_on_oob=True).fill_null(False))
        .then(pl.lit("|"))
        .otherwise(pl.lit("/"))
    )
    return pl.coalesce(pl.col("source_gt"), alleles.list.join(separator))


def _frame(calls: pl.LazyFrame) -> pl.LazyFrame:
    """just-vcf's `calls` in the frame every consumer of the normalized parquet reads."""
    return calls.select(
        pl.col("chrom"),
        pl.col("pos").alias("start"),
        pl.col("end_pos").alias("end"),
        pl.col("ids").list.join(";").fill_null("").alias("rsid"),
        # A lifted row has no `source_ref` (just-vcf nulls it): its REF is the target's, read by the lift.
        pl.coalesce(pl.col("source_ref"), pl.col("ref")).alias("ref"),
        pl.col("alts").list.join("|").alias("alt"),
        pl.col("qual").cast(pl.Float64),
        pl.col("filters").list.join(";").fill_null("").alias("filter"),
        _gt_text().alias("GT"),
        pl.col("gq").cast(pl.Int32).alias("GQ"),
        pl.col("dp").cast(pl.Int32).alias("DP"),
        # One phase set per record: the phased slots share it (VCF's PS is per sample, not per slot).
        pl.col("phase_sets").list.drop_nulls().list.first().cast(pl.Int64, strict=False).alias("PS"),
        pl.col("ad").cast(pl.List(pl.Int32)).alias("AD"),
        pl.col("gt_alleles").list.drop_nulls().list.sort().alias("genotype"),
    )


def ensure_just_vcf_cache_dir() -> Path:
    """just-vcf's spill directory: `JUST_VCF_CACHE_DIR` when set, else `<cache>/just-vcf`, set for it."""
    configured = os.environ.get("JUST_VCF_CACHE_DIR")
    if configured:
        return Path(configured)
    path = get_cache_dir() / "just-vcf"
    os.environ["JUST_VCF_CACHE_DIR"] = str(path)
    return path


def normalize_vcf(
    vcf_path: Path,
    filters: QualityFilters,
    output_dir: Path,
    run_tag: str,
    compression: str = "zstd",
    liftover: LiftoverInputs | None = None,
) -> NormalizationResult:
    """Read `vcf_path`, filter it by `filters`, and write the normalized parquet into `output_dir`.

    A file written one row per ALT (`bcftools norm -m-`) is rejoined into its sites first
    (`just_vcf.rejoin_split`): in a split row a `0` can mean another ALT, so its genotype is read only
    from the site. `run_tag` names the temp files (two runs of one sample can overlap, and a shared temp
    name made one read the other's half-written file). The last replace wins. A GRCh37 file is lifted
    through `liftover`, and refused without it (`build_action`).
    """
    ensure_just_vcf_cache_dir()
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / NORMALIZED_PARQUET_NAME

    loaded = just_vcf.load(vcf_path)
    flagged = loaded.calls.filter(pl.col("split_signal").is_not_null()).select(pl.len()).collect().item()
    left_as_written = 0
    if flagged:
        loaded = just_vcf.rejoin_split(loaded)
        left_as_written = (
            loaded.calls.filter(pl.col("split_signal").is_not_null()).select(pl.len()).collect().item()
        )
    source_label = loaded.facets.select("assembly_label").collect().item()
    lift: dict | None = None
    if build_action(source_label) == "lift":
        loaded, lift = _lift(loaded, source_label, liftover)
    facet_row = loaded.facets.select(_FACET_FIELDS).collect().row(0, named=True)
    facet = {k: (v if not isinstance(v, (list, tuple)) else list(v)) for k, v in facet_row.items()}
    blocks = loaded.blocks.select(pl.len()).collect().item()
    if lift is not None:
        facet["lifted_from"] = source_label
        facet["liftover"] = lift

    lf = _frame(loaded.calls)
    rows_before_filter: int | None = None
    filter_expr = build_quality_filter_expr(filters, lf.collect_schema().names())
    # `filter` keeps only rows where the expression is true, so a null verdict is a drop too.
    filtered_out_lf = (
        lf.filter(~filter_expr.fill_null(False)) if filter_expr is not None else lf.head(0)
    ).select("chrom", "start").unique().sort(["chrom", "start"])
    if filter_expr is not None:
        rows_before_filter = lf.select(pl.len()).collect().item()
        lf = lf.filter(filter_expr)

    temp_output_path = output_path.with_name(f"{output_path.stem}.{run_tag}.tmp{output_path.suffix}")
    lf.sink_parquet(str(temp_output_path), compression=compression)
    row_count = pl.scan_parquet(str(temp_output_path)).select(pl.len()).collect().item()

    filtered_out_path = output_dir / FILTERED_OUT_SITES_NAME
    filtered_out_temp = filtered_out_path.with_name(
        f"{filtered_out_path.stem}.{run_tag}.tmp{filtered_out_path.suffix}"
    )
    filtered_out_lf.sink_parquet(str(filtered_out_temp), compression=compression)
    filtered_out_count = pl.scan_parquet(str(filtered_out_temp)).select(pl.len()).collect().item()

    facet_path = output_dir / VCF_FACET_NAME
    facet_temp = facet_path.with_name(f"{facet_path.stem}.{run_tag}.tmp{facet_path.suffix}")
    facet_record = {**facet, "reference_blocks": blocks, "just_vcf_schema": loaded.schema_version}
    facet_temp.write_text(json.dumps(facet_record, indent=1, default=str), encoding="utf-8")

    # The sidecars are replaced right before the parquet, so a sample that never had them gets none
    # until its parquet is complete; a missing sidecar turns restoration off (hf_logic), never on.
    filtered_out_temp.replace(filtered_out_path)
    facet_temp.replace(facet_path)
    temp_output_path.replace(output_path)

    return NormalizationResult(
        output_path=output_path,
        filtered_out_path=filtered_out_path,
        facet_path=facet_path,
        row_count=row_count,
        rows_before_filter=rows_before_filter,
        filtered_out_sites=filtered_out_count,
        split_rows_flagged=flagged,
        split_rows_left_as_written=left_as_written,
        reference_blocks=blocks,
        lifted_from=source_label if lift is not None else None,
        rows_lifted=lift["rows_lifted"] if lift is not None else None,
        unlifted_reasons=lift["unlifted_reasons"] if lift is not None else {},
        facet=facet_record,
        warnings=list(loaded.warnings),
    )


def _lift(loaded: "just_vcf.Loaded", source_label: str, inputs: LiftoverInputs | None) -> tuple["just_vcf.Loaded", dict]:
    """`loaded` lifted to `TARGET_BUILD`, and what the lift did, for the facet record.

    REF is read from the source assembly first (`resolve_ref`), as the lift requires; a row whose REF
    disagrees with it is left behind (`source_ref_mismatch`), never lifted on the file's word.
    """
    if inputs is None or not inputs.chain.exists() or not inputs.reference.exists():
        missing = "no liftover inputs were given" if inputs is None else (
            f"the chain ({inputs.chain}) or the reference store ({inputs.reference}) is missing"
        )
        raise UnsupportedBuildError(
            f"the file is on {source_label} and must be lifted to {TARGET_BUILD}, but {missing}; "
            "run `uv run pipelines prepare-liftover` first"
        )
    store = just_vcf.ReferenceStore.open(inputs.reference)
    chain = just_vcf.read_chain(inputs.chain)
    resolved = just_vcf.resolve_ref(loaded, store)
    lifted = just_vcf.liftover(resolved, chain, store)
    target_label = lifted.loaded.facets.select("assembly_label").collect().item()
    if target_label != TARGET_BUILD:
        raise UnsupportedBuildError(
            f"the lift from {source_label} landed on {target_label!r}, not {TARGET_BUILD}: the reference "
            f"store's target collection is not {TARGET_BUILD}"
        )
    rows_in = loaded.calls.select(pl.len()).collect().item()
    rows_lifted = lifted.loaded.calls.select(pl.len()).collect().item()
    record = {
        "chain": chain.name,
        "chain_sha256": chain.sha256,
        "rows_in": rows_in,
        "rows_lifted": rows_lifted,
        "unlifted_reasons": dict(lifted.reasons),
    }
    return lifted.loaded, record
