"""Call a compound phenotype from a VCF by reading several sites together.

A phenotype like APOE ε-status or an HFE compound-het finding is not a per-position match: it is a
function of the alleles a sample carries across a small set of *defining* sites, read as a pair of
named haplotypes (a diplotype). The per-position weights engine cannot express that, so a module
authored with ``haplotypes`` + ``diplotypes`` (format 0.7) lands in ``skipped_modules`` there. This
module is the second engine path that handles it.

Scope of this version:

* **Two combiners, both the format's own.** Enumerative (``diplotypes``: each row an allele pair with
  a known phenotype) and score-and-bin (``allele_function.activity_value`` summed over the pair, then
  binned by ``activity_phenotype``). There is no rule language in the module and no evaluator here.
* **Phase is read where the callset states it.** Two sites are read as phased together only when both
  genotypes use ``|`` *and* carry the same non-null ``PS``; everything else is unphased, and an
  unphased double-het that two diplotypes both explain is ``ambiguous`` with ``phase_would_decide``
  set, never resolved by a guess.
* **Diploid.** A site's expected genotype is compared as a two-allele set, and a restored site is
  ``[ref, ref]``. A haploid contig (chrY/chrM, or the hemizygous X of a male G6PD call) therefore
  reads as ``no_match`` rather than a haploid call — out of scope, tracked in PHENOTYPE_CALLS.md.

The result is one :class:`PhenotypeCall` per (module, gene), written to
``{module}_phenotypes.parquet`` and rendered in its own report section. A call is **never** a silent
default: a callset that cannot establish anything is ``not_assessable``, a genotype no diplotype
explains is ``no_match``, and an unobserved site is restored to hom-ref only under the same gates the
weights engine uses (:func:`restoration.restorable_sites`), tri-state on the row.
"""

from __future__ import annotations

import math
import re
import struct
from itertools import combinations_with_replacement, product
from pathlib import Path
from typing import Iterable, Literal, Optional

import polars as pl
from eliot import log_message, start_action
from just_dna_format.alleles import parse_symbolic_allele
from just_dna_format.pgx import ALLOWED_SEP
from pydantic import BaseModel

from just_dna_pipelines.annotation.action_steps import calls_for_step
from just_dna_pipelines.annotation.hf_modules import (
    ModuleInfo,
    ModuleTable,
    scan_module_table,
)
from just_dna_pipelines.annotation.hard_regions import fraction_in_hard_regions
from just_dna_pipelines.annotation.indel_spelling import (
    INDEL_WINDOW_BP,
    either_letters,
    is_indel_site,
    is_structural_allele,
    split_alt,
    translate,
    window_candidates,
    window_verdict,
)
from just_dna_pipelines.annotation.restoration import (
    DROPPED_CALL_COLUMNS,
    FLANK_COLUMN,
    RestorationContext,
    _absent_sites,
    _callability_gate,
    restorable_sites,
)

# A `HaplotypeRow.allele` is "bases, or a symbolic/structural allele" (just_dna_format.pgx) — there is
# no separate sv_type/copy_number column on the haplotypes table (those live on allele_function). A
# structural allele is therefore one whose spelling is not plain bases: a symbolic `<DEL>`/`<CN0>`, or
# anything outside the nucleotide alphabet. An SNV VCF cannot confirm it, so a diplotype that needs it
# is reported `not_assessable` rather than `no_match` — the sample may carry it, we just cannot see it.
# v1 has no fixture carrying a structural allele (APOE/HFE are all SNVs); this is the honest gate for
# when one arrives (RhD, a CYP2C19 SV allele). The test is `indel_spelling.is_structural_allele`.


# A haplotype may carry "either of these letters" at a position: CPIC's allele definition tables mark it with an
# ambiguity letter (CYP2C19 *2 is `R`, A or G, at rs3758581; SLCO1B1 *45 is `Y` at rs4149056). Such a position
# constrains the copy to that set and never names the haplotype. Left out of a definition, it was read as "must
# be the reference letter", which refuses a *2 carrier who is G/G there; writing G instead would refuse a carrier
# with A (found 2026-12-24).
#
# The format refuses an ambiguity letter in `allele`, so a module writes "either" as two lines for one haplotype
# and position, and the loader folds them into the caller's own spelling, `[AG]`: the letters, sorted, in
# brackets. A bare IUPAC letter in a module's table is NOT read as either: `D` is how some sources spell a
# deletion, and reading it as "A, G or T" would match any call (the independent review, 2026-12-24).
# The spelling is read by `indel_spelling.either_letters`.
#
# Format 0.14 gives the same fact a table of its own, `haplotype_open_positions` (RM669): one row per haplotype
# and position, its `allowed` column the plain letters that fit. A module that takes the table drops the lines
# from `haplotypes`, so a loader that skips the table reads the reference letter there again (RM694).
# `_apply_open_positions` writes each row into the same `[AG]` spelling, so both forms are one behaviour.


def either_allele(letters: Iterable[str]) -> str:
    """The caller's spelling of "any of these letters"."""
    return "[" + "".join(sorted(set(letters))) + "]"


def _with_alternative(held: Optional[str], allele: str, module: str, haplotype: str, key: str,
                      single_base_site: bool = True) -> str:
    """A haplotype's allele at a site once another line for the same haplotype and site is read.

    "Either T or C" is two lines, `*45, rs4149056, T` and `*45, rs4149056, C` (just-dna-curation, 2026-12-24).
    They are alternatives, never two requirements: single letters fold into an either-allele of their union.
    Only where every line at the site has the same one-base ``ref`` (``single_base_site``): an `A>G` and a
    deletion `AT>A` on one anchor spell `G` and `A` too, and are two events, not a choice of letters. Anything
    else keeps the first line and is logged, never silently merged.
    """
    if held is None or held == allele:
        return allele
    parts = [either_letters(a) or (frozenset(a.upper()) if len(a) == 1 and a.upper() in "ACGT" else None)
             for a in (held, allele)]
    if single_base_site and parts[0] is not None and parts[1] is not None:
        return either_allele(parts[0] | parts[1])
    log_message(message_type="phenotype_caller", step="haplotype_alternatives_not_read", module=module,
                haplotype=haplotype, site=key, kept=held, ignored=allele)
    return held


class OpenPositionConflict(ValueError):
    """A module states one haplotype's position twice, and the two statements name different letters."""


def _folded(text: Optional[str]) -> str:
    """A haplotype or gene name with case and spacing set aside, as the compiler keys the open table's rows."""
    return "".join((text or "").split()).casefold()


def _apply_open_positions(module: str, gene: str, open_rows: Iterable[dict],
                          haplotype_alleles: dict[str, dict[str, str]], site_meta: dict[str, dict]) -> list[str]:
    """Write a gene's rows of `haplotype_open_positions` (format 0.14) into its definition, in place.

    A row says the haplotype may carry any letter of ``allowed`` at the position: the either-allele the two-line
    form folds into, so everything downstream (`_fits_letter`, `_markers_seen`, the report's positions table)
    reads one spelling. The position is the row's coordinate, else the gene's site with the row's rsID. A
    position no line of `haplotypes` names is left out: no haplotype is told apart there, so it constrains
    nothing. Made a site, every other haplotype would have to show the reference letter at it, and a carrier
    with another letter there fitted no pair (the independent review, 2026-12-25).

    A haplotype that states the same position both ways is read once when the letters agree, and raises
    `OpenPositionConflict` when they differ: one required letter beside a choice, or two different choices,
    give no order to follow (the compiler refuses the first as ``haplotype_position_defining_and_open``).
    A row that cannot be read is logged and leaves the definition as it was: a haplotype `haplotypes` does
    not define, or a haplotype that itself states another event at the position (an indel or a symbolic allele
    on the same anchor), which is its own statement there and not the reference letter.

    **Returned: the rows that may be about a position the gene reads and could not be applied**, one sentence
    each. Left as a log line alone, the haplotype read as the reference letter there, which is the missed
    carrier this table exists to prevent; `call_gene` withholds the gene over them instead. The cases: a row
    with no coordinates whose rsID no position of the gene carries (the 0.14 compiler writes such a row when
    `resolution.csv` does not place the rsID, under `positional_rows_unjoinable`; the place cannot be told
    from one the gene reads under another rsID), or whose rsID several of the gene's positions carry (nothing
    says which); a row at one of the gene's one-letter positions whose reference letter differs from the
    gene's; and a row at a position the gene reads as another event (the `haplotypes` lines there are an indel,
    so the site's reference is longer than one letter): the open letters cannot be written into that site,
    and left out, the haplotype read as "no indel, reference" there (the second reader, 2026-12-25).
    """
    unread: list[str] = []
    names = {_folded(name): name for name in haplotype_alleles}
    opened: set[tuple[str, str]] = set()
    # Every position of the gene an rsID names: one key per rsID, the last winning, lost a site when an rsID
    # has two (a one-letter position and an indel on its anchor).
    by_rsid: dict[str, list[str]] = {}
    for site_key, site in site_meta.items():
        if site.get("rsid"):
            by_rsid.setdefault(site["rsid"], []).append(site_key)

    def skip(row: dict, reason: str) -> None:
        log_message(message_type="phenotype_caller", step="open_position_not_read", module=module, gene=gene,
                    haplotype=row["haplotype_name"], rsid=row.get("rsid"), chrom=row.get("chrom"),
                    start=row.get("start"), reason=reason)

    for row in open_rows:
        name = names.get(_folded(row["haplotype_name"]))
        if name is None:
            skip(row, "the haplotypes table does not define this haplotype")
            continue
        placed = row.get("chrom") is not None and row.get("start") is not None
        keys = [_site_key(row["chrom"], row["start"])] if placed else by_rsid.get(row.get("rsid"), [])
        if not keys:
            skip(row, "no coordinates, and no position of this gene carries its rsID")
            unread.append(
                f"{name} may carry any of {row['allowed']} at {row.get('rsid') or 'a position'}, which the module "
                f"gives no place for, so it cannot be told from the positions {gene} is read at")
            continue
        if len(keys) > 1:
            skip(row, f"no coordinates, and {len(keys)} positions of this gene carry its rsID")
            unread.append(
                f"{name} may carry any of {row['allowed']} at {row['rsid']}, which the module gives no place for "
                f"while {len(keys)} positions {gene} is read at carry that name ({', '.join(sorted(keys))})")
            continue
        key = keys[0]
        letters = frozenset(base.strip().upper() for base in row["allowed"].split(ALLOWED_SEP) if base.strip())
        meta = site_meta.get(key)
        if meta is None:
            skip(row, "no haplotypes line of this gene names the position, so it tells no haplotype apart")
            continue
        if len(meta["ref"]) != 1:
            skip(row, f"the haplotypes lines at this position describe another event (ref {meta['ref']})")
            unread.append(
                f"{name} may carry any of {row['allowed']} at {meta.get('rsid') or key}, a position the module "
                f"reads as another change (reference {meta['ref']}), so the letters cannot be read there")
            continue
        if row.get("ref") not in (None, meta["ref"]):
            skip(row, f"its reference letter {row['ref']} is not the position's ({meta['ref']})")
            unread.append(
                f"{name} may carry any of {row['allowed']} at {meta.get('rsid') or key}, but the module gives "
                f"that position two reference letters ({meta['ref']} and {row['ref']})")
            continue
        held = haplotype_alleles[name].get(key)
        if held is None or either_letters(held) == letters:
            haplotype_alleles[name][key] = either_allele(letters)
            opened.add((name, key))
        elif either_letters(held) is not None or (len(held) == 1 and held.upper() in "ACGT"):
            stated = " or ".join(sorted(either_letters(held) or {held.upper()}))
            first = "another row of haplotype_open_positions" if (name, key) in opened else "the haplotypes table"
            raise OpenPositionConflict(
                f"{module}: {gene} {name} at {meta.get('rsid') or key} is {stated} in {first} and "
                f"{' or '.join(sorted(letters))} in haplotype_open_positions; the two statements disagree, so "
                f"the module is not read"
            )
        else:
            skip(row, f"this haplotype carries another event at the position ({held})")
    return unread


