"""One person's genotype at positions their own run left without a row, for a comparison of several people.

A comparison is an outer join over positions (Anton, 2026-12-22: "if at least one person has it than you show outer
join in table for two and for the second person we have inferred value"). Where one person's module row stands at a
position and another person has none, this reads the other person's own file there:

* a passing call at the position is their genotype, read directly, whatever it is (the module may simply have no
  entry for it);
* a record with an empty or half-empty genotype (`./.`, `./1`) and no other is no reading, `no_reading`;
* no record there, on a callset where an absence may be read as the reference (restoration's own gates:
  `restoration.restorable_sites`, so the mask, the quality-filtered sites and the flank are the engine's), is the
  reference genotype, inferred. The module's row is not needed for that: ClinVar panels author no reference rows, and
  restoration refuses a pathogenic one, so the reference allele comes from the position's own `ref`;
* anything else is no reading, with the reason in `restoration.COVERAGE_REASONS`' words.

A file may hold more than one passing record at a position (an SNV and an indel starting there). Only the records whose
`ref` is the module's are read; when those still give different genotypes the position is no reading,
`conflicting_calls`, never the first row's (astra's review, 2026-12-22: the answer followed the row order).

Nothing here writes a finding: the genotype is only what the file says or what restoration would infer.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import polars as pl
from just_dna_format.vrs import normalize_chrom

from just_dna_pipelines.annotation.configs import HfModuleAnnotationConfig
from just_dna_pipelines.annotation.hard_regions import IN_HARD_REGION, mark_hard_regions
from just_dna_pipelines.annotation.restoration import (
    FILTERED_OUT_SITES_NAME,
    VCF_FACET_NAME,
    RestorationContext,
    absence_refusal,
    chip_refusal,
    no_complete_genotype_expr,
    build_restoration_context,
    restorable_sites,
)

NORMALIZED_PARQUET_NAME = "user_vcf_normalized.parquet"
HAPLOID_CONTIGS = frozenset({"Y", "MT"})

Site = tuple[str, int]


@dataclass(frozen=True)
class SiteGenotype:
    """What one person's file says at one position: ``status`` is ``called``, ``inferred`` or ``none``."""

    status: str
    genotype_str: str = ""
    reason: str = ""
    #: The reference letters of the file's own record, where they are not the ones asked about: its genotype is then
    #: spelled against other letters, so T/T over GA (a letter deleted) is not T/T over G (two copies of a change).
    other_ref: str = ""
    #: The genotype was written over from ``other_ref`` into the letters asked about, so it compares by its letters.
    respelled: bool = False


def _with_module_contigs(lf: pl.LazyFrame) -> pl.LazyFrame:
    """Contigs spelled as a module spells them (`normalize_chrom`, mapped over the distinct ones, as the engine does)."""
    contigs = lf.select(pl.col("chrom").unique()).collect().get_column("chrom").to_list()
    mapping = {c: normalize_chrom(str(c)) for c in contigs if c is not None}
    return lf.with_columns(pl.col("chrom").replace(mapping))


def _called_genotype(alleles: Optional[list[str]], gt: Optional[str]) -> str:
    """The call's letters, unphased ones sorted as the report sorts a sample's genotype."""
    letters = [a for a in (alleles or []) if a is not None]
    if not letters:
        return ""
    phased = bool(gt) and "|" in str(gt)
    return "|".join(letters) if phased else "/".join(sorted(letters))


def _shortened(ref: str, letters: str, asked: str) -> str:
    """A genotype written over the longer ``ref``, in the shorter letters ``asked``, or "" where it cannot be: TA/TA
    over GA is T/T over G. Never the other way: a record over G does not say what the next letter is."""
    extra = ref[len(asked):] if asked and ref.startswith(asked) else ""
    sep = "|" if "|" in letters else "/"
    alleles = letters.split(sep)
    if not extra or not all(a.endswith(extra) and len(a) > len(extra) for a in alleles):
        return ""
    cut = [a[:-len(extra)] for a in alleles]
    return sep.join(cut if sep == "|" else sorted(cut))


def _read_at(records: list[tuple[str, str]], asked: str) -> SiteGenotype:
    """One answer from a file's records at a position: those over the letters asked about, else the others, named."""
    same = {letters for ref, letters in records if asked and ref == asked}
    if len(same) == 1:
        return SiteGenotype("called", same.pop())
    if same or len(set(records)) != 1:
        return SiteGenotype("none", reason="conflicting_calls")
    ref, letters = records[0]
    if not asked or not ref:
        return SiteGenotype("called", letters)
    short = _shortened(ref, letters, asked)
    return SiteGenotype("called", short or letters, other_ref=ref, respelled=bool(short))


