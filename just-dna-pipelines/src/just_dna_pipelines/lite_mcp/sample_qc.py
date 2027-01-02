"""A sample's sequencing quality, what a geneticist reads before trusting a result (Anton, 2026-12-22: "if it did
normalization it should also provide technical info on sample: depth, number of variants and so on. Imagine what
geneticists might need"; the fields are report-ui-builder's list, 653741199).

Everything comes from what normalization already wrote: the normalized parquet (calls, genotypes, FORMAT/DP and GQ),
the facet record beside it (build, lift), its ``user_vcf_normalized`` materialization (records before and after the
quality filter, what it kept with no depth or QUAL stated) and the cached ancestry inference. Computed once per
normalized file and cached as ``sample_qc.json`` beside it, keyed on the file's size and mtime and `QC_VERSION`, the way
``sample_ancestry.json`` is. A field the file does not state is null, never zero.

A row is not always a variant: a genotyping-chip export (and a VCF that writes its reference calls as records)
holds rows whose genotype is the reference's, with no alternate allele. They are counted as `reference_calls`,
never among the variants, and a chip's scope is ``chip``: it tested a fixed list of positions, which is neither a
whole genome nor a targeted sequencing run.
"""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any, Literal, Optional

import polars as pl
from dagster import AssetKey, AssetRecordsFilter, DagsterInstance
from pydantic import BaseModel, Field

from just_dna_pipelines.annotation.annotation_runner import ensure_dagster_home
from just_dna_pipelines.annotation.configs import HfModuleAnnotationConfig
from just_dna_pipelines.annotation.module_prs import NORMALIZED_PARQUET_NAME
from just_dna_pipelines.annotation.restoration import CHIP_REFUSAL, VCF_FACET_NAME, detect_callset_scope
from just_dna_pipelines.annotation.sample_sex import read_sex
from just_dna_pipelines.input_formats import INPUT_FORMAT_KEY, InputKind, input_kind_of_record
from just_dna_pipelines.sample_ancestry import SAMPLE_ANCESTRY_FILENAME
from just_dna_pipelines.species import HUMAN_ID, SPECIES_BY_ID

QC_FILENAME = "sample_qc.json"
#: Raise when the same normalized file would now give other numbers. 2: rows with no alternate allele (a chip's
#: reference genotypes, a VCF's reference records) are `reference_calls`, no longer among `other_variants`.
#: 3 adds `callset_type`, just-vcf's reading of the file's kind. 4 adds the sex and the species the file shows.
#: 5 counts an X call written as one letter (a man's single X) in `chrx_het_share`.
QC_VERSION = 5
#: `callset_scope` of a genotyping-chip export, beside the restoration gate's own `wgs` and `targeted`.
CHIP_SCOPE = "chip"
#: The flank the restoration gate reads the callset scope with, so the two never disagree.
FLANK_BP: int = HfModuleAnnotationConfig.model_fields["restoration_max_flank_bp"].default
PRIMARY_CONTIGS = tuple([str(i) for i in range(1, 23)] + ["X", "Y", "MT"])
#: A biallelic SNV's REF and ALT read as one string, for Ti/Tv.
TRANSITIONS = ("AG", "GA", "CT", "TC")

_LOCKS: dict[str, threading.Lock] = {}
_LOCKS_GUARD = threading.Lock()


class Spread(BaseModel):
    """A per-call value's distribution over the passing calls that state it."""

    median: Optional[float] = None
    p10: Optional[float] = None
    p90: Optional[float] = None
    stated: int = Field(0, description="Calls that state the value")