def _open_rows_by_gene(module: str, open_rows: Iterable[dict],
                       haplotypes_by_gene: dict[str, Iterable[str]]) -> dict[str, list[dict]]:
    """Each gene's rows of `haplotype_open_positions`, in the table's order.

    A row stating its gene goes to that gene. A row stating none goes to the one gene that has a haplotype of
    that name; when several genes do (CYP2C19 and CYP2C9 both have a `*2`), nothing says whose position it
    is, and the row is left out with its reason logged rather than opened in each of them.
    """
    genes = {_folded(gene): gene for gene in haplotypes_by_gene}
    named = {gene: {_folded(name) for name in names} for gene, names in haplotypes_by_gene.items()}
    by_gene: dict[str, list[dict]] = {gene: [] for gene in haplotypes_by_gene}

    def skip(row: dict, reason: str) -> None:
        log_message(message_type="phenotype_caller", step="open_position_not_read", module=module,
                    gene=row.get("gene"), haplotype=row["haplotype_name"], rsid=row.get("rsid"),
                    chrom=row.get("chrom"), start=row.get("start"), reason=reason)

    for row in open_rows:
        if row.get("gene") is not None:
            gene = genes.get(_folded(row["gene"]))
            if gene is None:
                skip(row, "the haplotypes table defines no haplotype of this gene")
            else:
                by_gene[gene].append(row)
            continue
        holders = sorted(gene for gene, names in named.items() if _folded(row["haplotype_name"]) in names)
        if len(holders) == 1:
            by_gene[holders[0]].append(row)
        elif holders:
            skip(row, f"the row names no gene and {', '.join(holders)} each have a haplotype of this name")
        else:
            skip(row, "the row names no gene and the haplotypes table does not define this haplotype")
    return by_gene


def _fits_letter(allele: str, observed: str) -> bool:
    """Whether a copy described by ``allele`` (a letter, or an either-allele) can show ``observed``."""
    allowed = either_letters(allele)
    return observed in allowed if allowed is not None else allele == observed


Evidence = Literal["called", "restored_hom_ref", "no_call"]
MatchedBy = Literal["position", "rsid", "indel_window"]
Combiner = Literal["diplotypes", "activity"]

Status = Literal["called", "ambiguous", "not_assessable", "no_match"]


class SiteEvidence(BaseModel):
    """What the callset says at one of a gene's defining sites."""

    rsid: Optional[str]
    chrom: str
    start: int
    ref: str
    # The sample's alleles at this site (sorted, as the VCF stores a genotype), or None when nothing
    # was observed and nothing could be restored.
    observed: Optional[list[str]]
    evidence: Evidence
    matched_by: Optional[MatchedBy]
    restored_flank_bp: Optional[int]
    # The sample's alleles in homolog order, set only for a phased call (`|` with a non-null PS). The
    # `observed` list is sorted, so it has already lost which allele sits on which chromosome copy.
    phased_alleles: Optional[list[str]] = None
    phase_set: Optional[int] = None
    # At a site with no reading, the record the quality filter set aside there, with the caller's own numbers
    # (`restoration.DROPPED_CALL_COLUMNS`): what a page shows as "a weak reading was set aside", never a call.
    dropped: Optional[dict] = None
    # Why a site has no reading and none was assumed, a key of `restoration.COVERAGE_REASONS`: the page said "either
    # the module requires proof or nothing nearby was read" of a site neither was true of (2026-12-25).
    unread_reason: Optional[str] = None


StructuralReading = Literal["copy_present", "both_deleted"]


class StructuralEvidence(BaseModel):
    """What the coverage inside a deletion allele's span says, on a whole-genome callset.

    A small-variant VCF never lists a large deletion, so a missing ``<DEL>`` record says nothing. The
    calls *inside* the span do: reads mapped there mean at least one copy is present, and a span with
    no calls at all on a genome that has calls on both sides of it means both copies are gone.
    ``reading`` is ``None`` when the coverage does not settle it, and ``reason`` then says why.
    """

    haplotype: str
    allele: str
    chrom: str
    start: int
    end: int
    calls_in_span: int
    # The longest stretch of the span with no call, counting from the span's edges.
    largest_gap_bp: int
    hard_region_fraction: Optional[float]
    reading: Optional[StructuralReading]
    reason: str


class Candidate(BaseModel):
    """A diplotype consistent with the observed genotype, and the phenotype it maps to."""

    haplotype_a: str
    haplotype_b: str
    phenotype: Optional[str]
    conclusion: Optional[str]
    direction: Optional[str]
    clin_sig: Optional[str]
    # True when this candidate needs a structural/copy-number allele an SNV VCF cannot confirm.
    not_assessable: bool = False
    # The format's optional registers of the same claim (just-dna-format 0.10, RM302): for a lay reader, and for a
    # table cell. None where the module authors none.
    conclusion_lay: Optional[str] = None
    conclusion_concise: Optional[str] = None
    # Score-and-bin only: the summed activity value of the pair (None on an enumerative module, and
    # None when either allele's activity value is unstated — then no bin is chosen).
    activity_score: Optional[float] = None


class DrugRow(BaseModel):
    """A pharmacogenomic recommendation attached to a diplotype, grouped by clinical context."""

    drug: str
    response: Optional[str]
    evidence_level: Optional[str]
    recommendation_strength: Optional[str]
    clinical_context: Optional[str]
    # The module's reading of this pair for this medicine (`risk`, `neutral`, ...): what tells advice to change
    # something from strong advice to take the ordinary dose (`action_steps.calls_for_step`).
    direction: Optional[str] = None
    # The module's own short line for this pair and medicine ("Omeprazole cleared faster than usual"): what a table
    # says where the module fills no `response` (drug_response 0.2.0's six new medicines, 2026-12-27).
    concise: Optional[str] = None