def site_genotypes(sample_dir: Path, sites: dict[Site, str],
                   max_flank_bp: Optional[int] = None) -> dict[Site, SiteGenotype]:
    """Each of ``sites`` (``(chrom, start)`` to its reference allele) as ``sample_dir``'s own file has it.

    One restoration context is built per call (the sorted call set of a genome), so ask for every site a person needs
    at once. A sample without a normalized parquet has no reading anywhere.
    """
    if not sites:
        return {}
    parquet = sample_dir / NORMALIZED_PARQUET_NAME
    if not parquet.exists():
        return {s: SiteGenotype("none", reason="not_normalized") for s in sites}
    flank = (max_flank_bp if max_flank_bp is not None
             else HfModuleAnnotationConfig.model_fields["restoration_max_flank_bp"].default)
    vcf_lf = _with_module_contigs(pl.scan_parquet(parquet))
    wanted = pl.DataFrame({"chrom": [c for c, _ in sites], "start": [s for _, s in sites]},
                          schema={"chrom": pl.String, "start": pl.Int64})
    schema = vcf_lf.collect_schema()
    wanted_cast = wanted.with_columns(pl.col("start").cast(schema["start"]))
    calls = (vcf_lf.join(wanted_cast.lazy(), on=["chrom", "start"], how="semi")
             .select("chrom", "start", "ref", "genotype", "GT", no_complete_genotype_expr(schema).alias("incomplete")).collect())
    found: dict[Site, list[tuple[str, str]]] = {}
    incomplete: set[Site] = set()
    for chrom, start, ref, alleles, gt, half in calls.iter_rows():
        if half:
            incomplete.add((chrom, int(start)))  # `./.` or `./1`: a record, and no genotype to show
            continue
        letters = _called_genotype(alleles, gt)
        if letters:
            found.setdefault((chrom, int(start)), []).append((str(ref or ""), letters))
    out: dict[Site, SiteGenotype] = {}
    for site, records in found.items():
        out[site] = _read_at(records, sites.get(site) or "")
    out.update({s: SiteGenotype("none", reason="no_reading") for s in incomplete & sites.keys() if s not in out})
    absent = {s: ref for s, ref in sites.items() if s not in out}
    if not absent:
        return out
    filtered_path = parquet.with_name(FILTERED_OUT_SITES_NAME)
    filtered_lf = _with_module_contigs(pl.scan_parquet(filtered_path)) if filtered_path.exists() else None
    context = build_restoration_context(
        vcf_lf, flank, filtered_lf,
        "" if filtered_lf is not None else f"no {FILTERED_OUT_SITES_NAME} beside the normalized parquet",
        absence_refusal(parquet.with_name(VCF_FACET_NAME)),
        chip_refused=chip_refusal(parquet.with_name(VCF_FACET_NAME)))
    out.update(_absent_genotypes(absent, wanted_cast.schema["start"], context))
    return out


def _absent_genotypes(absent: dict[Site, str], start_type: pl.DataType,
                      context: RestorationContext) -> dict[Site, SiteGenotype]:
    """Sites the file emitted no passing call at: the reference, inferred, where restoration's gates allow it."""
    frame = pl.DataFrame({"chrom": [c for c, _ in absent], "start": [s for _, s in absent]},
                         schema={"chrom": pl.String, "start": pl.Int64}).with_columns(pl.col("start").cast(start_type))
    filtered = set()
    if context.filtered_out_sites is not None and context.filtered_out_sites.height:
        filtered = {(c, int(s)) for c, s in frame.join(context.filtered_out_sites.select("chrom", "start"),
                                                       on=["chrom", "start"], how="semi").iter_rows()}
    if not context.enabled and not context.chip_refused:
        # A record the quality filter dropped was read, whether or not anything is inferred for this file: the run's
        # own count (`restoration.site_coverage`) says so, and the comparison's cell said "gave no result here".
        return {s: SiteGenotype("none", reason="quality_filtered" if s in filtered else "restoration_off") for s in absent}
    if context.chip_refused:
        # A chip export: a position it set aside (probes that disagree) was read, any other was not tested.
        return {s: SiteGenotype("none", reason="quality_filtered" if s in filtered else "not_on_chip") for s in absent}
    restorable = {(c, int(s)) for c, s in
                  restorable_sites(frame.lazy(), context.called_sites, context).select("chrom", "start").collect().iter_rows()}
    hard = set()
    if context.hard_regions is not None:
        hard = {(c, int(s)) for c, s, inside in
                mark_hard_regions(frame.lazy(), context.hard_regions).select("chrom", "start", IN_HARD_REGION).collect().iter_rows()
                if inside}
    out: dict[Site, SiteGenotype] = {}
    for site, ref in absent.items():
        if site in filtered:
            out[site] = SiteGenotype("none", reason="quality_filtered")
        elif site in restorable and ref:
            copies = 1 if site[0] in HAPLOID_CONTIGS else 2
            out[site] = SiteGenotype("inferred", "/".join([ref] * copies))
        elif site in hard:
            out[site] = SiteGenotype("none", reason="hard_region")
        else:
            out[site] = SiteGenotype("none", reason="no_nearby_call")
    return out