class SampleQc(BaseModel):
    sample_id: str
    status: Literal["ready", "not_normalized"]
    # The file
    build: Optional[str] = Field(None, description="The build the positions are on, as just-vcf labelled it")
    lifted_from: Optional[str] = Field(None, description="The build the file was lifted from, when it was")
    input_format: Optional[str] = Field(None, description="What the file is (an id of GET /api/samples/formats)")
    input_kind: Optional[InputKind] = Field(None, description="sequencing, or chip (a genotyping chip)")
    chip: Optional[dict[str, Any]] = Field(None, description="For a chip export: the chip, the build it states, "
                                           "rows in the file, no-calls, indel codes and rows left unread, probes "
                                           "merged or set aside, reference and other genotypes kept")
    ancestry: Optional[str] = Field(None, description="Inferred superpopulation, when inferred for this file")
    ancestry_confidence: Optional[float] = None
    # What the file itself shows, for a sample whose details do not say; never written into them
    sex: Optional[str] = Field(None, description="Male or Female, read from the copies of chromosome X; null when the file "
                               "does not settle it")
    sex_basis: str = ""
    species: Optional[str] = Field(None, description="The scientific name of the species whose reference the file is on; "
                                   "null when the file does not name its reference")
    # Records, from normalization's own record
    records_in_vcf: Optional[int] = Field(None, description="Records before the quality filter")
    records_passing: Optional[int] = Field(None, description="Records the quality filter kept")
    records_dropped: Optional[int] = None
    normalization_version: Optional[int] = Field(None, description="The code version that wrote the parquet")
    kept_depth_unstated: Optional[int] = Field(None, description="Kept with no depth stated (judged by FILTER)")
    kept_qual_unstated: Optional[int] = Field(None, description="Kept with no QUAL stated (judged by FILTER)")
    # Calls, from the normalized parquet
    calls: int = 0
    reference_calls: int = Field(0, description="Rows with no alternate allele: the reference genotype, read "
                                 "(a chip's most common row); not counted among the variants below")
    snvs: int = 0
    indels: int = 0
    other_variants: int = Field(0, description="Symbolic or mixed-length alleles")
    multiallelic_sites: int = 0
    heterozygous: int = 0
    homozygous_alt: int = 0
    het_hom_ratio: Optional[float] = None
    ti_tv: Optional[float] = Field(None, description="Transitions over transversions among biallelic SNVs")
    phased_share: Optional[float] = Field(None, description="Share of called genotypes written phased")
    depth: Spread = Field(default_factory=Spread, description="FORMAT/DP, the sample's depth")
    genotype_quality: Spread = Field(default_factory=Spread, description="FORMAT/GQ")
    # Scope
    callset_scope: Optional[str] = Field(None, description="wgs or targeted, the restoration gate's reading; "
                                         "chip for a genotyping-chip export")
    callset_scope_reason: str = ""
    callset_type: Optional[str] = Field(None, description="just-vcf's reading of the file: wgs, wes (an exome), "
                                        "panel, array or imputed; None when it fits no class or is not recorded")
    calls_per_chromosome: dict[str, int] = Field(default_factory=dict)
    chrx_het_share: Optional[float] = Field(None, description="Heterozygous share of chrX calls (a sex check)")
    chry_calls: int = 0
    mt_calls: int = 0


def _lock_for(path: Path) -> threading.Lock:
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(str(path), threading.Lock())


def _source_key(normalized: Path) -> dict[str, int]:
    stat = normalized.stat()
    return {"size": stat.st_size, "mtime_ns": stat.st_mtime_ns}


def _spread(lf: pl.LazyFrame, column: str) -> Spread:
    if column not in lf.collect_schema().names():
        return Spread()
    values = lf.select(pl.col(column).cast(pl.Float64)).drop_nulls()
    row = values.select(pl.len().alias("n"), pl.col(column).median().alias("median"),
                        pl.col(column).quantile(0.1).alias("p10"), pl.col(column).quantile(0.9).alias("p90")).collect()
    n = int(row["n"][0])
    return Spread(stated=n, **({k: row[k][0] for k in ("median", "p10", "p90")} if n else {}))


def _ratio(numerator: int, denominator: int) -> Optional[float]:
    return numerator / denominator if denominator else None