class PhenotypeCall(BaseModel):
    """The report contract: one call per (module, gene). See docs/PHENOTYPE_CALLS.md."""

    module: str
    gene: str
    status: Status
    # Set only when every consistent diplotype maps to the same phenotype.
    phenotype: Optional[str]
    candidates: list[Candidate]
    sites: list[SiteEvidence]
    # True when the candidates differ only by cis/trans assignment of the same observed alleles —
    # i.e. knowing the phase would settle the call. False when the ambiguity is a no_call site whose
    # genotype (not its phase) would decide.
    phase_would_decide: bool
    # Coverage readings for the gene's deletion alleles (empty when it has none).
    structural_evidence: list[StructuralEvidence] = []
    alleles_considered: list[str]
    alleles_not_assessable: list[str]
    # Haplotypes the module defines that no diplotype row pairs (measured upstream: CYP2C19 *40/*41).
    unpaired_haplotypes: list[str]
    drug_rows: list[DrugRow]
    # The module's own phase-ambiguity warnings from manifest.compilation, passed through verbatim.
    compiler_warnings: list[str]
    # Defining sites the module requires to be read (`requires_callable`) that the file left unread, and whose
    # genotype would change the answer: the call is withheld over them (issue 48). Their rsIDs, else keys.
    undecided_sites: list[str] = []
    # On such a withheld call, the gene versions whose every defining change the file read directly, with how many
    # copies show it ("*2: rs4244285 A, 1 copy"): what is proved, kept apart from what is not (REQUIREMENTS decision 4).
    markers_seen: list[str] = []
    # On an undecided call, the medicines a change read from the file could matter for (`open_medicines`).
    open_medicines: list[str] = []
    # False for a called *1/*1 drug pair (the star-allele reference version on both copies): none of the changes the
    # panel tells versions apart by was found. True for any other called drug pair, None when nothing was called or
    # the call carries no drug row. drug_response 0.1.0's *1/*1 read "Normal Metabolizer", which a five-site
    # panel cannot prove (the model reviewer, 2026-12-20).
    tested_change_found: Optional[bool] = None
    # Why the module's own definition of this gene could not be read whole (an open position that could not be
    # applied): the gene is `not_assessable` with no pair, label or drug row, whatever the file shows.
    definition_unread: list[str] = []


class GeneDefinition(BaseModel):
    """Everything the caller needs about one gene of a phenotype module."""

    gene: str
    # allele name -> {(chrom, start) -> allele base at that site}. A haplotype carries `ref` at any
    # defining site it does not list (the PharmVar/CPIC unlisted-site convention).
    haplotype_alleles: dict[str, dict[str, str]]
    # (chrom, start) -> {rsid, ref, requires_callable, alleles} for every defining site of this gene;
    # `alleles` is every allele any haplotype carries there, ref included.
    site_meta: dict[str, dict]
    combiner: Combiner = "diplotypes"
    # Enumerative: the diplotype rows, each a dict with haplotype_a/b, phenotype, conclusion,
    # direction, clin_sig, and the drug columns.
    diplotypes: list[dict] = []
    # Score-and-bin: allele -> activity_value (None = unstated), and the activity_phenotype bins with
    # the `unresolved` sentinel row already removed.
    activity_values: dict[str, Optional[float]] = {}
    activity_bins: list[dict] = []
    # Alleles that need a structural/copy-number call an SNV VCF cannot make.
    structural_alleles: set[str]
    # haplotype -> the span a symbolic deletion allele covers: {site, chrom, start, end, allele}.
    # Only `<DEL:length>` alleles have a span a callset can be read against; any other symbolic
    # allele stays not assessable.
    deletion_spans: dict[str, dict] = {}
    # What of the module's own description of this gene could not be read, one sentence each: rows of
    # `haplotype_open_positions` (format 0.14) that may be about a position this gene reads and could not be
    # applied (`_apply_open_positions`), and positions whose reference letter no `haplotypes` line states.
    # Any entry withholds the gene: read without it, a haplotype would be taken as a letter nobody stated.
    definition_unread: list[str] = []


class PhenotypeDefinition(BaseModel):
    module: str
    genes: dict[str, GeneDefinition]
    compiler_warnings: list[str]


def _site_key(chrom: str, start: int) -> str:
    return f"{chrom}:{start}"


def load_phenotype_definition(module_name: str, info: ModuleInfo) -> PhenotypeDefinition:
    """Read a module's haplotypes + combiner tables into the per-gene structure the caller enumerates.

    The combiner is chosen by which tables the module carries, the same test ``module_kind`` routes
    on: ``diplotypes`` when present (enumerative), else ``allele_function`` + ``activity_phenotype``
    (score-and-bin). The compiler's own phase-ambiguity warnings are surfaced verbatim on every call
    for the module rather than recomputed here.
    """
    haplotypes = scan_module_table(module_name, ModuleTable.HAPLOTYPES, module_info=info).collect()
    # Format 0.14: the positions a haplotype leaves open. Absent on every module compiled before it.
    open_rows = (
        scan_module_table(module_name, ModuleTable.HAPLOTYPE_OPEN_POSITIONS, module_info=info).collect().to_dicts()
        if info.haplotype_open_positions_url is not None else []
    )
    defined = haplotypes.filter(pl.col("gene").is_not_null()).group_by("gene").agg(pl.col("haplotype_name").unique())
    open_by_gene = _open_rows_by_gene(module_name, open_rows, dict(defined.iter_rows()))
    combiner: Combiner = "diplotypes" if info.diplotypes_url is not None else "activity"
    if combiner == "diplotypes":
        diplotypes = scan_module_table(module_name, ModuleTable.DIPLOTYPES, module_info=info).collect()
        allele_function = activity_phenotype = None
    else:
        diplotypes = None
        allele_function = scan_module_table(
            module_name, ModuleTable.ALLELE_FUNCTION, module_info=info
        ).collect()
        activity_phenotype = scan_module_table(
            module_name, ModuleTable.ACTIVITY_PHENOTYPE, module_info=info
        ).collect()

    genes: dict[str, GeneDefinition] = {}
    for gene in haplotypes["gene"].unique().drop_nulls().sort().to_list():
        gene_haps = haplotypes.filter(pl.col("gene") == gene)
        haplotype_alleles: dict[str, dict[str, str]] = {}
        site_meta: dict[str, dict] = {}
        structural_alleles: set[str] = set()
        deletion_spans: dict[str, dict] = {}
        # A line may leave `ref` empty (the compiler warns `haplotype_site_without_ref`; its own `cpic_gene_pairs`
        # and `cyp2c9_warfarin_grch37` examples do). The site's reference letter is then the one another line of the
        # same site states. Where no line states it, the site cannot be read at all: a haplotype not listed there
        # carries the reference letter, which nobody said. Such a site is kept out of the definition, never given
        # a guessed letter, and the gene is withheld with the reason (issue 61: `len(None)` failed the module).
        stated_refs: dict[str, str] = {}
        for row in gene_haps.iter_rows(named=True):
            if row["ref"] is not None:
                stated_refs.setdefault(_site_key(row["chrom"], row["start"]), row["ref"])
        without_ref: dict[str, dict] = {}
        for row in gene_haps.iter_rows(named=True):
            name = row["haplotype_name"]
            key = _site_key(row["chrom"], row["start"])
            row_ref = row["ref"] if row["ref"] is not None else stated_refs.get(key)
            # Every haplotype the module defines is known to the caller, also one whose only lines are unreadable.
            haplotype_alleles.setdefault(name, {})
            if row_ref is None:
                unstated = without_ref.setdefault(key, {"rsid": row.get("rsid"), "names": []})
                unstated["names"].append(name)
                continue
            site_ref = site_meta.get(key, {}).get("ref", row_ref)
            haplotype_alleles[name][key] = _with_alternative(
                haplotype_alleles[name].get(key), row["allele"], module_name, name, key,
                single_base_site=len(row_ref) == 1 and site_ref == row_ref)
            meta = site_meta.setdefault(
                key,
                {
                    "rsid": row.get("rsid"),
                    "ref": row_ref,
                    "requires_callable": row.get("requires_callable"),
                    "alleles": {row_ref},
                },
            )
            # Lines of one site may differ here (CYP2C19 rs12769205: open for *2, required for *35). One line that
            # asks for a reading is enough, wherever it stands; the first line alone made the answer follow row order.
            if row.get("requires_callable") is True:
                meta["requires_callable"] = True
            meta["alleles"].add(row["allele"])
            if is_structural_allele(row["allele"]):
                structural_alleles.add(name)
                symbolic = parse_symbolic_allele(row["allele"])
                if symbolic is not None and symbolic.type == "DEL" and symbolic.length:
                    # VCF's convention for a symbolic deletion: the record sits on the base before
                    # the deleted sequence, which runs for `length` bases after it.
                    deletion_spans[name] = {
                        "site": key,
                        "chrom": row["chrom"],
                        "start": int(row["start"]) + 1,
                        "end": int(row["start"]) + symbolic.length,
                        "allele": row["allele"],
                    }

        definition_unread = _apply_open_positions(
            module_name, gene, open_by_gene[gene], haplotype_alleles, site_meta)
        for key, unstated in sorted(without_ref.items()):
            versions = sorted(set(unstated["names"]))
            log_message(message_type="phenotype_caller", step="haplotype_site_without_ref", module=module_name,
                        gene=gene, site=key, rsid=unstated["rsid"], haplotypes=versions)
            definition_unread.append(
                f"the module does not state the reference letter at {unstated['rsid'] or key}, where it describes "
                f"{', '.join(versions)}, so what the other versions carry there cannot be read")

        # What each site can show: an either-allele stands for its letters, never for itself.
        for key, meta in site_meta.items():
            meta["alleles"] = {ref_or_alt for held in (h.get(key) for h in haplotype_alleles.values()) if held
                               for ref_or_alt in (either_letters(held) or {held})} | {meta["ref"]}

        if combiner == "diplotypes":
            gene_diplos = (
                diplotypes.filter(pl.col("gene") == gene) if "gene" in diplotypes.columns else diplotypes
            )
            genes[gene] = GeneDefinition(
                gene=gene,
                haplotype_alleles=haplotype_alleles,
                site_meta=site_meta,
                combiner="diplotypes",
                diplotypes=[dict(r) for r in gene_diplos.iter_rows(named=True)],
                structural_alleles=structural_alleles,
                deletion_spans=deletion_spans,
                definition_unread=definition_unread,
            )
        else:
            functions = allele_function.filter(pl.col("gene") == gene)
            bins = activity_phenotype.filter(pl.col("gene") == gene)
            if "unresolved" in bins.columns:
                bins = bins.filter(~pl.col("unresolved").fill_null(False))
            genes[gene] = GeneDefinition(
                gene=gene,
                haplotype_alleles=haplotype_alleles,
                site_meta=site_meta,
                combiner="activity",
                activity_values={
                    r["allele"]: r.get("activity_value") for r in functions.iter_rows(named=True)
                },
                activity_bins=[dict(r) for r in bins.iter_rows(named=True)],
                structural_alleles=structural_alleles,
                deletion_spans=deletion_spans,
                definition_unread=definition_unread,
            )

    # The compiler's warnings for these bytes were kept on ModuleInfo at discovery time (the fsspec
    # probe already read and validated the manifest). Reading them from the manifest again here would
    # need the module's path resolved to a filesystem, which `info.path` on a remote module is not.
    return PhenotypeDefinition(
        module=module_name, genes=genes, compiler_warnings=list(info.manifest_compilation_warnings)
    )


_GT_INDEX = re.compile(r"\d+|\.")


def _record_alleles(gt: Optional[str], ref: str, alt: Optional[str]) -> Optional[list[str]]:
    """The alleles a GT names, in the order it names them (homolog order when phased).

    Returns None for a missing call (any ``.`` index), which the caller treats as nothing observed.
    """
    if gt is None:
        return None
    indices = _GT_INDEX.findall(gt)
    if not indices or "." in indices:
        return None
    pool = [ref] + split_alt(alt)
    return [pool[int(i)] for i in indices]


def _dropped_at_sites(dropped_calls: Optional[pl.LazyFrame], keys: list[str]) -> dict[str, dict]:
    """The set-aside record at each of a gene's sites, the surest where a site had several; filtered before it is
    collected, since a genome's dropped records run to millions."""
    if dropped_calls is None or not keys:
        return {}
    names = dropped_calls.collect_schema().names()
    kept = [c for c in DROPPED_CALL_COLUMNS if c in names]
    chroms = sorted({k.split(":")[0] for k in keys})
    starts = sorted({int(k.split(":")[1]) for k in keys})
    frame = (
        dropped_calls.filter(pl.col("chrom").is_in(chroms) & pl.col("start").cast(pl.Int64).is_in(starts))
        .select("chrom", "start", *kept)
        .collect()
    )
    if "qual" in kept:
        frame = frame.sort("qual", descending=True, nulls_last=True)
    found: dict[str, dict] = {}
    for row in frame.iter_rows(named=True):
        key = _site_key(row["chrom"], int(row["start"]))
        if key in keys:
            found.setdefault(key, {c: row[c] for c in kept})
    return found


def _unread_reasons(sites: pl.DataFrame, context: RestorationContext) -> dict[str, str]:
    """Why each absent site (`_key`, `chrom`, `start`, `requires_callable`) was not assumed to be the reference: the
    first of `restorable_sites`' own gates that withheld it, in its order."""
    if sites.is_empty():
        return {}
    if context.chip_refused:
        # A genotyping chip: a position its probes disagreed at was read and set aside; any other was not
        # tested or gave no result (`restoration.site_coverage`'s own two reasons for a chip).
        set_aside: set[str] = set()
        if context.filtered_out_sites is not None and context.filtered_out_sites.height:
            kept = _absent_sites(sites.lazy(), context.filtered_out_sites.select("chrom", "start")).collect()
            set_aside = set(sites["_key"]) - set(kept["_key"])
        return {key: "quality_filtered" if key in set_aside else "not_on_chip" for key in sites["_key"]}
    if not context.enabled:
        return {key: "restoration_off" for key in sites["_key"]}
    reasons: dict[str, str] = {}
    if context.filtered_out_sites is not None and context.filtered_out_sites.height:
        kept = _absent_sites(sites.lazy(), context.filtered_out_sites.select("chrom", "start")).collect()
        reasons |= {key: "quality_filtered" for key in set(sites["_key"]) - set(kept["_key"])}
        sites = kept
    passed = set(_callability_gate(sites.lazy(), context).select("_key").collect()["_key"])
    withheld = "requires_callable" if context.hard_regions is None else "hard_region"
    return reasons | {key: "no_nearby_call" if key in passed else withheld for key in sites["_key"]}


def gather_site_evidence(
    vcf_lf: pl.LazyFrame,
    gene_def: GeneDefinition,
    context: RestorationContext,
    dropped_calls: Optional[pl.LazyFrame] = None,
) -> list[SiteEvidence]:
    """Resolve every defining site of a gene against the callset.

    Match order:

    1. by ``(chrom, start)`` where the record's ``ref`` equals the site's (a record at the same
       position with a different ``ref`` is a different event — an indel anchored on this base, say);
    2. by rsID where the site names one and the VCF carries IDs. Such a record sits at another anchor or
       spells another ``ref`` (step 1 would have found it otherwise), so its alleles are rewritten into the
       site's spelling as in step 3: rs8176719 is ``9:133257520 G>GC`` in one reference cache and
       ``9:133257521 T>TC`` in a caller's file, and unrewritten its ``TC`` matched nothing;
    3. for an **indel** site only, the same event at another anchor within ``INDEL_WINDOW_BP``: the
       record's ``parsimony_reduce`` must equal the site's for one of its non-ref alleles, or the two
       spellings must turn the reference into the same sequence (:func:`indel_spelling.same_event`, the
       per-position engine's proof too), and exactly one record in the window may qualify (two candidates
       is a refusal, logged, never a pick: `indel_spelling.window_verdict`).
       The record's alleles are rewritten into the site's spelling before any comparison;
    4. otherwise :func:`restoration.restorable_sites` (hom-ref where the callset's coverage supports
       it, honouring ``requires_callable``), and failing that ``no_call``. A site whose window was
       refused is never restored: an event of its shape is right there.

    A record whose GT uses ``|`` and carries a non-null ``PS`` keeps its alleles in homolog order on
    ``phased_alleles`` with the ``phase_set``; everything else is read unphased.
    """
    sites = list(gene_def.site_meta.items())  # [(key, meta), ...]
    vcf_names = vcf_lf.collect_schema().names()
    has_ps = "PS" in vcf_names
    record_cols = ["chrom", "start", "ref", "alt", "GT", "genotype"] + (["PS"] if has_ps else [])
    record_cols = [c for c in record_cols if c in vcf_names]

    site_frame = pl.DataFrame(
        {
            "_key": [k for k, _ in sites],
            "chrom": [k.split(":")[0] for k, _ in sites],
            "start": [int(k.split(":")[1]) for k, _ in sites],
            "rsid": [m["rsid"] for _, m in sites],
            "_site_ref": [m["ref"] for _, m in sites],
            "requires_callable": [m.get("requires_callable") for _, m in sites],
        },
        schema_overrides={"start": pl.UInt32},
    )

    # key -> {"record": dict, "matched_by": ...}
    matched: dict[str, dict] = {}

    # 1. Position match, ref-agreeing. Several records can share a position (an SNV beside an indel
    #    anchored on the same base); prefer the one whose ALTs include an allele the site defines.
    pos = (
        site_frame.lazy()
        .join(vcf_lf.select(record_cols), on=["chrom", "start"], how="inner")
        .filter(pl.col("ref") == pl.col("_site_ref"))
        .select(["_key"] + [c for c in record_cols if c not in ("chrom", "start")])
        .collect()
    )
    for row in pos.sort(["_key", "alt"], nulls_last=True).iter_rows(named=True):
        meta = gene_def.site_meta[row["_key"]]
        relevant = bool(set(split_alt(row.get("alt"))) & (meta["alleles"] - {meta["ref"]}))
        current = matched.get(row["_key"])
        if current is None or (relevant and not current["relevant"]):
            matched[row["_key"]] = {"record": row, "matched_by": "position", "relevant": relevant}

    # 2. rsID match for sites position did not find, when the site names one and the VCF carries IDs.
    unresolved = site_frame.filter(
        ~pl.col("_key").is_in(list(matched.keys())) & pl.col("rsid").is_not_null()
    )
    if unresolved.height and "rsid" in vcf_names:
        # Cast first: a callset with no IDs at all can carry an all-null `rsid` column typed `Null`,
        # which `str.split` refuses. Casting to Utf8 makes it null-valued Utf8, which splits to null.
        vcf_by_rsid = vcf_lf.with_columns(
            pl.col("rsid").cast(pl.Utf8).str.split(";").alias("_rsid_key")
        ).explode("_rsid_key", empty_as_null=True)
        rs = (
            unresolved.lazy()
            .select("_key", "rsid")
            .join(
                vcf_by_rsid.select(
                    ["_rsid_key", pl.col("start").alias("_record_start")]
                    + [c for c in record_cols if c not in ("chrom", "start")]
                ),
                left_on="rsid",
                right_on="_rsid_key",
                how="inner",
            )
            .collect()
        )
        for row in rs.sort("_key").iter_rows(named=True):
            matched.setdefault(row["_key"], {"record": row, "matched_by": "rsid", "relevant": True})

    # 3. Indel window: the same event spelled at another anchor. A site with more than one qualifying
    #    record is refused — and kept out of restoration below: the callset demonstrably carries an
    #    event of this shape here, so reading the site as reference would fabricate a hom-ref.
    window_refused: set[str] = set()
    for key, meta in sites:
        if key in matched or not is_indel_site(meta):
            continue
        chrom, start = key.split(":")[0], int(key.split(":")[1])
        window = (
            vcf_lf.filter(
                (pl.col("chrom") == chrom)
                & pl.col("start").is_between(start - INDEL_WINDOW_BP, start + INDEL_WINDOW_BP)
            )
            .select([c for c in record_cols if c != "chrom"])
            .collect()
        )
        # The same letters are enough here, proof or not (`indel_spelling.site_allele_for`), as they have
        # been since this was written; a record only possibly the event is not counted.
        hits, _ = window_candidates(meta, start, window.iter_rows(named=True), letters_suffice=True)
        record, refusal = window_verdict(hits, [])
        if record is not None:
            matched[key] = {"record": record, "matched_by": "indel_window", "relevant": True}
        elif refusal:
            window_refused.add(key)
            log_message(
                message_type="phenotype_caller",
                step="indel_window_not_unique",
                site=key,
                candidates=[f"{chrom}:{h['start']} {h['ref']}>{h['alt']}" for h in hits],
            )

    # 4. Restoration for sites still unresolved. `restorable_sites` returns those whose neighbourhood
    #    the callset demonstrably reached (and honours `requires_callable`); the rest are `no_call`.
    still_absent = site_frame.filter(~pl.col("_key").is_in([*matched.keys(), *window_refused]))
    restored: dict[str, int] = {}
    if still_absent.height:
        eligible = restorable_sites(
            still_absent.lazy().select("_key", "chrom", "start", "requires_callable"),
            context.called_sites,
            context,
        ).collect()
        for row in eligible.iter_rows(named=True):
            restored[row["_key"]] = int(row[FLANK_COLUMN])
    unread_reasons = _unread_reasons(
        still_absent.filter(~pl.col("_key").is_in(list(restored))).select("_key", "chrom", "start", "requires_callable"), context)

    evidence: list[SiteEvidence] = []
    for key, meta in sites:
        base = {
            "rsid": meta["rsid"],
            "chrom": key.split(":")[0],
            "start": int(key.split(":")[1]),
            "ref": meta["ref"],
        }
        if key in matched:
            record = matched[key]["record"]
            ordered = _record_alleles(record.get("GT"), record["ref"], record.get("alt"))
            stored = list(record["genotype"] or [])
            if ordered is None or sorted(ordered) != sorted(stored):
                # No GT to read (a callset without FORMAT), or a row of a VCF split one per ALT, whose
                # GT `0` is another ALT: normalization wrote the site's genotype, which GT cannot say.
                # Its homolog order is not kept, so such a row reads unphased.
                ordered = stored
                read_from_stored = True
            else:
                read_from_stored = False
            if matched[key]["matched_by"] in ("indel_window", "rsid"):
                record_start = record["start"] if matched[key]["matched_by"] == "indel_window" else record["_record_start"]
                ordered = translate(
                    ordered, record["ref"], split_alt(record.get("alt")), meta,
                    base["start"], int(record_start), letters_suffice=True,
                )
            if not ordered:
                evidence.append(SiteEvidence(**base, observed=None, evidence="no_call",
                                             matched_by=None, restored_flank_bp=None))
                continue
            phase_set = record.get("PS")
            phased = "|" in (record.get("GT") or "") and phase_set is not None and not read_from_stored
            evidence.append(
                SiteEvidence(
                    **base,
                    observed=sorted(ordered),
                    evidence="called",
                    matched_by=matched[key]["matched_by"],
                    restored_flank_bp=None,
                    phased_alleles=ordered if phased else None,
                    phase_set=int(phase_set) if phased else None,
                )
            )
        elif key in restored:
            evidence.append(
                SiteEvidence(**base, observed=[meta["ref"], meta["ref"]], evidence="restored_hom_ref",
                             matched_by=None, restored_flank_bp=restored[key])
            )
        else:
            evidence.append(SiteEvidence(**base, observed=None, evidence="no_call", matched_by=None,
                                         restored_flank_bp=None, unread_reason=unread_reasons.get(key, "unexplained")))
    unread = [_site_key(e.chrom, e.start) for e in evidence if e.evidence == "no_call"]
    dropped = _dropped_at_sites(dropped_calls, unread)
    if dropped:
        evidence = [e.model_copy(update={"dropped": dropped[k]})
                    if e.evidence == "no_call" and (k := _site_key(e.chrom, e.start)) in dropped else e
                    for e in evidence]
    return evidence