def normalization_record(partition_key: str) -> dict[str, Any]:
    ensure_dagster_home()
    with DagsterInstance.get() as instance:
        records = instance.fetch_materializations(
            records_filter=AssetRecordsFilter(asset_key=AssetKey("user_vcf_normalized"),
                                              asset_partitions=[partition_key]),
            limit=1,
        ).records
    mat = records[0].asset_materialization if records else None
    return {k: getattr(v, "value", v) for k, v in (mat.metadata if mat and mat.metadata else {}).items()}


def _cached_ancestry(folder: Path, key: dict[str, int]) -> tuple[Optional[str], Optional[float]]:
    path = folder / SAMPLE_ANCESTRY_FILENAME
    if not path.is_file():
        return None, None
    record = json.loads(path.read_text(encoding="utf-8"))
    if record.get("source") != key:
        return None, None
    return record.get("superpopulation"), record.get("confidence")


def species_shown(facet: dict[str, Any]) -> Optional[str]:
    """The species whose reference genome the file is on, by the assembly normalization recorded."""
    if facet.get("species") in SPECIES_BY_ID:
        return SPECIES_BY_ID[facet["species"]].scientific_name
    human = SPECIES_BY_ID[HUMAN_ID]
    return human.scientific_name if facet.get("assembly_label") in human.assemblies else None