def gather_structural_evidence(
    gene_def: GeneDefinition, context: RestorationContext
) -> list[StructuralEvidence]:
    """Read each deletion allele's span against the callset's own call density.

    Only on a callset restoration trusts (variant-only and whole-genome): anywhere else a missing
    call carries no information and every reading is ``None``. On a genome:

    * **copy_present** — calls inside the span and no call-free stretch longer than the restoration
      flank. Reads were placed across the region, so at least one copy is there. A heterozygous
      deletion is invisible to a small-variant caller, so this never tells one copy from two.
    * **both_deleted** — no call inside the span, the span longer than the restoration flank, calls
      within the flank on both sides of it, and the span mostly outside the hard-region mask. The caller covered the neighbourhood and emitted
      nothing across the whole span.
    * otherwise ``None``. A long call-free stretch *inside* an otherwise covered span is the telling
      case: it can be a deletion of part of the span, a span the module anchored imprecisely, or
      reads that could not be placed, and coverage alone cannot say which.
    """
    evidence: list[StructuralEvidence] = []
    for haplotype, span in gene_def.deletion_spans.items():
        chrom, start, end = span["chrom"], span["start"], span["end"]
        fraction = (
            fraction_in_hard_regions(chrom, start, end, context.hard_regions)
            if context.hard_regions is not None
            else None
        )
        base = {"haplotype": haplotype, "allele": span["allele"], "chrom": chrom, "start": start,
                "end": end, "hard_region_fraction": fraction}
        contig = context.called_sites.filter(pl.col("chrom") == chrom)["start"].cast(pl.Int64)
        inside = contig.filter((contig >= start) & (contig <= end)).sort().to_list()
        edges = [start - 1, *inside, end + 1]
        largest_gap = max(b - a - 1 for a, b in zip(edges, edges[1:]))
        base.update(calls_in_span=len(inside), largest_gap_bp=largest_gap)

        if not context.enabled:
            evidence.append(StructuralEvidence(**base, reading=None, reason=(
                "coverage is only read on a whole-genome, variant-only callset; here a missing "
                "call says nothing")))
            continue
        flank = context.max_flank_bp
        if inside and largest_gap <= flank:
            evidence.append(StructuralEvidence(**base, reading="copy_present", reason=(
                f"{len(inside)} calls inside the span, none more than {largest_gap:,} bp apart: "
                "reads were placed across it, so at least one copy is present")))
            continue
        if inside:
            share = largest_gap / (end - start + 1)
            evidence.append(StructuralEvidence(**base, reading=None, reason=(
                f"{largest_gap:,} bp of the span ({share:.0%}) has no calls although the rest does: "
                "a deletion of part of the span, an imprecise span, or reads that could not be "
                "placed, and coverage alone cannot tell which")))
            continue
        length = end - start + 1
        if length <= flank:
            # A file that lists only differences has no entry across most stretches this short, and
            # restoration reads a position this close to a call as reference: absence here is the
            # ordinary case, never a deletion (statin 0.3.0 CYP2C9 *6, a one-base `<DEL:1>`, was read
            # as deleted on both copies in both public genomes; the module seat, 2026-12-23).
            evidence.append(StructuralEvidence(**base, reading=None, reason=(
                f"no calls inside the span, but it is only {length:,} bp long: a stretch that short "
                "without calls is ordinary on a file that lists only differences, so it says nothing "
                "about a deletion")))
            continue
        if fraction is None or fraction >= 0.5:
            evidence.append(StructuralEvidence(**base, reading=None, reason=(
                "no calls inside the span, but "
                + ("the hard-region mask is unavailable" if fraction is None
                   else f"{fraction:.0%} of it lies in low-mappability or duplicated sequence, "
                        "where a missing call is not evidence of a missing copy"))))
            continue
        before = contig.filter((contig < start) & (contig >= start - flank)).len()
        after = contig.filter((contig > end) & (contig <= end + flank)).len()
        if before and after:
            evidence.append(StructuralEvidence(**base, reading="both_deleted", reason=(
                "no calls inside the span, calls within "
                f"{flank:,} bp on both sides: both copies read as deleted (inferred from coverage)")))
        else:
            evidence.append(StructuralEvidence(**base, reading=None, reason=(
                "no calls inside or near the span, so the neighbourhood itself was not covered")))
    return evidence


def _allele_at(gene_def: GeneDefinition, haplotype: str, key: str) -> Optional[str]:
    """The base a haplotype carries at a site, applying the unlisted-site → ref convention.

    Returns None only when the haplotype is not defined at all (a diplotype naming an undefined
    allele — e.g. an unsynthesised ``*1``), which the caller records rather than guessing.
    """
    alleles = gene_def.haplotype_alleles.get(haplotype)
    if alleles is None:
        return None
    if key in alleles:
        return alleles[key]
    return gene_def.site_meta[key]["ref"]


def _float32(value: float) -> float:
    """Narrow to float32, the precision TABLES.md says bin bounds are compared in."""
    return struct.unpack("f", struct.pack("f", value))[0]


def _bin_activity(score: float, bins: list[dict]) -> Optional[dict]:
    """The ``activity_phenotype`` row a summed activity score falls in, or None.

    Bounds are inclusive and ``None`` is open; where two bins share an endpoint the one with the
    greater ``measure_min`` owns it (TABLES.md). Compared in float32, never with an epsilon.
    """
    value = _float32(score)
    hits = [
        b
        for b in bins
        if (b.get("measure_min") is None or value >= _float32(b["measure_min"]))
        and (b.get("measure_max") is None or value <= _float32(b["measure_max"]))
    ]
    if not hits:
        return None
    return max(hits, key=lambda b: float("-inf") if b.get("measure_min") is None else b["measure_min"])


def _candidate_rows(gene_def: GeneDefinition) -> list[dict]:
    """Every diplotype the module lets the caller consider, as a row carrying its phenotype.

    Enumerative: the ``diplotypes`` rows as authored. Score-and-bin: every unordered pair of alleles
    that both ``haplotypes`` (which says what an allele looks like) and ``allele_function`` (which says
    what it is worth) define, with its summed ``activity_value`` binned — an allele missing from either
    table cannot be scored and is reported as unpaired rather than guessed.
    """
    if gene_def.combiner == "diplotypes":
        return gene_def.diplotypes
    scorable = sorted(set(gene_def.haplotype_alleles) & set(gene_def.activity_values))
    rows: list[dict] = []
    for a, b in combinations_with_replacement(scorable, 2):
        value_a, value_b = gene_def.activity_values[a], gene_def.activity_values[b]
        score = None if value_a is None or value_b is None else value_a + value_b
        bin_row = _bin_activity(score, gene_def.activity_bins) if score is not None else None
        rows.append(
            {
                "haplotype_a": a,
                "haplotype_b": b,
                "activity_score": score,
                "phenotype": bin_row.get("phenotype") if bin_row else None,
                "conclusion": bin_row.get("conclusion") if bin_row else None,
                "direction": bin_row.get("direction") if bin_row else None,
                "clin_sig": bin_row.get("clin_sig") if bin_row else None,
            }
        )
    return rows


def _consistent(
    expected: dict[str, tuple[str, str]],
    evidence_by_key: dict[str, SiteEvidence],
    observed_keys: list[str],
) -> bool:
    """Whether a diplotype's expected alleles explain every observed site.

    Unphased (and restored) sites compare as unordered pairs. Phased sites are grouped by phase set,
    and within one set the diplotype must fit under a *single* orientation — haplotype A on the first
    homolog at every site of the set, or on the second at every site. That is what tells the HFE
    compound heterozygote (trans) from both variants in cis.

    A copy whose haplotype carries an ambiguity code at a site (``EITHER_LETTERS``) fits any of that code's
    letters there.

    A deletion allele contributes no allele at its site: one deleted copy leaves the site
    hemizygous, which a diploid caller writes as a homozygote, so the pair compares as a *set* of the
    surviving alleles; two deleted copies leave nothing to call, so any observation contradicts them.
    """
    blocks: dict[int, list[str]] = {}
    for key in observed_keys:
        site = evidence_by_key[key]
        pair = expected[key]
        if any(is_structural_allele(a) for a in pair):
            # The surviving copy's letter is all a caller can show; it may be an either-allele, so it is
            # asked whether it fits, never compared as text.
            surviving = [a for a in pair if not is_structural_allele(a)]
            shown = set(site.observed)
            if not surviving:
                if shown:
                    return False
            elif len(shown) != 1 or not _fits_letter(surviving[0], next(iter(shown))):
                return False
            continue
        if site.phased_alleles is not None and site.phase_set is not None:
            blocks.setdefault(site.phase_set, []).append(key)
        elif len(site.observed) != 2 or not (
            (_fits_letter(pair[0], site.observed[0]) and _fits_letter(pair[1], site.observed[1]))
            or (_fits_letter(pair[0], site.observed[1]) and _fits_letter(pair[1], site.observed[0]))
        ):
            return False

    def oriented(key: str, pair: tuple[str, str]) -> bool:
        phased = evidence_by_key[key].phased_alleles
        return len(phased) == 2 and _fits_letter(pair[0], phased[0]) and _fits_letter(pair[1], phased[1])

    for keys in blocks.values():
        forward = all(oriented(k, expected[k]) for k in keys)
        reverse = all(oriented(k, expected[k][::-1]) for k in keys)
        if not (forward or reverse):
            return False
    return True


def _possible_genotypes(pair: tuple[str, str]) -> set[tuple[str, ...]]:
    """The unordered genotypes a pair's two alleles allow at a site, an either-allele allowing each of its letters."""
    first, second = (either_letters(a) or {a} for a in pair)
    return {tuple(sorted((x, y))) for x in first for y in second}


def _fits_structural(a: str, b: str, structural: list[StructuralEvidence]) -> bool:
    """Whether a pair agrees with the coverage readings of the gene's deletion alleles."""
    for item in structural:
        homozygous = a == item.haplotype and b == item.haplotype
        if item.reading == "copy_present" and homozygous:
            return False
        if item.reading == "both_deleted" and not homozygous:
            return False
    return True


def _rows_by_pair(candidates: list[Candidate]) -> dict[tuple[str, str], list[Candidate]]:
    """Candidates grouped by their unordered pair, in the caller's order."""
    grouped: dict[tuple[str, str], list[Candidate]] = {}
    for c in candidates:
        grouped.setdefault(tuple(sorted((c.haplotype_a, c.haplotype_b))), []).append(c)
    return grouped


def _pairs_carry_several_results(candidates: list[Candidate]) -> bool:
    """Whether some pair has more than one result row (one per trait, RM8)."""
    return any(len(rows) > 1 for rows in _rows_by_pair(candidates).values())


def _pair_findings(rows: list[Candidate]) -> tuple[tuple[str, str, str], ...]:
    """What one pair says, order-free: each row's label, direction and text."""
    return tuple(sorted((c.phenotype or "", c.direction or "", c.conclusion or "") for c in rows))


def _pairs_contradict(rows: list[dict]) -> bool:
    """Whether two pairs that share a label still disagree about it (GitHub issue 60): on its direction, its clinical
    significance, or the response or strength of a medicine's advice in one setting. One result reported for both kept
    the first pair's advice and hid the other's. Only what both pairs state is compared, a medicine only one of them
    lists is no disagreement, and differing texts alone are not one either: the report shows those by pair."""
    stated: dict[tuple, dict[tuple[str, str], set[str]]] = {}
    for row in rows:
        pair = tuple(sorted((row["haplotype_a"], row["haplotype_b"])))
        for field in ("direction", "clin_sig", "response", "recommendation_strength"):
            value = str(row.get(field) or "").strip().lower()
            if value:
                about = (row.get("drug") or "", row.get("clinical_context") or "", field)
                stated.setdefault(about, {}).setdefault(pair, set()).add(value)
    return any(len({frozenset(values) for values in by_pair.values()}) > 1 for by_pair in stated.values())


# More fillings than this for the unread required sites and the call is withheld without trying them all.
MAX_REQUIRED_FILLINGS = 256


def _call_signature(call: PhenotypeCall) -> tuple:
    """What a call tells a reader: its status, label, the pairs it names and the drug rows it gives."""
    pairs = tuple(sorted((c.haplotype_a, c.haplotype_b, c.phenotype or "", c.not_assessable) for c in call.candidates))
    drugs = tuple(sorted((d.drug, d.response or "", d.clinical_context or "") for d in call.drug_rows))
    return call.status, call.phenotype, pairs, drugs


def _unread_required_keys(gene_def: GeneDefinition, evidence_by_key: dict[str, SiteEvidence]) -> list[str]:
    """Defining sites the module requires to be read that the file left unread. One whose haplotypes all spell it
    alike has a single filling in `call_gene`, so it can never split the answer and never withholds."""
    return [key for key, e in evidence_by_key.items()
            if e.evidence == "no_call" and (gene_def.site_meta.get(key) or {}).get("requires_callable") is True]


def _markers_seen(gene_def: GeneDefinition, evidence_by_key: dict[str, SiteEvidence]) -> list[str]:
    """Each change (a base other than the reference) the panel reads that the file shows directly, with its copies,
    and the gene version it marks only where no other version carries it: "rs4244285 A on 1 copy, which marks *2",
    but "rs3758581 G on 1 copy, carried by *1, *17, *3 and *4" (issue 49: a shared G named *1 while *17/*2 also fit).
    No version is claimed from a change it shares."""
    seen = []
    for key, e in sorted(evidence_by_key.items()):
        if e.evidence != "called" or key not in gene_def.site_meta:
            continue
        ref = gene_def.site_meta[key]["ref"]
        for base in sorted({b for b in (e.observed or []) if b != ref}):
            carriers = sorted(n for n, sites in gene_def.haplotype_alleles.items()
                              if key in sites and _fits_letter(sites[key], base))
            if not carriers:
                continue
            copies = (e.observed or []).count(base)
            where = f"{e.rsid or key} {base} on {copies} cop{'y' if copies == 1 else 'ies'}"
            seen.append(f"{where}, which marks {carriers[0]}" if len(carriers) == 1
                        else f"{where}, carried by {', '.join(carriers[:-1])} and {carriers[-1]}")
    return seen