def compute_qc(sample_id: str, folder: Path) -> SampleQc:
    """Read the sample's normalized parquet and normalization's records; nothing is cached here."""
    normalized = folder / NORMALIZED_PARQUET_NAME
    key = _source_key(normalized)
    lf = pl.scan_parquet(normalized)
    gt = pl.col("GT").fill_null("").str.replace_all(r"\|", "/")
    first, second = gt.str.split("/").list.get(0, null_on_oob=True), gt.str.split("/").list.get(1, null_on_oob=True)
    called = first.is_in(["", "."]).not_() & second.is_not_null() & second.is_in(["", "."]).not_()
    alts = pl.col("alt").fill_null("").str.split("|")
    no_alt = pl.col("alt").fill_null("") == ""
    is_symbolic = pl.col("alt").fill_null("").str.contains("<", literal=True) | no_alt
    ref_len = pl.col("ref").fill_null("").str.len_chars()
    all_one = alts.list.eval(pl.element().str.len_chars() == 1).list.all()
    frame = (lf.select(
        pl.col("chrom"),
        pl.col("start"),
        pl.col("ref"),
        alts.alias("alts"),
        is_symbolic.alias("symbolic"),
        no_alt.alias("no_alt"),
        (ref_len == 1).alias("ref_one"),
        all_one.alias("alt_one"),
        (alts.list.len() > 1).alias("multi"),
        called.alias("called"),
        # A caller may write a man's single X as one letter ("1"): a call, of one version.
        (called | (first.is_in(["", "."]).not_() & second.is_null())).alias("read"),
        (called & (first != second)).alias("het"),
        (called & (first == second) & (first != "0")).alias("hom_alt"),
        pl.col("GT").fill_null("").str.contains("|", literal=True).alias("phased"),
    ))
    snv = ~pl.col("symbolic") & pl.col("ref_one") & pl.col("alt_one")
    indel = ~pl.col("symbolic") & ~snv
    tally = frame.select(
        pl.len().alias("calls"),
        snv.sum().alias("snvs"),
        indel.sum().alias("indels"),
        (pl.col("symbolic") & ~pl.col("no_alt")).sum().alias("other"),
        pl.col("no_alt").sum().alias("reference"),
        pl.col("multi").sum().alias("multi"),
        pl.col("het").sum().alias("het"),
        pl.col("hom_alt").sum().alias("hom_alt"),
        pl.col("called").sum().alias("called"),
        (pl.col("phased") & pl.col("called")).sum().alias("phased"),
        (snv & ~pl.col("multi") & pl.concat_str(pl.col("ref"), pl.col("alts").list.first()).is_in(
            TRANSITIONS)).sum().alias("ti"),
        (snv & ~pl.col("multi") & ~pl.concat_str(pl.col("ref"), pl.col("alts").list.first()).is_in(
            TRANSITIONS)).sum().alias("tv"),
    ).collect().row(0, named=True)
    per_chrom = (frame.group_by("chrom").agg(pl.len().alias("n"), pl.col("het").sum().alias("het"),
                                             pl.col("read").sum().alias("read"))
                 .sort("chrom").collect())
    counts = {r["chrom"]: int(r["n"]) for r in per_chrom.iter_rows(named=True)}
    x = next((r for r in per_chrom.iter_rows(named=True) if r["chrom"] == "X"), None)
    facet_path = folder / VCF_FACET_NAME
    facet = json.loads(facet_path.read_text(encoding="utf-8")) if facet_path.is_file() else {}
    input_kind = input_kind_of_record(facet)
    if input_kind == "chip":
        # A chip is no callset to measure for breadth: it tested its own list of positions and nothing else.
        scope, reason = CHIP_SCOPE, CHIP_REFUSAL
    else:
        scope, reason = detect_callset_scope(lf.select("chrom", "start").collect(), FLANK_BP)
    record = normalization_record(sample_id)
    ancestry, confidence = _cached_ancestry(folder, key)
    sex = read_sex(normalized, facet)
    before, after = record.get("rows_before_filter"), record.get("rows_after_filter", record.get("row_count"))
    return SampleQc(
        sample_id=sample_id, status="ready",
        build=facet.get("assembly_label"), lifted_from=facet.get("lifted_from") or record.get("lifted_from") or None,
        input_format=facet.get(INPUT_FORMAT_KEY), input_kind=input_kind, chip=facet.get("chip"),
        ancestry=ancestry, ancestry_confidence=confidence,
        sex=sex.sex, sex_basis=sex.basis, species=species_shown(facet),
        records_in_vcf=before, records_passing=after,
        records_dropped=record.get("rows_removed"), normalization_version=record.get("normalization_version"),
        kept_depth_unstated=record.get("kept_depth_unstated"), kept_qual_unstated=record.get("kept_qual_unstated"),
        calls=tally["calls"], reference_calls=tally["reference"],
        snvs=tally["snvs"], indels=tally["indels"], other_variants=tally["other"],
        multiallelic_sites=tally["multi"], heterozygous=tally["het"], homozygous_alt=tally["hom_alt"],
        het_hom_ratio=_ratio(tally["het"], tally["hom_alt"]), ti_tv=_ratio(tally["ti"], tally["tv"]),
        phased_share=_ratio(tally["phased"], tally["called"]),
        depth=_spread(lf, "DP"), genotype_quality=_spread(lf, "GQ"),
        callset_scope=str(scope), callset_scope_reason=reason,
        callset_type=facet.get("callset_type"),
        calls_per_chromosome={c: counts[c] for c in PRIMARY_CONTIGS if c in counts},
        chrx_het_share=_ratio(int(x["het"]), int(x["read"])) if x else None,
        chry_calls=counts.get("Y", 0), mt_calls=counts.get("MT", 0),
    )


def sample_qc(sample_id: str, folder: Path) -> SampleQc:
    """The sample's QC, from its cache when the normalized file is unchanged, else computed and cached."""
    normalized = folder / NORMALIZED_PARQUET_NAME
    if not normalized.exists():
        return SampleQc(sample_id=sample_id, status="not_normalized")
    with _lock_for(normalized):
        key = {"version": QC_VERSION, "source": _source_key(normalized)}
        cache = folder / QC_FILENAME
        if cache.is_file():
            stored = json.loads(cache.read_text(encoding="utf-8"))
            if stored.get("key") == key:
                return SampleQc.model_validate(stored["qc"])
        qc = compute_qc(sample_id, folder)
        tmp = cache.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps({"key": key, "qc": qc.model_dump()}, indent=1), encoding="utf-8")
        tmp.replace(cache)
        return qc