def open_medicines(gene_def: GeneDefinition, evidence_by_key: dict[str, SiteEvidence]) -> list[str]:
    """The medicines a change the file shows directly could matter for, when the gene's result is undecided.

    A change counts where the module's own rules make it one: some version carrying it is a risk for the medicine
    when both copies are that version, with a strong or moderate recommendation, and no version carrying it is
    neutral there. So CYP2C19's rs12769205 G (only *2) counts, and rs3758581 G, which the common *1 carries, does not.
    """
    pairs: dict[tuple[str, str], set[str]] = {}
    for d in gene_def.diplotypes:
        if d.get("drug") and d["haplotype_a"] == d["haplotype_b"]:
            reading = "step" if calls_for_step(d) else str(d.get("direction") or "")
            pairs.setdefault((d["drug"], d["haplotype_a"]), set()).add(reading)
    medicines = sorted({drug for drug, _ in pairs})
    found: list[str] = []
    for key, e in sorted(evidence_by_key.items()):
        if e.evidence != "called" or key not in gene_def.site_meta:
            continue
        for base in {b for b in (e.observed or []) if b != gene_def.site_meta[key]["ref"]}:
            carriers = [n for n, sites in gene_def.haplotype_alleles.items()
                        if key in sites and _fits_letter(sites[key], base)]
            for drug in medicines:
                readings = [pairs.get((drug, n), set()) for n in carriers]
                if any("step" in r for r in readings) and not any("neutral" in r for r in readings):
                    found.append(drug)
    return sorted(set(found))


def call_gene(
    module: str,
    gene_def: GeneDefinition,
    evidence: list[SiteEvidence],
    structural: Optional[list[StructuralEvidence]] = None,
    absent_untested: bool = False,
) -> PhenotypeCall:
    """The call, withheld where a required site the file did not read could change it (issue 48).

    ``absent_untested`` says the file is a genotyping chip (`RestorationContext.chip_refused`): a position
    it gives no result at was not tested. The call stands as for any file, but "no tested change found" is
    then said only when every position of the gene was read: a chip that lacks some of them did not look
    everywhere the panel looks.

    A no_call site is a wildcard for `_call_from_evidence`. At a site the module marks `requires_callable`,
    that let a sample "fit" a listed pair it may not carry: CYP2C19 with rs3758581 unread gave *1/*2 and three
    drug rows, though A/A or G/G there fits no listed pair (just-dna-curation's model reviewer, 2026-12-20). So
    each genotype the gene's alleles allow at those sites is tried; when the answers differ, the gene is
    ``not_assessable`` with no pair, label or drug row, and the sites are named. The evidence is kept.
    """
    structural = structural or []
    evidence_by_key = {_site_key(e.chrom, e.start): e for e in evidence}
    if gene_def.definition_unread:
        return PhenotypeCall(
            module=module, gene=gene_def.gene, status="not_assessable", phenotype=None, candidates=[],
            sites=evidence, phase_would_decide=False, structural_evidence=structural,
            alleles_considered=sorted(gene_def.haplotype_alleles.keys()),
            alleles_not_assessable=sorted(gene_def.structural_alleles), unpaired_haplotypes=[],
            drug_rows=[], compiler_warnings=[], definition_unread=list(gene_def.definition_unread),
            markers_seen=_markers_seen(gene_def, evidence_by_key),
        )
    unread = _unread_required_keys(gene_def, evidence_by_key)
    if unread:
        choices = [list(combinations_with_replacement(
            sorted({a for a in gene_def.site_meta[k]["alleles"] if not is_structural_allele(a)}), 2)) for k in unread]
        total = math.prod(len(c) for c in choices)
        signatures = set()
        if total <= MAX_REQUIRED_FILLINGS:
            for filling in product(*choices):
                filled = {k: list(pair) for k, pair in zip(unread, filling)}
                trial = [e.model_copy(update={"observed": filled[_site_key(e.chrom, e.start)], "evidence": "called"})
                         if _site_key(e.chrom, e.start) in filled else e for e in evidence]
                signatures.add(_call_signature(_call_from_evidence(module, gene_def, trial, structural)))
        if total > MAX_REQUIRED_FILLINGS or len(signatures) > 1:
            names = [evidence_by_key[k].rsid or k for k in unread]
            return PhenotypeCall(
                module=module, gene=gene_def.gene, status="not_assessable", phenotype=None, candidates=[],
                sites=evidence, phase_would_decide=False, structural_evidence=structural,
                alleles_considered=sorted(gene_def.haplotype_alleles.keys()),
                alleles_not_assessable=sorted(gene_def.structural_alleles), unpaired_haplotypes=[],
                drug_rows=[], compiler_warnings=[], undecided_sites=names,
                markers_seen=_markers_seen(gene_def, evidence_by_key),
                open_medicines=open_medicines(gene_def, evidence_by_key),
            )
    call = _call_from_evidence(module, gene_def, evidence, structural)
    pairs = {(c.haplotype_a, c.haplotype_b) for c in call.candidates if not c.not_assessable}
    # Drug calls only: a pharmacogenomic panel reads a few sites of a gene with many versions, while a trait pair such
    # as APOE e3/e3 is fully defined by the sites it reads and keeps its own label.
    # Absence is said only where the star-allele convention makes it true: *1 is the reference version, so *1/*1
    # carries none of the changes the panel tells versions apart by. A version marked by shared changes is not
    # absence (SLCO1B1 *5/*5 is rs4149056 C/C, Poor Function; the model reviewer, 2026-12-20).
    if call.status == "called" and pairs and call.drug_rows:
        call.tested_change_found = not all(a == b == "*1" for a, b in pairs)
        if absent_untested and call.tested_change_found is False and any(e.evidence == "no_call" for e in evidence):
            call.tested_change_found = None
    if call.status in ("ambiguous", "not_assessable"):
        call.open_medicines = open_medicines(gene_def, evidence_by_key)
    return call


def _call_from_evidence(
    module: str,
    gene_def: GeneDefinition,
    evidence: list[SiteEvidence],
    structural: Optional[list[StructuralEvidence]] = None,
) -> PhenotypeCall:
    """Turn the site evidence into a set of consistent diplotypes and a status.

    A candidate diplotype is *consistent* when its expected genotype equals the observed one at every
    called or restored site (as an unordered pair, or under one orientation per phase set where the
    callset is phased); a no_call site is a wildcard. The phenotype is *called* only when every
    consistent candidate maps to the same phenotype, ``ambiguous`` when they disagree, ``no_match``
    when none is consistent, and ``not_assessable`` when nothing could be observed at all (or the only
    consistent candidates need an allele an SNV VCF cannot confirm).
    """
    structural = structural or []
    evidence_by_key = {_site_key(e.chrom, e.start): e for e in evidence}
    observed_keys = [k for k, e in evidence_by_key.items() if e.evidence != "no_call"]
    decided_structural = [item for item in structural if item.reading is not None]
    no_call_keys = [k for k, e in evidence_by_key.items() if e.evidence == "no_call"]

    considered = sorted(gene_def.haplotype_alleles.keys())
    not_assessable_alleles = sorted(gene_def.structural_alleles)
    paired: set[str] = set()

    kept: list[tuple[dict, dict[str, tuple[str, str]]]] = []  # (row, expected alleles per key)
    for diplo in _candidate_rows(gene_def):
        a, b = diplo["haplotype_a"], diplo["haplotype_b"]
        paired.update({a, b})
        expected: dict[str, tuple[str, str]] = {}
        undefined = False
        for key in gene_def.site_meta:
            allele_a = _allele_at(gene_def, a, key)
            allele_b = _allele_at(gene_def, b, key)
            if allele_a is None or allele_b is None:
                undefined = True
                break
            expected[key] = (allele_a, allele_b)
        if undefined:
            continue
        if _consistent(expected, evidence_by_key, observed_keys) and _fits_structural(
            a, b, decided_structural
        ):
            kept.append((diplo, expected))

    unpaired = sorted(set(gene_def.haplotype_alleles.keys()) - paired)

    candidates: list[Candidate] = []
    for diplo, _ in kept:
        a, b = diplo["haplotype_a"], diplo["haplotype_b"]
        # A pair needing a structural allele stays unconfirmable unless coverage decided exactly it:
        # "both copies deleted" confirms the homozygous deletion, while "a copy is present" cannot
        # tell a heterozygous deletion from none.
        settled_by_coverage = a == b and any(
            item.haplotype == a and item.reading == "both_deleted" for item in decided_structural
        )
        needs_structural = (
            a in gene_def.structural_alleles or b in gene_def.structural_alleles
        ) and not settled_by_coverage
        candidates.append(
            Candidate(
                haplotype_a=diplo["haplotype_a"],
                haplotype_b=diplo["haplotype_b"],
                phenotype=diplo.get("phenotype"),
                conclusion=diplo.get("conclusion"),
                conclusion_lay=diplo.get("conclusion_lay") or None,
                conclusion_concise=diplo.get("conclusion_concise") or None,
                direction=diplo.get("direction"),
                clin_sig=diplo.get("clin_sig"),
                not_assessable=needs_structural,
                activity_score=diplo.get("activity_score"),
            )
        )

    # Status.
    assessable = [c for c in candidates if not c.not_assessable]
    if not observed_keys and not decided_structural:
        # Nothing was seen and nothing could be restored — every candidate is trivially consistent,
        # so there is no call to make. Never fall back to a reference diplotype here.
        status: Status = "not_assessable"
        phenotype = None
    elif not candidates:
        status = "no_match"
        phenotype = None
    elif not assessable:
        # The only consistent diplotypes need a structural allele we cannot confirm from an SNV VCF.
        status = "not_assessable"
        phenotype = None
    else:
        phenotypes = {c.phenotype for c in assessable}
        # `candidates` holds one entry per kept row, in its order.
        contradict = _pairs_contradict([diplo for (diplo, _), c in zip(kept, candidates) if not c.not_assessable])
        if len(phenotypes) == 1 and None not in phenotypes and not contradict:
            status = "called"
            phenotype = next(iter(phenotypes))
        elif phenotypes == {None}:
            # Every consistent pair agrees, but on *no* phenotype — a score that falls in no bin, or an
            # allele whose activity value the module leaves unstated. There is nothing to name.
            status = "not_assessable"
            phenotype = None
        else:
            status = "ambiguous"
            phenotype = None
        if status != "called" and not contradict and _pairs_carry_several_results(assessable):
            # A module may give one pair several result rows, one per trait (Longevity Map 2.0.0:
            # each APOE pair carries an Alzheimer's row and a lifespan row; RM8). Those rows are
            # findings of one answer, never alternatives: the call is made when every consistent pair
            # gives the same rows. Only where the label rule above made no call, so a module whose
            # pairs share one label across several rows (drug rows) is read as before.
            by_pair = _rows_by_pair(assessable)
            if len({_pair_findings(rows) for rows in by_pair.values()}) == 1:
                status = "called"
                if len(by_pair) == 1:
                    a, b = next(iter(by_pair))
                    phenotype = f"{gene_def.gene} {a}/{b}"
                else:
                    labels = sorted({c.phenotype for c in assessable if c.phenotype})
                    phenotype = "; ".join(labels) if labels else f"{gene_def.gene} result"

    # phase_would_decide: the ambiguity is pure cis/trans when the consistent candidates agree on the
    # expected genotype at every no_call site (so no missing *call* is what splits them) — the only
    # remaining unknown is which homolog carries which observed allele.
    phase_would_decide = False
    if status == "ambiguous":
        # With an either-allele a pair allows several genotypes at a site; the pairs agree there when some
        # genotype fits them all.
        phase_would_decide = all(
            set.intersection(*[_possible_genotypes(expected[k]) for _, expected in kept]) for k in no_call_keys
        )

    # A result's advice is that of the pairs that give it, never of one the file cannot confirm.
    drug_rows = _drug_rows([diplo for (diplo, _), c in zip(kept, candidates) if status != "called" or not c.not_assessable])

    # module-level warnings are attached by the caller; per-gene call carries a placeholder filled in
    # by call_phenotype_module so every gene of a module shows the same compiler warnings.
    return PhenotypeCall(
        module=module,
        gene=gene_def.gene,
        status=status,
        phenotype=phenotype,
        candidates=candidates,
        sites=evidence,
        phase_would_decide=phase_would_decide,
        structural_evidence=structural,
        alleles_considered=considered,
        alleles_not_assessable=not_assessable_alleles,
        unpaired_haplotypes=unpaired,
        drug_rows=drug_rows,
        compiler_warnings=[],
    )


def _drug_rows(diplotypes: list[dict]) -> list[DrugRow]:
    """Pharmacogenomic rows from the consistent diplotypes, one per (drug, clinical_context).

    The caller never picks a clinical setting — every distinct (drug, context) is carried so the
    report can render them side by side.
    """
    seen: set[tuple] = set()
    rows: list[DrugRow] = []
    for diplo in diplotypes:
        drug = diplo.get("drug")
        if drug in (None, ""):
            continue
        key = (drug, diplo.get("clinical_context"))
        if key in seen:
            continue
        seen.add(key)
        rows.append(
            DrugRow(
                drug=drug,
                response=diplo.get("response"),
                evidence_level=diplo.get("evidence_level"),
                recommendation_strength=diplo.get("recommendation_strength"),
                clinical_context=diplo.get("clinical_context"),
                direction=diplo.get("direction"),
                concise=diplo.get("conclusion_concise") or None,
            )
        )
    return rows


def call_phenotype_module(
    vcf_lf: pl.LazyFrame,
    module_name: str,
    info: ModuleInfo,
    context: RestorationContext,
    output_path: Path,
    dropped_calls: Optional[pl.LazyFrame] = None,
) -> tuple[Path, int]:
    """Call every gene of a phenotype module and write ``{module}_phenotypes.parquet``.

    Returns ``(path, n_called)`` where ``n_called`` is the number of genes whose status is ``called``.
    """
    with start_action(action_type="call_phenotype_module", module=module_name):
        definition = load_phenotype_definition(module_name, info)
        calls: list[PhenotypeCall] = []
        for gene, gene_def in definition.genes.items():
            # A gene none of whose positions could be read from the module (no reference letter stated at any)
            # has nothing to look up in the file; it is withheld by `call_gene` with the reason.
            evidence = gather_site_evidence(vcf_lf, gene_def, context, dropped_calls) if gene_def.site_meta else []
            structural = gather_structural_evidence(gene_def, context)
            call = call_gene(module_name, gene_def, evidence, structural, absent_untested=bool(context.chip_refused))
            call.compiler_warnings = definition.compiler_warnings
            calls.append(call)

        n_called = sum(1 for c in calls if c.status == "called")
        _write_calls(calls, output_path)
        return output_path, n_called


# The parquet schema is stated explicitly rather than inferred from the rows: polars infers a struct
# dtype per row from a dict, and a module with a `no_match` gene (empty `candidates`) beside a `called`
# one (populated `candidates`), or a `sites` list whose `observed` is null on one row and a list on
# another, gives per-row struct dtypes that will not unify into one column. Stating the schema also
# lets an empty module write typed-empty columns rather than a 0x0 frame.
_CANDIDATE_STRUCT = pl.Struct(
    {
        "haplotype_a": pl.String,
        "haplotype_b": pl.String,
        "phenotype": pl.String,
        "conclusion": pl.String,
        "conclusion_lay": pl.String,
        "conclusion_concise": pl.String,
        "direction": pl.String,
        "clin_sig": pl.String,
        "not_assessable": pl.Boolean,
        "activity_score": pl.Float64,
    }
)
_SITE_STRUCT = pl.Struct(
    {
        "rsid": pl.String,
        "chrom": pl.String,
        "start": pl.Int64,
        "ref": pl.String,
        "observed": pl.List(pl.String),
        "evidence": pl.String,
        "matched_by": pl.String,
        "restored_flank_bp": pl.Int64,
        "phased_alleles": pl.List(pl.String),
        "phase_set": pl.Int64,
        "dropped": pl.Struct({"ref": pl.String, "alt": pl.String, "qual": pl.Float64, "filter": pl.String,
                              "GT": pl.String, "GQ": pl.Int64, "DP": pl.Int64, "AD": pl.List(pl.Int64)}),
        "unread_reason": pl.String,
    }
)
_DRUG_STRUCT = pl.Struct(
    {
        "drug": pl.String,
        "response": pl.String,
        "evidence_level": pl.String,
        "recommendation_strength": pl.String,
        "clinical_context": pl.String,
        "direction": pl.String,
        "concise": pl.String,
    }
)
_STRUCTURAL_STRUCT = pl.Struct(
    {
        "haplotype": pl.String,
        "allele": pl.String,
        "chrom": pl.String,
        "start": pl.Int64,
        "end": pl.Int64,
        "calls_in_span": pl.Int64,
        "largest_gap_bp": pl.Int64,
        "hard_region_fraction": pl.Float64,
        "reading": pl.String,
        "reason": pl.String,
    }
)
PHENOTYPE_CALL_SCHEMA: dict[str, pl.DataType] = {
    "module": pl.String,
    "gene": pl.String,
    "status": pl.String,
    "phenotype": pl.String,
    "candidates": pl.List(_CANDIDATE_STRUCT),
    "sites": pl.List(_SITE_STRUCT),
    "phase_would_decide": pl.Boolean,
    "structural_evidence": pl.List(_STRUCTURAL_STRUCT),
    "alleles_considered": pl.List(pl.String),
    "alleles_not_assessable": pl.List(pl.String),
    "unpaired_haplotypes": pl.List(pl.String),
    "drug_rows": pl.List(_DRUG_STRUCT),
    "compiler_warnings": pl.List(pl.String),
    "undecided_sites": pl.List(pl.String),
    "definition_unread": pl.List(pl.String),
    "markers_seen": pl.List(pl.String),
    "open_medicines": pl.List(pl.String),
    "tested_change_found": pl.Boolean,
}


def _write_calls(calls: list[PhenotypeCall], output_path: Path) -> None:
    """One row per gene, with nested list/struct columns for candidates, sites and drug rows.

    An empty module (no genes) still writes a file with the right schema, so a reader never has to
    special-case "the parquet is missing" against "the module found nothing".
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)
    records = [c.model_dump() for c in calls]
    frame = pl.DataFrame(records, schema=PHENOTYPE_CALL_SCHEMA)
    frame.write_parquet(output_path)
