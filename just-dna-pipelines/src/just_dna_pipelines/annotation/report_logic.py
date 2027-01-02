"""
Report generation logic for annotation modules.

Reads annotated parquet files produced by the HF module annotation pipeline,
enriches them with annotations and studies data from HuggingFace,
and renders HTML reports using Jinja2 templates.
"""

import csv
import json
import math
import re
import urllib.parse
from datetime import date
from functools import partial
from pathlib import Path
from typing import Optional

import jinja2
import polars as pl
from eliot import log_message, start_action
from markupsafe import Markup, escape
from pydantic import BaseModel, Field
from just_dna_format.alleles import split_genotype
from just_dna_format.derive import clin_sig_from_booleans, direction_from_state
from just_dna_format.manifest import read_manifest
from just_dna_format.meta import parse_members
from just_dna_format.vocab import EFFECT_MEASURE_NULLS, RSID_PATTERN
from just_dna_format.vrs import normalize_chrom

from just_vcf.schema import CallsetType
from just_dna_pipelines.annotation import gene_inheritance
from just_dna_pipelines.annotation.age_risk import ages_view
from just_dna_pipelines.annotation.section_facts import SectionFacts, section_facts, with_readme
from just_dna_pipelines.annotation.condition_facts import condition_groups, one_copy_can_cause, sources_line, specific_finding
from just_dna_pipelines.annotation.action_steps import NO_DOSE_ADVICE, group_steps, medicine_steps, medicine_test_limits, open_step, place_steps, position_step, step_records
from just_dna_pipelines.annotation.medicine_answers import glance_words, medicine_answers, short_result
from just_dna_pipelines.annotation.hf_modules import (
    DISCOVERED_MODULES,
    AnnotationManifest,
    ModuleInfo,
    ModuleOutputMapping,
    ModuleTable,
    discover_hf_modules,
    discover_modules_from_source,
    has_pair_combiner,
    is_local_module_url,
    local_module_dir,
    module_readme_hash,
    module_kind,
    read_module_provenance,
    scan_module_table,
)
from just_dna_pipelines.annotation.module_icons import made_for, manifest_icon, module_icon, module_logo, section_icons
from just_dna_pipelines.annotation.module_prs import (
    ancestry_people,
    chip_rows,
    module_prs_for_report,
    requested_prs_rows,
    requested_score_views,
    saved_requested_rows,
    score_meaning,
    score_trait_ids,
)
from just_dna_pipelines.annotation.phenotype_caller import either_letters, load_phenotype_definition
from just_dna_pipelines.annotation.indel_spelling import FILE_ALT, FILE_REF, FILE_START
from just_dna_pipelines.annotation.restoration import (
    EVIDENCE_CALLED,
    EVIDENCE_COLUMN,
    EVIDENCE_RESTORED,
    FLANK_COLUMN,
    VCF_FACET_NAME,
    build_unknown,
    no_complete_genotype_expr,
    read_unread_sites,
    reference_genotype_expr,
    unread_sites_path,
)
from just_dna_pipelines.annotation.run_manifest import build_run_manifest, write_run_manifest
from just_dna_pipelines.annotation.score_chart import score_charts
from just_dna_pipelines.annotation.variant_biology import BADGE_GLOSSARY, allele_frequencies, frequencies_on_this_machine, apply_variant_biology, read_ahead
from just_dna_pipelines.annotation.variant_expression import GTEX_NOTICE, apply_variant_expression
from just_dna_pipelines.prs_files import PRS_CHECKPOINT_FILENAME, readable_rows
from just_dna_pipelines.sample_ancestry import ancestry_match, ancestry_text, sample_ancestry, usable_superpopulation
from just_dna_pipelines.annotation.ancestry_report import ancestry_cards, ancestry_models_view
from just_dna_pipelines.annotation.ancestry_words import FULL_ACCOUNT_URL
from just_dna_pipelines.input_formats import INPUT_FORMAT_KEY, format_by_id, input_kind_of_record
from just_dna_pipelines.species import HUMAN_ID, resolve_species, steps_off
from just_dna_pipelines.module_config import (
    MODULES_CONFIG,
    Source,
    build_display_names_dict,
    get_module_description,
    get_module_display_name,
)

ANNOTATION_REPORT_COLUMNS: tuple[str, ...] = ("gene", "category", "phenotype")
# How many rows a report table shows before the reader opens the rest. The template reads this
# for both the pre-collapsed markup and the inline JS constant, so the two cannot drift apart.
TABLE_PREVIEW_ROWS: int = 10
GENERIC_REPORT_TITLE = "Genomic Analysis Report"
# The privacy notice for an AI button lives in its tooltip, not beside it: an inline sentence dwarfs
# a 28 px icon and wrecks the layout, and the notice belongs to the action, so hover and screen
# readers (aria-label) carry it. The bottom "How to read this report" section explains it in full.
_AI_PRIVACY_NOTE = "Opens {provider} with a prompt containing your DNA letters at these positions; nothing is sent until you click."
_AI_PRIVACY_NOTE_ANIMAL = "Opens {provider} with a prompt containing this {animal}'s DNA letters at these positions; nothing is sent until you click."

AI_EXPLAIN_ASSISTANTS: tuple[tuple[str, str], ...] = (
    ("ChatGPT", "https://chatgpt.com/?q="),
    ("Claude", "https://claude.ai/new?q="),
    ("Perplexity", "https://www.perplexity.ai/search?q="),
    ("Grok", "https://grok.com/?q="),
)

# The web UI's "Local model" button, inserted into a report only while the backend serves it
# (just_dna_lite.local_llm). It reads the question from a sibling link's `q` parameter, so every base URL
# above must end in `?q=`; just-dna-pipelines/tests/test_report_logic.py holds that.
LOCAL_MODEL_EXPLAIN_SNIPPET: Path = Path(__file__).parent / "templates" / "local_model_explain.html"


def report_title_for_modules(module_names: list[str]) -> str:
    """Return a report-level title that does not imply an unrelated module.

    A single-module run can use that module's curated ``report_title``. A run
    containing several modules has no honest single-module title, so it uses a
    concise generic heading and keeps the full names on the module sections.
    """
    if len(module_names) == 1:
        return get_module_display_name(module_names[0])
    return GENERIC_REPORT_TITLE


def report_description_for_modules(module_names: list[str]) -> str:
    """Return the curated module description for a single-module report."""
    if len(module_names) == 1:
        return get_module_description(module_names[0])
    return (
        "What your DNA file shows for each of the modules you chose. Each section below is one "
        "module, with its results first and the evidence under More details."
    )


def report_filename_stem(module_names: list[str]) -> str:
    """Build a short, filesystem-safe stem from a single module's report title.

    At most two words are used so generated filenames stay easy to scan. Runs
    containing multiple modules deliberately use the neutral ``report`` stem.
    """
    if len(module_names) != 1:
        return "report"

    module_name = module_names[0]
    title_words = re.findall(r"[A-Za-z0-9]+", get_module_display_name(module_name))
    fallback_words = re.findall(r"[A-Za-z0-9]+", module_name)
    words = title_words or fallback_words
    return "_".join(word.lower() for word in words[:2]) or "report"


def _log_missing_module_table(module_name: str, table: ModuleTable, reason: str) -> None:
    """Log a non-fatal missing module table during report generation."""
    log_message(
        message_type="warning",
        action="missing_module_table_for_report",
        module=module_name,
        table=table.value,
        reason=reason,
    )


def _scan_optional_module_table(
    module_name: str,
    table: ModuleTable,
    module_info: Optional[ModuleInfo] = None,
) -> Optional[pl.LazyFrame]:
    """Scan a module table, returning None when optional report metadata is absent."""
    if module_info is not None:
        if table == ModuleTable.ANNOTATIONS and module_info.annotations_url is None:
            _log_missing_module_table(module_name, table, "module metadata has no annotations table")
            return None
        if table == ModuleTable.STUDIES and module_info.studies_url is None:
            _log_missing_module_table(module_name, table, "module metadata has no studies table")
            return None
        if table == ModuleTable.SOURCES and module_info.sources_url is None:
            _log_missing_module_table(module_name, table, "module metadata has no sources table")
            return None
        if table == ModuleTable.CONCORDANCE and module_info.concordance_url is None:
            _log_missing_module_table(
                module_name, table, "module metadata has no clin_sig_concordance table"
            )
            return None
        if table == ModuleTable.CLINICAL_ASSERTIONS and module_info.clinical_assertions_url is None:
            return None  # no assertion pass in the build: every module published so far
        if table == ModuleTable.PGS and module_info.pgs_url is None:
            return None  # the module declares no polygenic scores
        if table == ModuleTable.META and module_info.meta_url is None:
            return None  # no meta.csv: every module published before 0.8, not worth a warning
        if table == ModuleTable.META_RESOLVED and module_info.meta_resolved_url is None:
            return None

    try:
        return scan_module_table(module_name, table, module_info=module_info)
    except ValueError as exc:
        _log_missing_module_table(module_name, table, str(exc))
        return None


def _ensure_annotation_report_columns(df: pl.DataFrame) -> pl.DataFrame:
    """Ensure fallback report rows have nullable annotation metadata columns."""
    missing_columns = [
        pl.lit(None).cast(pl.String).alias(column)
        for column in ANNOTATION_REPORT_COLUMNS
        if column not in df.columns
    ]
    if not missing_columns:
        return df
    return df.with_columns(missing_columns)


def _annotated_rows(df: pl.DataFrame) -> pl.DataFrame:
    """Keep only rows that actually matched a module entry (were annotated).

    A match is marked by the module-annotation columns being populated after the
    annotation left-join — NOT by a non-null ``weight``. Weight-less modules
    (``superhuman``, the ClinVar gene panels ``cardio``/``cancer``/``pathogenic``)
    carry ``weight=None`` on every variant, so filtering on ``weight`` silently
    drops all of their matches and the report shows 0 annotated variants. Use the
    ``module`` name column (always set on a real match), falling back to
    ``conclusion``/``state`` and finally ``weight`` if those columns are absent.
    """
    return df.filter(_annotated_marker(df))


def _annotated_marker(df: pl.DataFrame) -> pl.Expr:
    """True on a row that matched a module entry (see `_annotated_rows`)."""
    for marker in ("module", "conclusion", "state"):
        if marker in df.columns:
            return pl.col(marker).is_not_null()
    return pl.col("weight").is_not_null()


def uncovered_calls(
    enriched: pl.DataFrame, module_name: str, module_info: Optional[ModuleInfo]
) -> list[dict]:
    """Called genotypes at a module's positions that the module has no entry for (RM14).

    The position join keeps a call whose genotype no authored row names (a `G/T` where the module
    writes `C/C`, `C/G`, `G/G`; an insertion at a SNV's position). It matched nothing, so it carried
    no text and the report left it out: the counts fell short of the run's with nothing said. It is
    shown as called and not covered, with the genotypes the module does describe there, and is never
    read as the nearest authored genotype. Inferred rows never land here: restoration writes only
    authored genotypes.
    """
    if EVIDENCE_COLUMN not in enriched.columns or not {"chrom", "start"} <= set(enriched.columns):
        return []
    calls = enriched.filter(~_annotated_marker(enriched) & (pl.col(EVIDENCE_COLUMN) == EVIDENCE_CALLED))
    if {"ref", "genotype"} <= set(calls.columns):
        # A reference genotype the file states (every other row of a chip export) is no version the module
        # failed to cover: it is the common version, counted in the section's coverage (`reference_genotype`),
        # never listed here. Listed, a chip's report held thousands of them per module.
        calls = calls.filter(~reference_genotype_expr())
    if calls.schema.get("genotype") == pl.List(pl.String):
        # An empty or half-empty genotype (`./.`, `./1`) is no call; coverage counts it as `no_reading`.
        calls = calls.filter(~no_complete_genotype_expr(calls.schema))
    if not calls.height:
        return []
    authored: dict[tuple[str, int], dict] = {}
    if module_info is not None and not module_info.texts_withheld:
        lead = scan_module_table(module_name, ModuleTable.LEAD, module_info=module_info)
        names = lead.collect_schema().names()
        if {"chrom", "start", "genotype"} <= set(names):
            keys = {(normalize_chrom(str(c)), s) for c, s in calls.select("chrom", "start").iter_rows()}
            # Narrowed by position before any contig is folded; the contig is compared after.
            rows = (
                lead.select("chrom", "start", *(c for c in ("rsid",) if c in names), "genotype")
                .filter(pl.col("start").is_in(sorted({s for _, s in keys})) & pl.col("chrom").is_not_null())
                .collect()
            )
            rows = rows.filter(pl.Series(
                [(normalize_chrom(str(c)), s) in keys for c, s in rows.select("chrom", "start").iter_rows()],
                dtype=pl.Boolean,
            ))
            for row in rows.iter_rows(named=True):
                entry = authored.setdefault(
                    (normalize_chrom(str(row["chrom"])), row["start"]), {"rsids": set(), "genotypes": set()}
                )
                if row.get("rsid"):
                    entry["rsids"].add(row["rsid"])
                if row["genotype"] is not None:
                    entry["genotypes"].add(_genotype_text(row["genotype"]))
    genes = _genes_by_rsid(module_name, module_info, {r for e in authored.values() for r in e["rsids"]})
    out: list[dict] = []
    for row in calls.sort("chrom", "start").iter_rows(named=True):
        key = (normalize_chrom(str(row["chrom"])), row["start"])
        entry = authored.get(key, {"rsids": set(), "genotypes": set()})
        rsids = sorted(entry["rsids"])
        out.append({
            "chrom": key[0],
            "start": row["start"],
            "rsids": rsids,
            "gene": ", ".join(sorted({genes[r] for r in rsids if genes.get(r)})),
            "genotype": _genotype_text(row.get("genotype")),
            "module_genotypes": sorted(entry["genotypes"]),
        })
    return out


def _genotype_text(genotype: object) -> str:
    """A genotype list (`["G", "T"]`) or string as the report writes it, `G/T`."""
    if genotype is None:
        return ""
    if isinstance(genotype, str):
        return genotype
    return "/".join(str(a) for a in genotype)


def _genes_by_rsid(module_name: str, module_info: Optional[ModuleInfo], rsids: set[str]) -> dict[str, str]:
    """rsID to gene from the module's annotations table, for the rsIDs asked; empty when it has none."""
    if not rsids:
        return {}
    annotations = _scan_optional_module_table(module_name, ModuleTable.ANNOTATIONS, module_info=module_info)
    if annotations is None or not {"rsid", "gene"} <= set(annotations.collect_schema().names()):
        return {}
    rows = (
        annotations.select("rsid", "gene")
        .filter(pl.col("rsid").is_in(sorted(rsids)) & pl.col("gene").is_not_null())
        .unique()
        .collect()
    )
    return {r["rsid"]: r["gene"] for r in rows.iter_rows(named=True)}


# Longevity pathway categories and their display metadata
LONGEVITY_CATEGORIES: dict[str, dict[str, str]] = {
    "lipids": {
        "title": "Genes involved in lipid transfer and lipid signaling",
        "description": (
            "Lipids play crucial roles in regulating aging and longevity. "
            "They are fundamental structural elements of cellular membranes, "
            "key molecules in energy metabolism, and act as signaling molecules. "
            "Lipid metabolism is not considered a separate longevity pathway, but genes "
            "that regulate lipid transfer, like APOE and CETP, show the strongest "
            "association with longevity."
        ),
    },
    "insulin": {
        "title": "Genes involved in the insulin/IGF-1 signaling pathway",
        "description": (
            "The insulin/insulin-like growth factor (IGF-1) signaling pathway is a key "
            "regulator of metabolism, growth, and aging. It has been extensively studied "
            "in various model organisms and is thought to play an important role in human "
            "aging and longevity. This pathway is also involved in glucose metabolism."
        ),
    },
    "antioxidant": {
        "title": "Genes involved in antioxidant defense",
        "description": (
            "Antioxidant defense plays an important role in the aging process and longevity. "
            "Oxidative stress, caused by an imbalance between reactive oxygen species (ROS) "
            "and the body's ability to neutralize them, is a major contributor to age-related "
            "diseases. The body's antioxidant enzymes (SOD, catalase, glutathione peroxidase) "
            "and non-enzymatic antioxidants (vitamins C and E, glutathione) work together "
            "to neutralize ROS."
        ),
    },
    "mitochondria": {
        "title": "Genes related to mitochondria function",
        "description": (
            "Mitochondria are the powerhouses of the cell, generating ATP for cellular processes. "
            "Mitochondrial dysfunction and increased oxidative stress are believed to play a role "
            "in aging and age-related diseases. Genes involved in mitochondrial function include "
            "UCP genes, respiratory chain genes, SIRT3, PGC1a, and others. They determine how "
            "well you are protected from oxidative stress and how effectively your cells generate energy."
        ),
    },
    "sirtuin": {
        "title": "Genes related to the sirtuin pathway",
        "description": (
            "The sirtuin genes (SIRT1-SIRT7) are involved in regulating DNA repair, metabolism, "
            "and stress response. Activation of sirtuins can increase lifespan in several model "
            "organisms. In humans, variations in SIRT genes have been associated with age-related "
            "diseases such as Alzheimer's, cardiovascular disease, and cancer."
        ),
    },
    "mtor": {
        "title": "Genes related to mTOR pathway",
        "description": (
            "mTOR (mechanistic target of rapamycin) is a protein kinase involved in growth, "
            "metabolism, and aging. While activation promotes cellular growth, chronic activation "
            "has been implicated in age-related diseases. Inhibition of the mTOR pathway can "
            "extend lifespan in mice, flies, and worms."
        ),
    },
    "tumor-suppressor": {
        "title": "Tumor-suppressor genes",
        "description": (
            "Tumor suppressor genes and cell cycle regulators play an important role in aging "
            "and age-related diseases, including cancer. TP53 regulates cellular senescence and "
            "prevents accumulation of damaged cells. CDK dysregulation has been implicated in "
            "cancer and neurodegenerative disorders."
        ),
    },
    "renin-angiotensin": {
        "title": "Genes of the renin-angiotensin system",
        "description": (
            "The renin-angiotensin system (RAS) regulates blood pressure, fluid balance, and "
            "electrolyte homeostasis. RAS influences aging through oxidative stress activation, "
            "inflammation, and cardiovascular disease. It is also implicated in insulin resistance "
            "and regulation of cellular senescence."
        ),
    },
    "heat-shock": {
        "title": "Heat-shock protein genes",
        "description": (
            "HSP (heat shock protein) genes encode chaperone proteins that protect cells from "
            "stress-induced damage. HSPs are involved in protein folding, DNA repair, and apoptosis. "
            "They may help protect cells from accumulated damage caused by stress and environmental factors."
        ),
    },
    "inflammation": {
        "title": "Inflammation and related pathways",
        "description": (
            "Chronic inflammation is a major contributor to aging. It is characterized by sustained "
            "activation of the immune system and release of pro-inflammatory molecules (cytokines, "
            "chemokines, ROS). Chronic inflammation can also activate mTOR and senescence-associated "
            "secretory phenotype (SASP), further exacerbating tissue damage."
        ),
    },
    "genome_maintenance": {
        "title": "Genome maintenance and post-transcriptional processes",
        "description": (
            "Genome maintenance prevents DNA damage and mutations that lead to age-related diseases. "
            "Post-transcriptional processes (RNA splicing, translation, decay) regulate gene expression "
            "to ensure proteins are produced at appropriate levels. Dysregulation of these processes "
            "can lead to shortened lifespans."
        ),
    },
    "other": {
        "title": "Other genes associated with longevity",
        "description": (
            "Although many longevity-associated genes can be classified into definite pathways, "
            "there are other genes that do not fall into these categories."
        ),
    },
}


def _weight_color(weight: float) -> str:
    """Return a CSS color for a weight value. Positive = green, negative = red."""
    if weight > 0:
        intensity = min(int(abs(weight) * 200), 200)
        return f"rgba(0, {100 + intensity}, 0, 0.3)"
    elif weight < 0:
        intensity = min(int(abs(weight) * 200), 200)
        return f"rgba({100 + intensity}, 0, 0, 0.3)"
    return "transparent"


def _effective_direction(
    direction: Optional[str], state: Optional[str], weight: Optional[float]
) -> str:
    """The 0.3 `direction` axis for a **parquet** row, robust across the format transition.

    Mirrors ``VariantRow.effective_direction`` (a Python-only accessor) for a row read from
    ``weights.parquet`` with SQL/polars: the authored ``direction`` column when it carries a value,
    else derived from the legacy ``state`` (+ ``weight`` sign) via the format's own pure leaf
    ``direction_from_state``. Legacy/0.5 modules leave ``direction`` empty and populate ``state``;
    format 1.0 drops ``state`` and populates ``direction`` — deriving here keeps a single code path
    correct in both eras. Returns a member of ``VALID_DIRECTIONS`` — {protective, risk, neutral,
    unknown, contested} since format 0.7 (RM150). ``contested`` means the sources disagree about
    the *sign*, where ``unknown`` means nobody assessed it: a finding and an absence, which used to
    share one member. It carries no benefit sign (``_variant_sign`` → 0, no colour) and can never be
    *derived* — no legacy ``state`` value means it — so a 0.5 artifact never reads it.
    """
    d = (direction or "").strip().lower()
    if d:
        return d
    return direction_from_state((state or "").strip().lower(), weight)


def _effective_clin_sig(
    clin_sig: Optional[str],
    pathogenic: Optional[bool],
    benign: Optional[bool],
    clinvar: Optional[bool],
) -> str:
    """The clinical-significance tier for a **parquet** row, across the format transition.

    The exact counterpart of ``_effective_direction``: the authored ``clin_sig`` column when it
    carries a value, else derived from the legacy ClinVar booleans via the format's own pure leaf
    ``clin_sig_from_booleans``. COMPILER.md is explicit that this fallback "lives in Python and does
    not travel with the parquet", so a polars-side consumer must apply it itself.

    Prefer the column and never round-trip through the booleans: the derivation is **one-way lossy**
    by construction — three booleans cannot express ``likely_pathogenic``. Our own ClinVar panels
    populate both, and reading the boolean collapsed 214,827 ``likely_pathogenic`` rows into the same
    rendering as 402,174 ``pathogenic`` ones. Returns "" when nothing can be established.
    """
    tier = (clin_sig or "").strip().lower()
    if tier:
        return tier
    return clin_sig_from_booleans(pathogenic, benign, clinvar) or ""


def _clin_sig_label(tier: str) -> str:
    """Human-readable form of a `clin_sig` tier ('likely_pathogenic' -> 'Likely pathogenic')."""
    if not tier:
        return ""
    return tier.replace("_", " ").capitalize()


def _variant_sign(
    weight: Optional[float], state: Optional[str], direction: Optional[str] = None
) -> int:
    """Benefit sign: +1 beneficial, -1 risk, 0 neutral/unknown.

    Prefers the numeric weight's sign (a weighted module states its own direction); when there is no
    weight (weight-less modules like superhuman / the ClinVar gene panels) falls back to the
    **effective direction** — the authored ``direction`` column, or ``state`` derived — so a
    protective variant reads as beneficial without a fabricated effect size, in both the 0.5 (state)
    and 1.0 (direction) schemas.
    """
    w = weight or 0.0
    if w > 0:
        return 1
    if w < 0:
        return -1
    d = _effective_direction(direction, state, weight)
    if d == "protective":
        return 1
    if d == "risk":
        return -1
    return 0


def _variant_color(
    weight: Optional[float], state: Optional[str], direction: Optional[str] = None
) -> str:
    """CSS color for a variant, weight-aware with an effective-direction fallback (see ``_variant_sign``)."""
    w = weight or 0.0
    if w != 0:
        return _weight_color(w)
    sign = _variant_sign(weight, state, direction)
    if sign > 0:
        return "rgba(0, 160, 0, 0.3)"  # protective — green
    if sign < 0:
        return "rgba(180, 0, 0, 0.3)"  # risk — red
    return "transparent"


# ClinPGx evidence tiers, strongest first. Anything unrecognised (including the empty string every
# non-pharmacogenomics module carries) ranks last.
_EVIDENCE_ORDER: tuple[str, ...] = ("1A", "1B", "2A", "2B", "3", "4")


def _evidence_rank(level: str | None) -> int:
    """Sort key for a ClinPGx evidence level: higher is stronger."""
    if not level:
        return 0
    normalized = level.strip().upper()
    if normalized not in _EVIDENCE_ORDER:
        return 0
    return len(_EVIDENCE_ORDER) - _EVIDENCE_ORDER.index(normalized)


#: A row the module marks as mattering in one sex, and how its *Higher risk* badge goes on. Said as a condition, never
#: worked out for the reader: the badge claimed a risk for a female that no study had shown (the model reviewer on
#: Dog traits' SLC3A1, 2026-12-29). A module that says it only in its text is not guessed at.
ONE_SEX_FLAGS: dict[str, str] = {"males_only": "in males", "females_only": "in females"}


def _flag_one_sex(flags: object) -> str:
    """"in males", "in females" from a row's `flags`, or "" when the module marks neither (or both)."""
    items = flags if isinstance(flags, (list, tuple)) else ([flags] if isinstance(flags, str) else [])
    said = {ONE_SEX_FLAGS[tag] for tag in items if tag in ONE_SEX_FLAGS}
    return said.pop() if len(said) == 1 else ""


def apply_sample_sex(variants: list[dict], sex: str) -> None:
    """Settle the rows a module marks for one sex by the sample's own (Anton, 2026-12-29: "if something is sex specific
    we show as red only the sex matches, otherwise it is just carrier for kids risks").

    ``sex`` is "male", "female" or "" (unknown: the badge keeps its condition, "Higher risk in males"). Where it matches,
    the row is an ordinary one. In the other sex it is never higher risk or protective: ``other_sex`` names whom it
    matters in, and it is a carrier result where the person's read genotype holds the studied version, which a man's
    mitochondrial DNA is not (it is not passed on). Call it on fresh rows, before anything is counted from them."""
    for v in variants:
        if not v.get("one_sex") or sex not in ("male", "female"):
            continue
        whom, v["one_sex"] = v["one_sex"].removeprefix("in "), ""
        if whom == f"{sex}s":
            continue
        v["other_sex"] = whom
        holds = (_variant_sign(v.get("weight"), v.get("state"), v.get("direction")) < 0 or (v.get("effect_copies") or 0) > 0)
        passed_on = not (sex == "male" and normalize_chrom(str(v.get("chrom") or "")) == "MT")
        v["carrier"] = bool(holds and passed_on and not v.get("restored") and not unmatched_to_reader(v))
        if v.get("clin_sig") in _PATHOGENIC_CLIN_SIG:   # At a glance lists it, with this in place of its inheritance
            v["inheritance"] = {**(v.get("inheritance") or {}), "kind": "other_sex", "tone": "carrier",
                                "label": "Carrier: matters for children" if v["carrier"] else f"Matters in {whom} only",
                                "hint": f"This result matters in {whom} only, so it is not a higher risk here."
                                        + (" It can be passed on to children." if v["carrier"] else "")}
        v["ai_explain_links"] = _build_variant_ai_links(v)


def _flag_tier(flags: object) -> str:
    """The module's evidence tier from a row's `tier:X` flag, or "" when it states none."""
    items = flags if isinstance(flags, (list, tuple)) else ([flags] if isinstance(flags, str) else [])
    for tag in items:
        if isinstance(tag, str) and tag.startswith("tier:") and tag[len("tier:"):].strip():
            return tag[len("tier:"):].strip()
    return ""


def module_places(module_name: str, module_info: Optional[ModuleInfo]) -> list[dict]:
    """Every placed position of a module's lead table, one record per position and `category`: ``chrom``, ``start``,
    ``rsid``, ``gene``, ``tier`` and ``category``, as the module states them; [] where they cannot be read.

    For the positions a comparison has no row at (`compare_report.unread_for_everyone`): no person's output names
    them, so only the module can."""
    if module_info is None:
        return []
    lead = scan_module_table(module_name, ModuleTable.LEAD, module_info=module_info)
    names = lead.collect_schema().names()
    if not {"chrom", "start"} <= set(names):
        return []
    if module_info.annotations_url:
        lead = _join_annotations(lead, scan_module_table(module_name, ModuleTable.ANNOTATIONS, module_info=module_info),
                                 module_name)
        names = lead.collect_schema().names()
    wanted = [c for c in ("chrom", "start", "rsid", "gene", "category", "flags") if c in names]
    rows = (lead.filter(pl.col("chrom").is_not_null() & pl.col("start").is_not_null())
            .select(wanted).unique().collect().sort("chrom", "start", *[c for c in ("rsid", "category") if c in wanted]))
    places: dict[tuple, dict] = {}
    animals = about_animals(module_info)
    for r in rows.iter_rows(named=True):
        tier = _flag_tier(r.get("flags"))
        key = (r["chrom"], r["start"], r.get("category") or "")
        place = places.setdefault(key, {"chrom": r["chrom"], "start": int(r["start"]), "rsid": r.get("rsid") or "",
                                        "gene": r.get("gene") or "", "tier": tier, "category": r.get("category") or ""})
        # Genotypes of one position may carry different tiers: the strongest stands for it.
        if tier and (not place["tier"] or _tier_rank(tier, animals) < _tier_rank(place["tier"], animals)):
            place["tier"] = tier
        place["gene"] = place["gene"] or r.get("gene") or ""
    return list(places.values())


#: The evidence letters of a module about animals, strongest first, in the module seat's words (2026-12-28). It is the one
#: ladder of the cat and dog modules, and it has no C.
ANIMAL_TIERS: dict[str, str] = {
    "F": "the change is shown to do something in the body (in the protein, in how the gene is used, or in an animal), "
         "and it travels with the trait in the animals studied",
    "S": "it travels with the trait in the animals studied, with the counts given, and holds in a second, separate group "
         "of animals",
    "A": "one study with its counts, and no second group",
    "B": "an association only, or no counts, or a comparison across breeds where the breed itself could explain it",
    "D": "contradicted by a later study",
}


def about_animals(module_info: Optional[ModuleInfo]) -> bool:
    """Whether a module is for a species other than human, whose tiers are `ANIMAL_TIERS`."""
    return bool(module_info and module_info.species and module_info.species != HUMAN_ID)


def _tier_rank(tier: str, animals: bool = False) -> tuple[int, str]:
    """Sort key for a module's own evidence tier, strongest first (RM14).

    Every curated module that flags tiers defines them in its README as S (where used), then A, B, C,
    each weaker than the one before (big_five, coronary, lipidmetabolism, sleep_rhythm_quirks,
    thrombophilia, vo2max). So a single letter sorts S first, then alphabetically; any other tier text
    after the letters, by its text; a row with no tier last. It orders rows within a module only and is
    never compared across modules, whose scales are their own.
    """
    if not tier:
        return (3, "")
    upper = tier.upper()
    if animals and upper == "F":
        return (-1, "")
    if upper == "S":
        return (0, "")
    if len(upper) == 1 and upper.isalpha():
        return (1, upper)
    return (2, tier)


_SLUG = re.compile(r"^[a-z0-9]+(?:_[a-z0-9]+)+$|^[a-z0-9]+$")


def category_words(category: str) -> str:
    """A category written as an identifier (`heart_vessels`) in words for a heading ("Heart vessels"); text
    already in words is kept as written (longevity-loci issue 9 point 6, option a: the report words a slug,
    as it does flags). No word table: a slug gains no words it does not have."""
    text = (category or "").strip()
    if not _SLUG.match(text):
        return text
    words = text.replace("_", " ")
    return words[:1].upper() + words[1:]


#: Why a check of a module did not run, in a reader's words (just-dna-curation's module seat, 2026-12-23): the
#: reasons are not the same absence. Nothing to compare against is the module's gap; nothing to check does not apply;
#: no key and no program (format 0.15) are about the author's computer, never a fault of the module.
SKIPPED_CHECK_WORDS: dict[str, str] = {
    "no_reference": "not run: there was no reference to compare against",
    "nothing_to_check": "does not apply: the module has nothing of this kind to check",
    "no_credential": "not run: the author's computer had no access key for the service this check asks",
    "no_client": "not run: the author's computer did not have the program this check needs",
}


def skipped_checks(module_dir: Optional[Path]) -> list[dict]:
    """The checks a module's own manifest says were skipped (`verification.checks[].skipped`), each with its name in
    words, why in a reader's words, the source it would have used and the manifest's own detail. [] for a module with
    no manifest on disk, or with none skipped: a module read from a remote source says nothing here, which the
    template words as not stated. A skipped check met the reader as nothing at all before (the curator's read of
    Bones, joints and pain 0.1.0, 2026-12-23)."""
    path = module_dir / "manifest.json" if module_dir is not None else None
    if path is None or not path.exists():
        return []
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return []
    checks = ((manifest.get("verification") or {}).get("checks") or []) if isinstance(manifest, dict) else []
    return [{"check": str(c.get("check") or "").replace("_", " "),
             "reason": str(c["skipped"]),
             "words": SKIPPED_CHECK_WORDS.get(str(c["skipped"]), f"not run ({str(c['skipped']).replace('_', ' ')})"),
             "source": str(c.get("source") or "").replace("_", " "),
             "detail": str(c.get("detail") or "")}
            for c in checks if isinstance(c, dict) and c.get("skipped")]


#: ClinPGx's level of evidence for a gene and drug pair, in words (Anton, 2026-12-23, of "Fluorouracil · evidence 1A":
#: "wtf is 1A?"). The label is what a reader meets; the code follows it in brackets, never alone.
PGX_EVIDENCE_WORDS: dict[str, tuple[str, str]] = {
    "1A": ("Guideline-backed", "A prescribing guideline or the drug's label says what to do for this gene and drug."),
    "1B": ("Strong evidence", "Found again in several independent studies; no prescribing guideline covers it yet."),
    "2A": ("Moderate evidence", "Moderate evidence, in a gene well known to change how medicines work."),
    "2B": ("Moderate evidence", "Found in more than one study, without the weight of the levels above."),
    "3": ("Weak evidence", "One study only, or studies that disagree."),
    "4": ("Not supported", "The studies so far do not support a link."),
}


def pgx_evidence_label(level: object) -> str:
    """"Guideline-backed (ClinPGx level 1A)" for a level ClinPGx defines; a level it does not is shown as written."""
    code = str(level or "").strip().upper()
    if not code:
        return ""
    words = PGX_EVIDENCE_WORDS.get(code)
    return f"{words[0]} (ClinPGx level {code})" if words else f"ClinPGx level {code}"


def pgx_evidence_hint(level: object) -> str:
    words = PGX_EVIDENCE_WORDS.get(str(level or "").strip().upper())
    return words[1] if words else ""


def group_by_category(variants: list[dict]) -> Optional[list[dict]]:
    """A multi-trait module's rows, one group per `annotations.category`, or None for one table.

    sleep_rhythm_quirks 1.0.2 names the trait in `category` (Napping, Insomnia, Handedness, ...), and
    one table of 364 rows mixing seven traits read as one list (RM14). Grouped only when two or more
    categories are stated. Groups keep the rows' order and come in the order of their first (strongest)
    row; rows with no category go last as "Other".
    """
    named = list(dict.fromkeys(v["category"] for v in variants if v.get("category")))
    if len(named) < 2:
        return None
    groups = [{"title": category_words(name), "category": name,
               "variants": [v for v in variants if v.get("category") == name]}
              for name in named]
    rest = [v for v in variants if not v.get("category")]
    if rest:
        groups.append({"title": "Other", "variants": rest})
    return groups


def _genotype_alleles(genotype: list[str] | str | None) -> list[str]:
    """Alleles of a genotype, from either representation, in the order they were written.

    ``weights.parquet`` stores a genotype as a list of alleles; the 0.4 table families
    (``pharm_variants`` and friends) store the authored string, e.g. ``"G/G"``. Both reach the
    report, and treating the string as a sequence of characters silently produced ``G///G`` and a
    zygosity read off the separator.

    **The string case delegates to ``just_dna_format.alleles.split_genotype``** — the format's single
    definition of the split, made public in 0.6 precisely because consumers were re-deriving it from
    prose and getting it wrong (S30: reimplemented twice, in opposite directions, with no failing run
    either time to say which was right). Ours was wrong in a third way: it split on ``/`` only, so a
    **phased** authored genotype came back as one allele — ``"A|G"`` → ``["A|G"]`` — and
    ``_zygosity`` then read it as a single-allele row and rendered no zygosity at all. Nothing we
    ship carries a phased genotype, so no test in the corpus could have caught it; that is exactly
    the argument for calling the leaf instead of keeping a copy.

    Never sorted, in either representation. Sorting belongs in ``_genotype_join_key``, which rebuilds
    the *authored* key, and nowhere else.
    """
    if genotype is None:
        return []
    if isinstance(genotype, str):
        return split_genotype(genotype)
    return list(genotype)


def _genotype_str(genotype: list[str] | str | None) -> str:
    """Format a genotype as a human-readable string like 'A/G'."""
    return "/".join(_genotype_alleles(genotype))


def _alt_alleles(alts: list[str] | str | None) -> list[str]:
    """The module's alternate alleles, whichever way its lead table spells them.

    **`alts` is not one dtype across the format, and assuming it is rendered nonsense.**
    `weights.parquet` stores `List(Utf8)`; `pharm_variants.parquet` and its 0.4 siblings are
    materialized verbatim from the authored CSV and keep a comma-joined `String` — measured `'A,C'`.
    A bare `"/".join(...)` over the string case iterates *characters*, so `'A,C'` rendered as
    **`'A/,/C'`**, both as "Module alternate alleles" in the report and inside the AI-prefill prompt
    the reader can send to a third party.

    It was unreachable before format 0.6, which is why no test caught it: the column did not exist
    on a 0.4 table, so `row.get("alts", [])` returned `[]` and rendered empty. Our own shipped
    `pharmgkb` is still a 0.5 artifact with no `alts` column at all, so this is latent here and goes
    live the moment that module is recompiled. Reported by just-module-creator, 2026-08-20.

    The asymmetry is not a compiler defect to wait out: retyping `alts` to `List(Utf8)` removes a
    column type, which Principle 3 reserves for 1.0. Splitting here is the answer for the whole 0.x
    line. Separators accepted are `,` (the authored spelling) and `|` (polars-bio's multi-allelic
    ALT separator, so a VCF-side value passed in reads correctly too).
    """
    if alts is None:
        return []
    if isinstance(alts, str):
        return [a for a in re.split(r"[,|]", alts) if a]
    return [str(a) for a in alts if a]


def _alt_str(alts: list[str] | str | None) -> str:
    """The module's alternate alleles as one display string, e.g. ``A/C``."""
    return "/".join(_alt_alleles(alts))


def _genotype_join_key(genotype: list[str] | str | None, phased: Optional[bool]) -> str:
    """Rebuild the **authored** genotype string from a weights row, for keying against a 0.6
    ``annotations.parquet``.

    The exact inverse of ``_genotype_alleles`` above (keep the two together — they are one
    round-trip), and the same rule ``reverse_module`` re-emits with (COMPILER.md § Reverse): phased
    keeps authored order joined by ``|``; unphased is sorted and joined by ``/``, because an
    unphased genotype names an unordered pair and the grammar requires the sorted spelling.

    Sorting is correct **here** and wrong in the engine's ``_normalize_lead_genotype``: this rebuilds
    the authored key the module itself wrote, whereas the engine matches a sample's call against the
    artifact's own representation and must not fold ``A|G`` and ``G|A`` together.
    """
    alleles = _genotype_alleles(genotype)
    if not alleles:
        return ""
    if phased:
        return "|".join(alleles)
    return "/".join(sorted(alleles))


def _zygosity(genotype: list[str] | str | None) -> str:
    """Determine zygosity from a genotype."""
    alleles = _genotype_alleles(genotype)
    if len(alleles) < 2:
        return ""
    return "hom" if alleles[0] == alleles[1] else "het"


def _effect_copies(genotype: list[str] | str | None, effect_allele: object) -> Optional[int]:
    """How many of the two copies carry the study's effect allele; None when either side is unknown.

    The maintainer, of the table's "same" / "different" column (2026-12-13): "Can we just give real
    values?" The count of the measured allele is the value a study's per-copy effect applies to.
    """
    allele = str(effect_allele or "").strip()
    alleles = _genotype_alleles(genotype)
    if not allele or len(alleles) != 2:
        return None
    return sum(1 for a in alleles if a == allele)


#: The ends of X that Y shares (GRCh38, 1-based), where a man has two copies like a woman.
_SHARED_X_ENDS = ((10_001, 2_781_479), (155_701_383, 156_030_895))


def x_pair(chrom: object, start: object, genotype: list[str] | str | None) -> bool:
    """Whether two equal letters may be one: a file writes a man's single X as two equal letters, so "2 of 2" is false
    for him (just-dna-curation found fourteen such module texts, 2026-12-26). The report does not know the reader's
    sex, so the page says both. Two different letters are two copies, and so is a place in the ends X shares with Y."""
    if not chrom or normalize_chrom(str(chrom)) != "X" or _zygosity(genotype) != "hom":
        return False
    return start is None or not any(low <= int(start) <= high for low, high in _SHARED_X_ENDS)


def _genotype_marks(genotype: list[str] | str | None, effect_allele: object) -> list[dict]:
    """The genotype as the table writes it (`_genotype_str`'s order and separator), allele by allele,
    each flagged when it is the effect allele; [] when no effect allele is named."""
    allele = str(effect_allele or "").strip()
    text = _genotype_str(genotype)
    if not allele or not text:
        return []
    sep = "|" if "|" in text else "/"
    return [{"allele": a, "effect": a == allele, "sep": sep} for a in text.split(sep)]


#: The compiler writes these to annotations.parquet only; `conclusion_concise` is a marked position's step (`action_steps`).
_ANNOTATION_FIELDS: tuple[str, ...] = ("gene", "category", "phenotype", "conclusion_concise")
_PATHOGENIC_CLIN_SIG = frozenset({"pathogenic", "likely_pathogenic"})
_GENOTYPE_KEY = "_genotype_join_key"


def _genotype_key_expr() -> pl.Expr:
    """Polars form of ``_genotype_join_key`` — see that function for why phased is not sorted."""
    return (
        pl.when(pl.col("phased").fill_null(False))
        .then(pl.col("genotype").list.join("|"))
        .otherwise(pl.col("genotype").list.sort().list.join("/"))
        .alias(_GENOTYPE_KEY)
    )


def _annotations_keying(
    weights_cols: list[str], annotations_cols: list[str], weights_schema: pl.Schema
) -> str:
    """Which key joins these two artifacts: ``genotype`` | ``variant_key`` | ``rsid``.

    Detected from the columns present rather than assumed, because three generations of artifact are
    in circulation at once: modules published on HuggingFace under 0.3 (rsid only), what we compile
    today under 0.5 (``variant_key``, no genotype), and 0.6 (``genotype``, per format RM80). The same
    style of detection ``reverse_module`` uses.
    """
    if (
        "genotype" in annotations_cols
        and "variant_key" in annotations_cols
        and "variant_key" in weights_cols
        and weights_schema.get("genotype") == pl.List(pl.String)
    ):
        return "genotype"
    if "variant_key" in annotations_cols and "variant_key" in weights_cols:
        return "variant_key"
    return "rsid"


def _join_annotations(
    weights_lf: pl.LazyFrame, annotations_lf: pl.LazyFrame, module_name: str
) -> pl.LazyFrame:
    """Attach gene/category/phenotype to the user's annotated rows **without inflating the count**.

    ``annotations.parquet`` has one row per *distinct annotation*, keyed
    ``(variant_key, conclusion, negatives)`` in 0.5 and gaining ``genotype`` in 0.6 (RM80). Joining
    it on ``rsid`` therefore fans a poly-effect variant out into one report row per annotation:
    measured at coronary 81 → 231 (x2.85), lipidmetabolism x2.73, vo2max x2.15, silently inflating
    ``total_variants`` and every count derived from it.

    The RM80 reply explicitly rejects deduplicating on ``variant_key`` as the general answer — a
    genuine poly-effect variant is one locus with two real annotations, so that dedup is "lossless
    only for as long as it happens to be". It is right only where the artifact offers no finer key,
    which is exactly the 0.5 era; where 0.6 states the genotype we key on it instead and keep both
    annotations of a variant that really has two.
    """
    weights_schema = weights_lf.collect_schema()
    weights_cols = weights_schema.names()
    ann_schema = annotations_lf.collect_schema()
    ann_cols = ann_schema.names()

    fields = [c for c in _ANNOTATION_FIELDS if c in ann_cols]
    keying = _annotations_keying(weights_cols, ann_cols, weights_schema)

    log_message(
        message_type="info",
        action="annotations_join_keying",
        module=module_name,
        keying=keying,
    )

    if keying == "genotype":
        right = annotations_lf.select("variant_key", "genotype", *fields).with_columns(
            pl.col("genotype").alias(_GENOTYPE_KEY)
        ).drop("genotype")
        return (
            weights_lf.with_columns(_genotype_key_expr())
            .join(right, on=["variant_key", _GENOTYPE_KEY], how="left", suffix="_ann")
            .drop(_GENOTYPE_KEY)
        )

    if keying == "variant_key":
        # No genotype to key on, so collapse the annotation rows to one per variant. The report
        # renders a single `conclusion` per row anyway; keeping the fan-out would double-count the
        # variant itself, which is the worse of the two losses.
        right = annotations_lf.select("variant_key", *fields).unique(
            subset=["variant_key"], keep="first"
        )
        return weights_lf.join(right, on="variant_key", how="left", suffix="_ann")

    right = annotations_lf.select("rsid", *fields).unique(subset=["rsid"], keep="first")
    return weights_lf.join(right, on="rsid", how="left", suffix="_ann")


_CONCORDANCE_COLUMN = "clin_sig_concordance"
_OPPOSED_COLUMN = "clin_sig_opposed"


def _join_concordance(
    weights_lf: pl.LazyFrame, concordance_lf: pl.LazyFrame, module_name: str
) -> pl.LazyFrame:
    """Attach the clinical-authority concordance verdict to each annotated row (format 0.7, RM130).

    ``clin_sig_concordance.parquet`` is keyed ``(variant_key, genotype)`` with the genotype spelled
    as ``variants.csv`` spells it, so the join key is the same authored string the 0.6 annotations
    join rebuilds through ``_genotype_key_expr``. Two columns come across: ``authority_concordance``
    (do the authorities agree *with each other* — ``discordant`` is the one the report badges) and
    ``opposed`` (does the disagreement cross the pathogenic/benign line). ``authored_position`` is
    deliberately not carried: it is a different axis (where the module sits) and the report already
    shows the module's own tier beside the badge.

    **Nothing here resolves the split.** No winner is read off ``authority_precedence`` — the format
    is explicit that the block is computed with by nothing — and ``unchecked`` renders nothing,
    because an authority that could not be consulted is not agreement.

    Skipped, with the rows left un-badged rather than the join guessed, when the lead table lacks
    anything ``_genotype_key_expr`` reads — ``variant_key``, a list ``genotype`` or ``phased``: a
    0.3/0.5 artifact has no concordance table to join anyway, and the predicate names every column
    the expression needs so a missing one is a logged skip rather than a ``ColumnNotFoundError``
    that fails the whole report for that module.
    """
    schema = weights_lf.collect_schema()
    names = set(schema.names())
    if (
        "variant_key" not in names
        or "phased" not in names
        or schema.get("genotype") != pl.List(pl.String)
    ):
        log_message(
            message_type="info",
            action="concordance_join_skipped",
            module=module_name,
            reason="lead table carries no variant_key + list genotype + phased to key on",
        )
        return weights_lf
    right = (
        concordance_lf.select(
            "variant_key",
            pl.col("genotype").alias(_GENOTYPE_KEY),
            pl.col("authority_concordance").alias(_CONCORDANCE_COLUMN),
            pl.col("opposed").alias(_OPPOSED_COLUMN),
        )
        .unique(subset=["variant_key", _GENOTYPE_KEY], keep="first")
    )
    return (
        weights_lf.with_columns(_genotype_key_expr())
        .join(right, on=["variant_key", _GENOTYPE_KEY], how="left")
        .drop(_GENOTYPE_KEY)
    )


_ASSERTIONS_COLUMN = "clinvar_assertions"
_ROW_INDEX = "__row"


def _join_clinical_assertions(
    weights_lf: pl.LazyFrame, assertions_lf: pl.LazyFrame, module_name: str
) -> pl.LazyFrame:
    """Attach ClinVar's records for each allele the sample carries at a row's position (format 0.6, RM25).

    ``clinical_assertions.parquet`` holds one row per (allele, ClinVar record): the call, the review
    status in ClinVar's words and its 0-4 star rating. It is joined on the position and allele
    (``chrom``, ``start``, ``ref``, an allele of the sample's genotype), never on ``variant_key``: the
    table keys by a coordinate id while a module compiled from rsIDs keys its rows by the rsID, so a key
    join would find nothing on exactly the published ClinVar modules. Every record for a carried allele
    comes across as a list; ``_best_assertion`` keeps the best-reviewed one making the row's own call,
    since showing another record's stars beside it would vouch for a call that record does not make.

    Skipped, rows left without stars, when the lead table lacks the coordinates or a list genotype.
    """
    schema = weights_lf.collect_schema()
    if not {"chrom", "start", "ref"} <= set(schema.names()) or schema.get("genotype") != pl.List(pl.String):
        log_message(
            message_type="info",
            action="clinical_assertions_join_skipped",
            module=module_name,
            reason="lead table carries no chrom/start/ref + list genotype to join on",
        )
        return weights_lf
    records = assertions_lf.select(
        pl.col("chrom").cast(pl.String),
        pl.col("start").cast(pl.Int64),
        pl.col("ref").cast(pl.String),
        pl.col("alt").cast(pl.String),
        pl.struct(
            pl.col("clin_sig").cast(pl.String),
            pl.col("review_stars").cast(pl.Int64),
            pl.col("review_status").cast(pl.String),
            pl.col("condition").cast(pl.String),
        ).alias("record"),
    ).filter(pl.col("record").struct.field("review_stars").is_not_null())
    indexed = weights_lf.with_row_index(_ROW_INDEX)
    carried = (
        indexed.select(
            _ROW_INDEX,
            pl.col("chrom").cast(pl.String),
            pl.col("start").cast(pl.Int64),
            pl.col("ref").cast(pl.String),
            pl.col("genotype").alias("alt"),
        )
        .explode("alt", empty_as_null=False)
        .unique()
        .join(records, on=["chrom", "start", "ref", "alt"], how="inner")
        .group_by(_ROW_INDEX)
        .agg(pl.col("record").alias(_ASSERTIONS_COLUMN))
    )
    return indexed.join(carried, on=_ROW_INDEX, how="left", maintain_order="left").drop(_ROW_INDEX)


#: ClinVar's review statuses in words, by star rating (ClinVar's own ladder).
_REVIEW_STARS_TEXT: dict[int, str] = {
    0: "no assertion criteria",
    1: "one submitter",
    2: "several submitters, no conflicts",
    3: "reviewed by an expert panel",
    4: "a practice guideline",
}


def _best_assertion(records: object, clin_sig: str) -> Optional[dict]:
    """The best-reviewed ClinVar record that makes the row's call, as the report shows it, else None.

    Ties on stars keep the first in (condition) order, so the choice is the same on every run."""
    if not clin_sig or not isinstance(records, list):
        return None
    matching = [r for r in records if isinstance(r, dict) and r.get("clin_sig") == clin_sig
                and r.get("review_stars") is not None]
    if not matching:
        return None
    best = sorted(matching, key=lambda r: (-int(r["review_stars"]), r.get("condition") or ""))[0]
    stars = int(best["review_stars"])
    return {
        "stars": stars,
        "stars_text": _REVIEW_STARS_TEXT.get(stars, ""),
        "review_status": (best.get("review_status") or "").replace("_", " "),
        "records": len(matching),
    }


#: What `meta_resolved.parquet` (format 0.8) contributes to a matched `variants` row.
_META_RESOLVED_COLUMNS: dict[str, str] = {
    "tier": "meta_tier",
    "age_of_action": "meta_age_of_action",
    "age_of_action_confidence": "meta_age_of_action_confidence",
    "tradeoff": "meta_tradeoff",
}


def _unscoped(lf: pl.LazyFrame) -> pl.LazyFrame:
    """The meta rows that apply to a report that conditions on neither sex nor drug.

    The format keys a scoped row by `(sex, drug)` and tells a consumer to look a target up with its
    own value on an axis it conditions on and `null` on one it does not (INTEGRATION_0_8 § 1.2.1). The
    report knows neither the sample's sex nor a drug, so it reads the `(null, null)` rows only: a row
    scoped to `female` or to one thiopurine says nothing about a reader the report cannot place there.
    """
    return lf.filter(pl.col("sex").is_null() & pl.col("drug").is_null())


def _join_meta_resolved(
    weights_lf: pl.LazyFrame, meta_resolved_lf: pl.LazyFrame, module_name: str
) -> pl.LazyFrame:
    """Attach the meta-table's per-row facts (format 0.8: `tier`, `age_of_action`, `tradeoff`).

    `meta_resolved.parquet` keys a `variants` target by `[variant_key, genotype]` in `variants.csv`'s
    spelling, the key `clin_sig_concordance` uses, so the join is the same `_genotype_key_expr`.
    `tradeoff` is true or null, never false; a column precedence withheld arrives null and renders
    nothing. Skipped, rows left bare, when the lead table carries nothing to key on (pre-0.6).
    """
    schema = weights_lf.collect_schema()
    names = set(schema.names())
    if "variant_key" not in names or "phased" not in names or schema.get("genotype") != pl.List(pl.String):
        log_message(
            message_type="info",
            action="meta_resolved_join_skipped",
            module=module_name,
            reason="lead table carries no variant_key + list genotype + phased to key on",
        )
        return weights_lf
    right = (
        _unscoped(meta_resolved_lf)
        .filter(pl.col("table") == "variants")
        .select(
            pl.col("key").list.get(0, null_on_oob=True).alias("variant_key"),
            pl.col("key").list.get(1, null_on_oob=True).alias(_GENOTYPE_KEY),
            *(pl.col(source).alias(target) for source, target in _META_RESOLVED_COLUMNS.items()),
        )
        .unique(subset=["variant_key", _GENOTYPE_KEY], keep="first", maintain_order=True)
    )
    return (
        weights_lf.with_columns(_genotype_key_expr())
        .join(right, on=["variant_key", _GENOTYPE_KEY], how="left", maintain_order="left")
        .drop(_GENOTYPE_KEY)
    )


def apply_meta_combinations(
    annotated: pl.DataFrame,
    module_name: str,
    module_info: Optional[ModuleInfo],
) -> tuple[pl.DataFrame, list[dict]]:
    """Replace member findings with the combination that names them (format 0.8, RM28).

    A `meta.parquet` row with `replaces` true states a finding about a combination of members. When
    **every** member matches this sample, the combination's finding is shown and the findings of the
    rows in its `matches` that this sample carries are not shown separately (they are named under the
    combination instead). A 0.7 reader shows the member findings, the accepted cost (§ 1.2.1); this is
    the reader the format asks for.

    Members are counted from the authored `members` cell (`parse_members`), never from `matches`, so a
    member that matched no module row (`meta_selector_matches_nothing`) can never be read as met. Only
    `variants` members are read here: a combination naming a diplotype, a pharm_variants row or an
    allele is left alone, its members' own findings shown and the skip logged, because this per-row
    report cannot tell whether the sample carries those (the phenotype caller reads them apart).

    Returns the rows to render and the combination findings for the template.
    """
    meta_lf = _scan_optional_module_table(module_name, ModuleTable.META, module_info=module_info)
    if meta_lf is None or annotated.height == 0:
        return annotated, []
    names = set(annotated.columns)
    if "variant_key" not in names or "phased" not in names or annotated.schema.get("genotype") != pl.List(pl.String):
        return annotated, []
    combinations = _unscoped(meta_lf).filter(pl.col("replaces")).collect()
    if combinations.height == 0:
        return annotated, []

    keyed = annotated.with_columns(_genotype_key_expr())
    carried = {
        (str(variant_key), str(genotype))
        for variant_key, genotype in keyed.select("variant_key", _GENOTYPE_KEY).iter_rows()
    }
    findings: list[dict] = []
    replaced: set[tuple[str, str]] = set()
    for row in combinations.iter_rows(named=True):
        matches = row.get("matches") or []
        tables = {match["table"] for match in matches}
        if tables - {"variants"}:
            log_message(
                message_type="info",
                action="meta_combination_not_assessed",
                module=module_name,
                members=row.get("members"),
                reason=f"names {sorted(tables - {'variants'})}, which this report cannot read per row",
            )
            continue
        member_count = len(parse_members(row["members"]))
        hits = [
            (int(match["member"]), str(match["key"][0]), str(match["key"][1]))
            for match in matches
            if len(match["key"]) >= 2 and (str(match["key"][0]), str(match["key"][1])) in carried
        ]
        if len({member for member, _, _ in hits}) < member_count:
            continue
        keys = sorted({(variant_key, genotype) for _, variant_key, genotype in hits})
        replaced.update(keys)
        findings.append({
            "members": row["members"],
            "conclusion": row.get("conclusion") or "",
            "direction": row.get("direction") or "",
            "negatives": row.get("negatives") or "",
            "tier": row.get("tier") or "",
            "age_of_action": row.get("age_of_action") or "",
            "trait_efo_id": row.get("trait_efo_id") or "",
            "pmid": row.get("pmid") or "",
            "doi": row.get("doi") or "",
            "withheld": list(row.get("withheld") or []),
            "replaces": [f"{variant_key} {genotype}" for variant_key, genotype in keys],
        })
    if not replaced:
        return annotated, findings
    replaced_frame = pl.DataFrame(
        {"variant_key": [vk for vk, _ in sorted(replaced)], _GENOTYPE_KEY: [gk for _, gk in sorted(replaced)]},
        schema={"variant_key": keyed.schema["variant_key"], _GENOTYPE_KEY: pl.String},
    )
    kept = keyed.join(
        replaced_frame, on=["variant_key", _GENOTYPE_KEY], how="anti", maintain_order="left"
    ).drop(_GENOTYPE_KEY)
    return kept, findings


#: The condition names inside a ClinVar panel's composed line ("ClinVar: pathogenic (2★) — A|B | genotype: ...").
_COMPOSED_CONDITIONS = r"^ClinVar: .*? — (.*) \| genotype: "


def load_annotated_weights(
    weights_parquet: Path,
    module_name: str,
    module_info: Optional[ModuleInfo] = None,
) -> pl.DataFrame:
    """
    Load annotated weights parquet and enrich with annotation metadata.

    Joins the user's annotated weights with the module's annotations table
    (which has gene, phenotype, category) and the studies table.

    The weights parquet has the actual rsid values in a column named
    ``rsid_{module_name}`` (the plain ``rsid`` column from the VCF is
    typically empty). We resolve the correct column and use it for the
    join against the annotations table.

    Args:
        weights_parquet: Path to the user's {module}_weights.parquet
        module_name: Name of the HF module
        module_info: Optional ModuleInfo for the module

    Returns:
        Enriched DataFrame with annotation and study data joined in.
    """
    with start_action(action_type="load_annotated_weights", module=module_name, path=str(weights_parquet)):
        weights_lf = pl.scan_parquet(weights_parquet)

        # The actual rsid values live in rsid_{module_name}, not the VCF rsid column.
        # Resolve the correct column name for joining.
        schema_cols = weights_lf.collect_schema().names()
        module_rsid_col = f"rsid_{module_name}"
        if module_rsid_col in schema_cols:
            # Rename module-specific rsid column to "rsid" for the join,
            # dropping the original empty rsid column first.
            weights_lf = weights_lf.drop("rsid").rename({module_rsid_col: "rsid"})

        # Load annotations table from the module. If a custom module was removed
        # or published without optional report metadata, keep the report usable.
        annotations_lf = _scan_optional_module_table(
            module_name,
            ModuleTable.ANNOTATIONS,
            module_info=module_info,
        )
        withheld = module_info is not None and module_info.texts_withheld
        if withheld and annotations_lf is not None:
            # The gene and the section stay; the result's wording is the installed build's, not this result's.
            annotations_lf = annotations_lf.drop("phenotype", strict=False)
        enriched = (
            weights_lf
            if annotations_lf is None
            else _join_annotations(weights_lf, annotations_lf, module_name)
        )
        if withheld and "phenotype" not in enriched.collect_schema().names() and "conclusion" in enriched.collect_schema().names():
            # A ClinVar panel's own line, kept with the result, names the conditions the inheritance label needs.
            enriched = enriched.with_columns(pl.col("conclusion").str.extract(_COMPOSED_CONDITIONS, 1).alias("phenotype"))
        # Independent of the annotations table: a module can carry a concordance record without
        # curated annotations, so this join is not nested under the one above.
        concordance_lf = _scan_optional_module_table(
            module_name, ModuleTable.CONCORDANCE, module_info=module_info
        )
        if concordance_lf is not None:
            enriched = _join_concordance(enriched, concordance_lf, module_name)
        assertions_lf = _scan_optional_module_table(
            module_name, ModuleTable.CLINICAL_ASSERTIONS, module_info=module_info
        )
        if assertions_lf is not None:
            enriched = _join_clinical_assertions(enriched, assertions_lf, module_name)
        meta_resolved_lf = _scan_optional_module_table(
            module_name, ModuleTable.META_RESOLVED, module_info=module_info
        )
        if meta_resolved_lf is not None:
            enriched = _join_meta_resolved(enriched, meta_resolved_lf, module_name)
        return _ensure_annotation_report_columns(enriched.collect())


_AUTHORED_AXES: tuple[str, ...] = (
    "effect_size",
    "effect_measure",
    "effect_allele",
    "stat_significance",
    "negatives",
    "trait_efo_id",
    "flags",
    "priority",
    "method",
    "population",
    "p_value",
)


# Flags in words: the format's reserved ones (`just_dna_format.spec.RESERVED_FLAGS`) and those the curated modules use.
# `flags` is an open list of curation metadata, so a token not worded here is never shown to a reader (logged instead):
# raw tokens such as `locus_overlap:` read as internal codes (just-dna-curation's lead, 2026-12-20; Anton's rule, no
# code a reader must decode).
_FLAG_WORDS: dict[str, str] = {
    "conditional": "depends on another variant or condition",
    "phased": "depends on which copy of the chromosome carries each allele",
    "pleiotropic": "affects more than one trait",
    "eur_only_evidence": "the evidence comes from studies of people of European ancestry only",
    "males_only": "matters in males only",
    "females_only": "matters in females only",
    "limited_panel": "the test reads only some of the places that define this result",
    "strand_unconfirmed": "which DNA strand the study wrote its allele on is not confirmed",
    "dosage_model_poor": "the study's per-copy model fits this variant poorly",
    "study_estimate_only": "the study's figure is given as the study gave it, and nothing is worked out for one person",
    # The model reviewer's wordings from the modules' vocabularies (2026-12-20), the curator to correct.
    "weak_evidence": "evidence for this finding is limited",
    "selection_on_same_data": "the same people were used to select the variant and estimate its effect, so the "
                              "estimate may be too large",
    "overlapping_signal": "nearby variants may reflect the same signal, so do not add their effects",
    # Big Five's, in just-dna-curation's curator's words (2026-12-21), written from what each marks in the rows.
    "replicated_earlier": "an earlier study reported this spot too, but the two studies share some of the same "
                          "people, so it is not an independent confirmation",
    "legacy_affective": "carried over from an earlier version of this module, where it was reported for worry, "
                        "loneliness, wellbeing or mood instability",
}
# `analysis:<value>` says whose data the number comes from (the curator, 2026-12-21); an unknown value is not worded.
_ANALYSIS_WORDS: dict[str, str] = {
    "EUR-like": "people of mainly European ancestry",
    "Transancestry": "people of several ancestries together",
    "AFR-like": "people of mainly African ancestry",
}
_FLAG_PREFIX_WORDS: dict[str, str] = {
    "tier:": "evidence tier {} (module's scale)",
    "also_in:": "also in the module {}",
    "locus_overlap:": "shares its stretch of DNA with {}",
}
_ANCESTRY_FLAG = "ancestry_specific:"


def _flag_target(value: str) -> str:
    """What a prefixed flag points at, in a reader's words: a variant as "the variant rs…", a module by its display
    name (statin 0.2.1 printed gut_liver_teeth; the model reviewer, 2026-12-20), anything else with spaces."""
    if RSID_PATTERN.fullmatch(value):
        return f"the variant {value}"
    # Never depends on which modules discovery found: the display name from modules.yaml, else the id humanized.
    return get_module_display_name(value)


def _flag_text(tag: str) -> str:
    """A flag in words, or "" for a token not worded here, which a reader never sees."""
    if tag in _FLAG_WORDS:
        return _FLAG_WORDS[tag]
    if tag.startswith(_ANCESTRY_FLAG) and len(tag) > len(_ANCESTRY_FLAG):
        codes = [c for c in re.split(r"[,;/ ]+|\bor\b", tag[len(_ANCESTRY_FLAG):]) if c.strip()]
        names = " or ".join(ancestry_text(c) for c in codes)
        return f"the evidence for this finding is specific to people of {names} ancestry"
    for prefix, words in _FLAG_PREFIX_WORDS.items():
        if tag.startswith(prefix) and len(tag) > len(prefix):
            return words.format(_flag_target(tag[len(prefix):]))
    prefix, _, value = tag.partition(":")
    if prefix == "analysis" and value in _ANALYSIS_WORDS:
        return f"measured in {_ANALYSIS_WORDS[value]}"
    if prefix == "in_lead_set" and value.count("/") == 1 and all(value.split("/")):
        trait, lead = value.split("/")
        return (f"part of a group of nearby spots the study counted together for {trait.replace('_', ' ')}; "
                f"the group's lead spot is {lead}")
    if prefix == "source_table_missing" and value:
        return (f"we could not reach the table that would confirm this spot's earlier result "
                f"({value.replace('_', ' ')}), so it is unconfirmed rather than contradicted")
    log_message(message_type="report:flag_not_worded", flag=tag)
    return ""


def _axis_text(axis: str, value: object) -> object:
    """An authored axis as display text: a list-valued one (`flags`, `trait_efo_id`) rendered as
    Python's list repr, `['tier:B', 'also_in:coronary']`, on about 1,700 rows of one report (RM14).

    `stat_significance` is the format's closed vocabulary (`just_dna_format.vocab.VALID_SIGNIFICANCE`),
    whose `unknown` means the author did not state it: shown, it printed "Statistical significance:
    unknown" on 18 rows of Longevity Map 2.1.0, so it renders nothing, as a placeholder direction does."""
    if value is None:
        return ""
    if axis == "stat_significance" and isinstance(value, str):
        return {"unknown": "", "not_significant": "not significant"}.get(value, value)
    if isinstance(value, (list, tuple)):
        items = [str(v) for v in value if v not in (None, "")]
        if axis == "flags":
            return "; ".join(w for w in (_flag_text(t) for t in items) if w)
        return ", ".join(items)
    return value


def _called(variants: list[dict]) -> list[dict]:
    """The rendered variants that were observed in the VCF, not inferred from an absent call.

    The header's net weight and its positive and negative counts are sums over these only. A restored
    row is the reference genotype inferred from silence; in one coronary 2.1.0 report such rows made
    about half the net weight (just-dna-curation's review, 2026-11-30, RM12), stating as measured a
    number that was mostly inference. They stay in the tables and in the *Inferred* count.
    """
    return [v for v in variants if not v.get("restored")]


def _restored_count(variant_groups) -> int:
    """How many rendered variants were inferred from an absent call rather than observed.

    Takes the built view models rather than the frame, so it counts exactly what the reader sees —
    the same reason ``total_weight`` is summed over the view model.
    """
    return sum(
        1 for group in variant_groups for v in group["variants"] if v.get("restored")
    )


# The sentences every assistant question repeats. Each is written once on the page (`shared_question_parts`), and a
# row's `data-q` holds a mark in its place (`with_shared_parts`): they were about 2 MB of a public genome's report
# (RM14 item 10). A question an assistant receives is unchanged.
_ASK_VARIANT = (
    "Explain this genomic annotation in plain, cautious language for research and "
    "informational use. Explain what the genotype may mean, but do not diagnose or "
    "recommend treatment. Distinguish association from causation, discuss uncertainty "
    "and population relevance"
)
_ASK_ONE_COPY = (
    "I carry one copy of this variant. Say whether the condition is usually inherited "
    "recessively, where one copy usually means carrier status, or dominantly, where one copy "
    "can be enough, and what that means for me and for children."
)
_ASK_SOURCES = (
    "Check current reliable sources, cite direct links, and say clearly when evidence "
    "is limited, conflicting, or not clinically actionable."
)
_ASK_GENE_RESULT = (
    "Explain this result from my DNA in plain language for someone without a science background, "
    "then add a short section for a professional. Explain how the versions of this gene combine "
    "into the result, what the result means in everyday life, any clear practical implications and "
    "interesting facts, and what a DNA file can and cannot tell compared with a lab test. Do not "
    "diagnose or recommend treatment."
)


# The same four for an animal's genome: about the animal, its breeding and a vet, and against reading its variants in a
# human database (Anton, 2026-12-27: "change the prompt generation in UI so it will actually generate dogs questions").
_ASK_ANIMAL_VARIANT = (
    "Explain this result from an animal's DNA in plain, cautious language for its owner. The species and the "
    "reference genome are named below. Explain what the genotype may mean for this animal, but do not diagnose or "
    "recommend treatment. Distinguish association from causation, discuss uncertainty and say in which breeds or "
    "populations it was studied"
)
_ASK_ANIMAL_ONE_COPY = (
    "The animal carries one copy of this variant. Say whether the condition is usually inherited recessively, where "
    "one copy usually means carrier status, or dominantly, where one copy can be enough, and what that means for the "
    "animal and for breeding from it."
)
_ASK_ANIMAL_SOURCES = (
    "Check current reliable sources about this species, such as OMIA (Online Mendelian Inheritance in Animals, "
    "https://omia.org) and published studies of its breeds, cite direct links, and say clearly when evidence is "
    "limited or conflicting. Do not look the position or identifier up in a human database: there it is another variant."
)
_ASK_ANIMAL_GENE_RESULT = (
    "Explain this result from an animal's DNA in plain language for its owner, then add a short section for a "
    "veterinarian or breeder. The species and the reference genome are named below. Explain how the versions of this "
    "gene combine into the result, what the result means for the animal, any clear practical implications and "
    "interesting facts, and what a DNA file can and cannot tell compared with a lab test. Do not diagnose or "
    "recommend treatment."
)


class AnimalGenome(BaseModel):
    """Whose genome a question to an assistant is about, when it is not a person's."""

    label: str = Field(description='The species in words: "dog (Canis lupus familiaris)"')
    common_name: str = Field(description='The everyday name: "dog"')
    reference_genome: str = Field("", description="The assembly the positions are on, empty when the run states none")

    def facts(self) -> list[str]:
        """The lines that say which genome a position belongs to."""
        return [f"- Species: {self.label}",
                *([f"- Reference genome: {self.reference_genome}"] if self.reference_genome else [])]


def shared_question_parts(animal: bool = False) -> list[str]:
    """The repeated sentences, URL-encoded as in a question; a part's place in the list is the number in its mark.
    A report is a person's or an animal's, never both, so each page holds one set."""
    parts = ((_ASK_ANIMAL_VARIANT, _ASK_ANIMAL_ONE_COPY, _ASK_ANIMAL_SOURCES, _ASK_ANIMAL_GENE_RESULT) if animal
             else (_ASK_VARIANT, _ASK_ONE_COPY, _ASK_SOURCES, _ASK_GENE_RESULT))
    return [urllib.parse.quote(part, safe="") for part in parts]


def with_shared_parts(question: str, animal: bool = False) -> str:
    """An encoded question with each repeated sentence replaced by its mark, `!` and a digit. Encoded text never
    holds a `!` (it is `%21`), so the page's `wholeQuestion` puts every sentence back exactly."""
    for i, part in enumerate(shared_question_parts(animal)):
        question = question.replace(part, f"!{i}")
    return question


def _place_words(variant: dict[str, object]) -> str:
    """A row's position in words, empty when it has none."""
    chrom, start = variant.get("chrom"), variant.get("start")
    return f"chromosome {chrom}, position {start}" if chrom and start else ""


def _build_variant_ai_prompt(variant: dict[str, object], animal: Optional[AnimalGenome] = None) -> str:
    """Build the cautious, evidence-oriented prompt shared by external assistants. For an animal it names the species,
    its reference genome and the position on it, and cites no human database."""
    fields = (
        *((("Position", _place_words(variant)),) if animal else ()),
        ("RSID", variant.get("rsid")),
        ("Gene", variant.get("gene")),
        # An inferred genotype is an assumption, and the prompt says so: a bare "My genotype: A/A"
        # reached the assistant as an observation (just-dna-curation's review, RM14 item 2).
        (f"The {animal.common_name}'s genotype" if animal else "My genotype", (
            f"{variant.get('genotype_str')} (inferred: no variant was called at this position, so the "
            "reference genotype is assumed; it was not read)"
            if variant.get("restored") and variant.get("genotype_str") else variant.get("genotype_str")
        )),
        ("Reference allele", variant.get("ref")),
        # Every ALT the variant record lists at the position, not the allele the study compared
        # (sleep_rhythm_quirks: "A/C/T" beside a conclusion about T against G; RM14). The study's
        # own allele follows as "Effect allele" where the module states it.
        ("Alternate alleles known at this position (from the module's variant record; not all were studied)",
         variant.get("alt")),
        ("Zygosity", (
            "hom (on the X chromosome: two copies, or one in a person with a single X, which a file also writes as "
            "two equal letters)" if variant.get("x_pair") else variant.get("zygosity")
        )),
        ("Module's result for this genotype", variant.get("phenotype")),
        ("Direction", variant.get("direction")),
        ("Whom it matters in", f"{variant['other_sex']} only, and this genome is of the other sex"
         if variant.get("other_sex") else None),
        ("Module weight", variant.get("weight") if variant.get("weight_shown", True) else None),
        ("Module conclusion", variant.get("conclusion")),
        ("ClinVar interpretation", variant.get("clin_sig_label")),
        ("Drug", variant.get("drug")),
        ("Drug response", variant.get("response")),
        ("Evidence level", variant.get("evidence_level")),
        ("Population", variant.get("population")),
        ("Effect size", variant.get("effect_size")),
        ("Effect measure", variant.get("effect_measure")),
        ("Effect allele (the allele the study counted)", variant.get("effect_allele")),
        ("p-value", variant.get("p_value")),
    )
    facts = [f"- {label}: {value}" for label, value in fields if value not in (None, "")]
    rsid = str(variant.get("rsid", ""))
    studies = variant.get("studies")
    if isinstance(studies, list):
        # Once each, in first-seen order: one paper often backs several study rows of one variant.
        pmids = list(dict.fromkeys(
            str(study.get("pmid"))
            for study in studies
            if isinstance(study, dict) and study.get("pmid")
        ))
        if pmids:
            facts.append(f"- Supporting PubMed IDs: {', '.join(pmids)}")

    return "\n".join(
        (
            (
                (_ASK_ANIMAL_VARIANT if animal else _ASK_VARIANT)
                + (
                    ", and explain that a module weight is not an absolute clinical risk."
                    if variant.get("weight_shown", True) else "."
                )
            ),
            *(
                ("", _ASK_ANIMAL_ONE_COPY if animal else _ASK_ONE_COPY)
                if variant.get("one_copy_pathogenic") else ()
            ),
            "",
            "Annotation:",
            *(animal.facts() if animal else ()),
            *facts,
            *(() if animal else (f"- dbSNP: https://www.ncbi.nlm.nih.gov/snp/{rsid}",)),
            "",
            _ASK_ANIMAL_SOURCES if animal else _ASK_SOURCES,
        )
    )


def _ai_privacy_note(provider: str, animal: Optional[AnimalGenome]) -> str:
    return (_AI_PRIVACY_NOTE_ANIMAL.format(provider=provider, animal=animal.common_name) if animal
            else _AI_PRIVACY_NOTE.format(provider=provider))


def _build_variant_ai_links(variant: dict[str, object], animal: Optional[AnimalGenome] = None) -> list[dict[str, str]]:
    """Return prompt-prefill links matching the four assistants used by PRS analysis.

    An animal's variant often has no rsID, so its question goes by position and its button by the gene."""
    subject = variant.get("rsid")
    if animal and _place_words(variant):
        gene = variant.get("gene")
        subject = subject or (f"this {gene} variant" if gene else f"the variant at {_place_words(variant)}")
    if not subject:
        return []
    encoded_prompt = urllib.parse.quote(_build_variant_ai_prompt(variant, animal), safe="")
    return [
        {
            "provider": provider.lower(),
            "label": f"Ask {provider} to explain {subject}. {_ai_privacy_note(provider, animal)}",
            "url": f"{base_url}{encoded_prompt}",
            # The page writes the question once per row (`data-q`) and each link only its base URL;
            # a script joins them when the link is used (RM14: four copies were 69% of a 41 MB report).
            "base": base_url,
            "q": encoded_prompt,
        }
        for provider, base_url in AI_EXPLAIN_ASSISTANTS
    ]


_EVIDENCE_WORDS = {
    "called": "read from the file",
    "restored_hom_ref": "not recorded; assumed to match the reference from nearby coverage",
    "no_call": "no data",
}


def _build_phenotype_ai_prompt(module_title: str, gene: dict, animal: Optional[AnimalGenome] = None) -> str:
    """The prompt an assistant gets for one phenotype result: the result, the rule's inputs, the ask.

    A combined result is explained differently from a single variant: the reader needs how the
    versions of the gene combine into the result, so the prompt carries every defining position as
    read (and how it was read) plus the possibilities when the file could not decide. It asks for the
    same plain, layered explanation our own text aims at (docs/REPORT_VOICE.md), and for the limits of
    reading this from a DNA file. An animal's names its species and reference genome instead of "my DNA" on GRCh38.
    """
    whose, build = (f"the {animal.common_name}'s", animal.reference_genome) if animal else ("my", "GRCh38")
    on_build = f"{build}, " if build else ""
    readings = gene.get("readings", [])
    one_label = len({r["phenotype"] for r in readings}) < len(readings)  # undecided pairs that share the label
    possible = "; ".join(f"{r['phenotype']} ({' or '.join(r['diplotypes'])})" if one_label else r["phenotype"] for r in readings)
    possible = f"; possible results: {possible}" if possible else ""
    status_words = {
        "called": f"Result: {gene.get('phenotype')}",
        "ambiguous": f"Result: not fully determined{possible}",
        "not_assessable": f"Result: could not be read from {whose} DNA file{possible}",
    }
    if gene.get("definition_unread"):
        # The fault is the module's, not the file's: its own description of the gene could not be applied.
        status_words["not_assessable"] = (
            f"Result: not decided. This is not about {whose} DNA file: the module's own definition of this gene could not "
            "be applied (" + "; ".join(gene["definition_unread"]) + "), so the app gives no result for it"
        )
    status_words |= {
        "no_match": f"Result: {whose} DNA shows a combination this module does not list",
    }
    sites = [
        f"- {s.get('rsid') or ''} (chr{s.get('chrom')}:{s.get('start')}, {on_build}reference {s.get('ref')}): "
        + (f"{'/'.join(s['observed'])}, " if s.get("observed") else "")
        + ("read too weakly to use" if s.get("evidence") == "no_call" and s.get("dropped")
           else _EVIDENCE_WORDS.get(s.get("evidence"), str(s.get("evidence"))))
        for s in gene.get("sites", [])
    ]
    # The page's own badge (`partly inferred: 3 of 10 positions assumed`), said beside the result: listed only per
    # position below, an assistant explained a partly assumed result as a read one.
    counts = positions_assumed(gene)
    basis = ""
    if counts["assumed"] and gene.get("status") in ("called", "ambiguous"):
        whole = counts["assumed"] == counts["positions"]
        basis = (f"How sure the reading is: {'inferred' if whole else 'partly inferred'}. {counts['assumed']} of "
                 f"{counts['positions']} positions are not listed in {'the' if animal else 'my'} file and were taken as the usual (reference) "
                 "letters, not read. Say this in the explanation.")
    explanation = ""
    if gene.get("status") == "called":
        # Sentences the settings share are said once, as on the page.
        parts = gene.get("conclusion_parts") or factor_conclusions(
            [c for r in readings if r["phenotype"] == gene.get("phenotype") for c in r["conclusions"]])
        own_for = parts.get("own_for") or [""] * len(parts["own"])
        said = [" ".join([c, *uses]) for c, uses in zip(parts["own"], parts.get("own_points") or [[]] * len(parts["own"]))]
        own = [f"If the gene versions are {w}: {c}" if w else c for w, c in zip(own_for, said)]
        fits = [f"The file fits {parts['fits']} pairs of gene versions with this same result and cannot tell them apart."
                ] if parts.get("fits") else []
        explanation = " ".join(parts["lead"] + fits + own + parts["tail"])
    lines = [
        _ASK_ANIMAL_GENE_RESULT if animal else _ASK_GENE_RESULT,
        "",
        *((*animal.facts(), "") if animal else ()),
        f"Module: {module_title}",
        f"Gene: {gene.get('gene')}",
        status_words.get(gene.get("status"), f"Result status: {gene.get('status')}"),
    ]
    if basis:
        lines.append(basis)
    if explanation:
        lines.append(f"The module's explanation: {explanation}")
    lines += ["", f"Positions read from {whose} DNA file:", *sites, "",
              _ASK_ANIMAL_SOURCES if animal else
              "Check current reliable sources, cite direct links, and say clearly where evidence is limited."]
    return "\n".join(lines)


def _build_phenotype_ai_links(module_title: str, gene: dict, animal: Optional[AnimalGenome] = None) -> list[dict[str, str]]:
    """Prompt-prefill links for one phenotype card, the same four assistants as a variant row."""
    encoded_prompt = urllib.parse.quote(_build_phenotype_ai_prompt(module_title, gene, animal), safe="")
    topic = gene.get("phenotype") if gene.get("status") == "called" else gene.get("topic") or gene.get("gene")
    return [
        {
            "provider": provider.lower(),
            "label": f"Ask {provider} to explain: {topic}. {_ai_privacy_note(provider, animal)}",
            "url": f"{base_url}{encoded_prompt}",
            # The page writes the question once per row (`data-q`) and each link only its base URL;
            # a script joins them when the link is used (RM14: four copies were 69% of a 41 MB report).
            "base": base_url,
            "q": encoded_prompt,
        }
        for provider, base_url in AI_EXPLAIN_ASSISTANTS
    ]


_EVALUATIVE_DIRECTIONS = frozenset({"protective", "risk"})


_PRIORITY_RANK = {"high": 0, "medium": 1, "low": 2}


def unmatched_to_reader(variant: dict) -> bool:
    """Whether the row's effect cell says the study's version cannot be matched to the reader's: the module marks
    the allele's strand unconfirmed, or states a usable size with no allele to count (`_study_estimate`'s own
    test, so the badge and the cell never disagree)."""
    if variant.get("no_bar") == "strand_unconfirmed":
        return True
    return not str(variant.get("effect_allele") or "").strip() and _effect_per_copy(variant) is not None


def _reader_sign(variant: dict) -> int:
    """`_variant_sign` for a row as the reader meets it: 0 where the study's version cannot be matched to theirs.
    Such a row said "No effect is shown for you" under a red *Higher risk* badge, was counted among the higher-risk
    results and listed in their chips: an unknown shown as a yes (the module seat's review of Bones, joints and
    pain, 2026-12-23: 13 rows on Anton's report, 11 on Livia's). 0 too for a carrier result, which concerns a
    person's children and has a mark of its own (`gene_inheritance`), and for one that matters in the other sex only
    (`apply_sample_sex`)."""
    if unmatched_to_reader(variant) or variant.get("carrier") or variant.get("susceptibility") or variant.get("other_sex"):
        return 0
    return _variant_sign(variant.get("weight"), variant.get("state"), variant.get("direction"))


def apply_risk_order(variants: list[dict], directional: bool, module_name: str) -> list[dict]:
    """Mark the read rows the section counts as higher risk, put them first, and return them (issue 46).

    The maintainer, 2026-12-20, of Livia's thrombophilia report: "highlight stuff with red which are high risk
    and we should give them first". A row is higher risk by the rule the summary card counts with
    (`_variant_sign` < 0 on a read row of a directional module), so every counted row is marked and listed;
    lower-risk rows follow, then the rest, each by `priority` (high first). The sort is stable, so the order
    within each class is the one already set. Inferred rows are never marked, and stay after the read ones.
    Each marked row gets an anchor the summary card and the report's list link to.
    """
    for v in variants:
        v.pop("risk_anchor", None)      # from an earlier pass, before another section's rows settled this one
        sign = _reader_sign(v) if directional and not v.get("restored") else 0
        v["higher_risk"] = sign < 0
        v["lower_risk"] = sign > 0
    variants.sort(key=lambda v: (bool(v.get("restored")), 0 if v["higher_risk"] else 1 if v.get("carrier") else 2 if v["lower_risk"] else 3,
                                 _PRIORITY_RANK.get(str(v.get("priority") or "").lower(), 3)))
    risky = [v for v in variants if v["higher_risk"]]
    for n, v in enumerate(risky, 1):
        v["risk_anchor"] = f"risk-{_SLUG_SAFE.sub('-', module_name)}-{n}"
    set_row_anchors(variants, module_name)
    return risky


#: From this share of chromosomes in gnomAD's genomes on, a change listed only as a susceptibility is no "higher risk".
COMMON_SUSCEPTIBILITY = 0.05
#: A ClinVar call with this many review stars keeps its mark, however common the change (the model reviewer, 2026-12-28).
WELL_REVIEWED_STARS = 2
_CONCLUSION_STARS = re.compile(r"^ClinVar: [^(|]*\((\d)★\)")


#: How the check of a susceptibility's frequency went, on a row that keeps its mark.
_FREQUENCY_CHECK_TEXT = {
    "not_run": "Not checked: the gnomAD frequency files are not on this machine. ClinVar lists this change only as a "
               "susceptibility, so a report made with those files could show it without the higher-risk mark.",
    "no_figure": "gnomAD gives no figure for this exact change, so its mark follows ClinVar's call.",
    "below_cutoff": "Uncommon: {share} copies of this place in the DNA carry it (gnomAD), so its mark follows "
                    "ClinVar's call.",
}


def _copies_in_100(share: float) -> str:
    """A share of chromosomes in words that never read the same on both sides of the cutoff (4.99 % and 5.01 % both
    said "about 5 in 100", with different marks: the model reviewer, 2026-12-28)."""
    cutoff = COMMON_SUSCEPTIBILITY * 100
    if abs(share * 100 - cutoff) < 0.5:
        return f"at least {cutoff:.0f} in 100" if share >= COMMON_SUSCEPTIBILITY else f"just under {cutoff:.0f} in 100"
    return f"about {share * 100:.0f} in 100" if share * 100 >= 1 else "fewer than 1 in 100"


def _review_stars(variant: dict) -> int:
    """ClinVar's review stars for a row: its assertion record's, else those its ClinVar panel wrote into the result."""
    review = variant.get("clinvar_review")
    if review:
        return int(review["stars"])
    written = _CONCLUSION_STARS.match(variant.get("conclusion") or "")
    return int(written.group(1)) if written else 0


def apply_common_susceptibilities(variants: list[dict], ensembl_cache: Optional[Path] = None) -> list[dict]:
    """Mark the read (likely) pathogenic rows whose conditions are all susceptibilities and whose exact change is
    common, and return them: "Linked to susceptibility", outside the higher-risk count (the lead, 2026-12-28, of IL10
    rs1800896, 40 % of chromosomes, standing in red beside disease findings).

    The names alone cannot decide it: ClinVar also writes "Breast-ovarian cancer, familial, susceptibility to, 1", on
    892 variants of BRCA1 and 1,003 of BRCA2, 491 of them with one review star, as IL10 has. The mark comes from ClinVar's
    call; a frequency can only take it away, so a change with no figure on this machine keeps it, as does one whose
    call is well reviewed (`WELL_REVIEWED_STARS`). Every changed letter the person carries has to be common. ClinVar's
    own call stays on the row either way; and a row asked about says how the check went (`frequency_check`), since the
    same record can be red on a machine without the frequency files (the model reviewer, 2026-12-28)."""
    asked: list[tuple[dict, list[tuple]]] = []
    for v in variants:
        names = _conditions(v)
        if (v.get("restored") or v.get("clin_sig") not in _PATHOGENIC_CLIN_SIG or not names or not v.get("ref")
                or _review_stars(v) >= WELL_REVIEWED_STARS
                or not v.get("chrom") or not v.get("start") or not all("susceptibility" in n.lower() for n in names)):
            continue
        carried = sorted({a for a in re.split(r"[/|]", v["genotype_str"]) if a and a != v["ref"]})
        if carried:
            asked.append((v, [(normalize_chrom(str(v["chrom"])), int(v["start"]), str(v["ref"]), a) for a in carried]))
    known = allele_frequencies([locus for _, loci in asked for locus in loci], ensembl_cache) if asked else {}
    checked = bool(asked) and frequencies_on_this_machine(ensembl_cache)
    marked = []
    for v, loci in asked:
        share = min(known.get(locus, 0.0) for locus in loci)
        if share < COMMON_SUSCEPTIBILITY:
            found = all(locus in known for locus in loci)
            state = "below_cutoff" if found else "no_figure" if checked else "not_run"
            v["frequency_check"] = {"state": state, "text": _FREQUENCY_CHECK_TEXT[state].format(share=_copies_in_100(share))}
            continue
        v["frequency_check"] = {"state": "common", "text": ""}
        hint = (f"ClinVar lists this change only as a susceptibility, and it is common: {_copies_in_100(share)} "
                "copies of this place in the DNA carry it (gnomAD). It is not counted among the higher-risk results.")
        v["susceptibility"] = {"share": share, "hint": hint}
        v["carrier"] = False
        v["inheritance"] = {**v["inheritance"], "label": "Linked to susceptibility", "hint": hint,
                            "kind": "susceptibility", "tone": "susceptibility"}
        marked.append(v)
    return marked


def set_row_anchors(variants: list[dict], module_name: str) -> None:
    """Every row's own address (`row_anchor`), so At a glance can link each result to its row (Livia, 2026-12-24:
    "for all variants in that table"). Built from the module and the variant's key, never from its place in the
    table, so the same variant has the same address in every person's report; a second row of one variant (a
    module with several traits at one position) gets a number after it. A higher-risk row keeps its `risk_anchor`
    as its id, and `row_target` is the id a link should name."""
    seen: dict[str, int] = {}
    for v in variants:
        key = str(v.get("merge_key") or v.get("variant_key") or v.get("rsid") or v.get("gene") or "row")
        base = f"row-{_SLUG_SAFE.sub('-', module_name)}-{_SLUG_SAFE.sub('-', key)}"
        seen[base] = seen.get(base, 0) + 1
        v["row_anchor"] = base if seen[base] == 1 else f"{base}-{seen[base]}"
        v["row_target"] = v.get("risk_anchor") or v["row_anchor"]


_SLUG_SAFE = re.compile(r"[^A-Za-z0-9_-]+")


def module_is_directional(module_name: str, module_info: Optional[ModuleInfo]) -> Optional[bool]:
    """Whether any row of a module's lead table has a good/bad direction; None when it cannot be read."""
    directions = module_directions(module_name, module_info)
    return None if directions is None else bool(directions)


def module_directions(module_name: str, module_info: Optional[ModuleInfo]) -> Optional[frozenset[str]]:
    """The good/bad directions (``protective``, ``risk``) some row of a module's lead table has; None when it
    cannot be read. A module marking only ``protective`` (lactase persistence) is never counted in risk words
    (just-dna-curation's model reviewer, 2026-12-18: "avoid risk labels on persistence").

    A property of the **module**, never of the rows one person matched: a lactose module marks its
    persistence rows ``protective``, and a reader who matched only its neutral rows is still reading a
    module with a direction. The effective direction is computed per distinct (direction, state, weight
    sign) combination, which is a handful of rows even for a large module.
    """
    if module_info is None:
        return None
    lf = scan_module_table(module_name, ModuleTable.LEAD, module_info=module_info)
    names = lf.collect_schema().names()
    cols = [pl.col(c).cast(pl.String) if c != "weight" else pl.col(c).sign().alias(c) for c in ("direction", "state", "weight") if c in names]
    if not cols:
        return frozenset()
    combos = lf.select(cols).unique().collect()
    effective = {_effective_direction(row.get("direction"), row.get("state"), row.get("weight"))
                 for row in combos.iter_rows(named=True)}
    return frozenset(effective & _EVALUATIVE_DIRECTIONS)


_CLIN_SIG_INPUTS: tuple[str, ...] = ("clin_sig", "pathogenic", "benign", "clinvar")


def clinvar_panel_positions(module_name: str, module_info: Optional[ModuleInfo]) -> Optional[int]:
    """How many distinct positions a module's lead table lists as (likely) pathogenic; None if unreadable.

    A module property, like `module_is_directional`: 0 for a module that is not a ClinVar panel. An
    empty ClinVar section said only "No annotated variants were found", which reads as an all-clear;
    with this it says how many disease-causing variants it looked for and what a file of this kind
    cannot show (RM14 item 6). The effective `clin_sig` is settled per distinct input combination.
    """
    if module_info is None:
        return None
    lf = scan_module_table(module_name, ModuleTable.LEAD, module_info=module_info)
    names = lf.collect_schema().names()
    inputs = [c for c in _CLIN_SIG_INPUTS if c in names]
    if not inputs or not {"chrom", "start"} <= set(names):
        return 0
    combos = lf.select(inputs).unique().collect()
    pathogenic = combos.filter(pl.Series([
        _effective_clin_sig(*(row.get(c) for c in _CLIN_SIG_INPUTS)) in _PATHOGENIC_CLIN_SIG
        for row in combos.iter_rows(named=True)
    ], dtype=pl.Boolean))
    if not pathogenic.height:
        return 0
    return (
        lf.join(pathogenic.lazy(), on=inputs, how="semi", nulls_equal=True)
        .filter(pl.col("chrom").is_not_null() & pl.col("start").is_not_null())
        .select("chrom", "start").unique().collect().height
    )


def module_authors_weights(module_name: str, module_info: Optional[ModuleInfo]) -> Optional[bool]:
    """Whether any row of a module's lead table authors a non-zero weight; None when it cannot be read.

    A module property, like `module_is_directional`. A module that authors no weights (Longevity Map
    2.0.0: `weighting.scale: none`, ranked by evidence tier instead) has no Net weight to report, and a
    "Net weight 0.0" box reads as a measured balance. `manifest.weighting` says so in free text that is
    never parsed, so the rows are asked instead.
    """
    if module_info is None:
        return None
    lf = scan_module_table(module_name, ModuleTable.LEAD, module_info=module_info)
    if "weight" not in lf.collect_schema().names():
        return False
    return lf.filter(pl.col("weight").is_not_null() & (pl.col("weight") != 0)).limit(1).collect().height > 0


def _authors_weights(variants: list[dict], module_weighted: Optional[bool], module_info: Optional[ModuleInfo] = None) -> bool:
    """Whether the header shows *Net weight*: the module authors weights and states their scale.

    Authors weights: `module_authors_weights` when the module could be read, else the rows at hand.
    States the scale: `manifest.weighting` is present (`read_module_provenance`). Absent means
    unstated, never comparable (CLAUDE.md, "manifest.weighting"); a sum of unstated units was the
    first big number of Longevity Map's report, and both independent readings of the public genomes'
    reports asked for it to go (RM14). A mixed-scale module is not told apart here: the weighting is
    free text and never parsed.
    """
    authored = module_weighted if module_weighted is not None else any(v.get("weight") for v in variants)
    if not authored or module_info is None:
        return authored
    return read_module_provenance(module_info)[2] is not None


def apply_weight_visibility(variants: list[dict], module_weighted: Optional[bool]) -> bool:
    """Whether rows show their weight; blanks it, and drops it from the AI prompts, when they do not.

    A module that authors no weights (Big Five 3.0.0, Longevity Map 2.0.0: `weighting.scale: none`)
    reaches the view model with every weight 0.0, and a "0.0" cell reads as "no effect"; the AI
    prompt was told "Module weight: 0.0" too (just-dna-curation's review of Big Five 3.0.0,
    2026-11-30). ``module_weighted`` from :func:`module_authors_weights`, else the rows at hand.
    """
    weighted = module_weighted if module_weighted is not None else any(v.get("weight") for v in variants)
    if not weighted:
        for v in variants:
            v["weight_shown"] = False
            v["weight_color"] = "transparent"
            v["ai_explain_links"] = _build_variant_ai_links(v)
    return weighted


def apply_directionality(variants: list[dict], module_directional: Optional[bool] = None) -> bool:
    """Whether a module's results have a good/bad direction; strips the colouring when they do not.

    ``weight`` is signed and the report used to read the sign as benefit: counted as Positive or
    Negative and coloured green or red. That is only true when the module says so. A trait module
    (personality, taste, aggression) signs its weights by "more of the trait" and marks every row's
    ``direction`` ``unknown`` or ``neutral``, so neither end is better, and colouring it told a reader
    that one personality is good. A module counts as evaluative when at least one of its rows has an
    effective direction (authored, or derived from the legacy ``state``) of ``protective`` or ``risk``:
    ``module_directional`` from :func:`module_is_directional` when the module could be read, else the
    rows at hand. Otherwise its weights keep their numbers and lose their colour, and the template
    drops the Positive / Negative / Net weight boxes.

    Such a module's rows also lose their ``direction`` (``neutral`` or ``unknown`` on every row, often
    derived from the legacy ``state``), which the detail panel and the AI prompt showed as "Direction:
    Neutral" while the row's prose said which way the trait moves (just-dna-curation's review of
    sleep_rhythm_quirks 1.0.0, 2026-11-30). ``contested`` stays: it is a finding, not a placeholder.
    """
    directional = module_directional if module_directional is not None else any(
        v["direction"] in _EVALUATIVE_DIRECTIONS for v in variants
    )
    if not directional:
        for v in variants:
            v["weight_color"] = "transparent"
            if v["direction"] and v["direction"] != "contested":
                v["direction"] = ""
                v["ai_explain_links"] = _build_variant_ai_links(v)
    return directional


_SIGNED_DIRECTIONS = frozenset({"risk", "protective"})
_RATIO_MEASURES = frozenset({"or", "hr", "rr", "odds ratio", "hazard ratio", "risk ratio", "relative risk"})


def _effect_magnitude(variant: dict) -> float:
    """How far an authored effect is from none: |log| for a ratio, else |value|; 0 when unstated.

    Only orders rows of one module within one tier; never shown, never compared across modules.
    """
    size = variant.get("effect_size")
    if variant.get("study_only") or not isinstance(size, (int, float)) or size != size:
        return 0.0
    measure = str(variant.get("effect_measure") or "").strip().lower()
    if measure in _RATIO_MEASURES:
        return abs(math.log(size)) if size > 0 else 0.0
    return abs(float(size))


#: A row's flag asking for the study's figure once per position and nothing about the person's own odds: no bar, no
#: multiple of their copies, no place among the largest effects (just-dna-curation's model reviewer on Cancer risk,
#: 2026-12-28: "No personal odds"). The genotype and its copies stay.
STUDY_ONLY_FLAG = "study_estimate_only"
#: The README section saying whom a module's results are about, shown above its summary and on its empty page.
APPLIES_TO_HEADING = "Who this applies to"

# Flags under which a row gets no bar, each with the run manifest's reason and the caveat shown beside the
# value as reported (none: the bare value). `strand_unconfirmed`: the orientation is not settled (the model
# reviewer, 2026-12-14: "Hide directional bars for unresolved strands"). `dosage_model_poor`: the study states
# a per-copy estimate, but its additive model fits poorly, so copies x effect would claim more than it shows
# (the model reviewer, 2026-12-15: Skin's MC1R red-hair sites, rs1805006 OR 2.97 read as 8.82 for two copies).
_NO_BAR_FLAGS: dict[str, tuple[str, str]] = {
    "strand_unconfirmed": ("the module marks this allele's orientation as unconfirmed (strand_unconfirmed)", ""),
    "dosage_model_poor": ("the module marks the study's per-copy model as a poor fit (dosage_model_poor)",
                          "per-copy model fits poorly"),
    STUDY_ONLY_FLAG: ("the module gives the study's figure only, never one worked out for a person (study_estimate_only)", ""),
}


def _effect_per_copy(variant: dict) -> Optional[tuple[str, float]]:
    """The authored effect of one copy of the effect allele on an additive scale, with its scale's kind.

    A ratio (`OR`, `HR`, `RR`: the format's measures whose no-effect value is 1) becomes its natural
    log; a measure whose no-effect value is 0 (`beta`, `log(OR)`, `log(HR)`) is used as written. `log(OR)`
    and `OR` share the kind ``log-ratio``. None for `NR`, an unknown measure, or no usable size.
    """
    size = variant.get("effect_size")
    if isinstance(size, str):
        try:
            size = float(size)
        except ValueError:
            return None
    if not isinstance(size, (int, float)) or isinstance(size, bool) or not math.isfinite(size):
        return None
    measure = str(variant.get("effect_measure") or "").strip()
    null = EFFECT_MEASURE_NULLS.get(measure)
    if null == 1:
        return ("log-ratio", math.log(size)) if size > 0 else None
    if null == 0:
        return ("log-ratio" if measure.lower().startswith("log(") else measure.lower(), float(size))
    return None


def _effect_scale_key(variant: dict, kind: str) -> tuple[str, ...]:
    """Rows share a bar scale only when they stand in one table (a module has one per category, as for the study dots)
    and their numbers are on one scale: one trait, and for a beta one unit. The page says a bar is relative to "the rows
    of this table", while thrombophilia, whose tables share one trait, scaled a carrier's bar to another table's."""
    table, trait = str(variant.get("category") or ""), str(variant.get("trait_efo_id") or "")
    return (table, kind, trait) if kind == "log-ratio" else (table, kind, trait, str(variant.get("effect_unit") or ""))


def _stated_near_one(value: float) -> str:
    """A ratio within a tenth of 1 that a study states to three decimals, whole: cut to three digits, 1.025 read
    "1.02" beside the module's own "1.025" (bones_joints_pain 0.1.2, rs77651711). "" for any other number."""
    return f"{value:g}" if 0.9 < value < 1.1 and round(value, 3) == value else ""


def _ratio_number(value: float) -> str:
    """A ratio to three significant digits below 10, never on or across 1: a bar's
    "1.1" beside the Finding's "1.05" doubled the apparent excess (eyes_ears 0.2.0 rs612969, the model reviewer,
    2026-12-20)."""
    if _stated_near_one(value):
        return _stated_near_one(value)
    text = f"{value:.3g}" if value < 10 else _effect_number(value, 1)
    shown = float(text)
    return text if value == 1 or (shown - 1) * (value - 1) > 0 else _effect_number(value, 1)


def _effect_number(value: float, null: float) -> str:
    """A number short enough to read that never lands on the wrong side of no effect.

    Two significant digits first; more while the shown value equals the no-effect value or crosses it
    (the model reviewer, 2026-12-14: at two digits 117 coronary sites showed an OR of 1, rs2843152's
    1.0425 among them). Up to the source's own precision, which `repr` keeps.
    """
    for digits in range(2, 8):
        text = f"{value:.{digits}g}"
        shown = float(text)
        if value == null or (shown - null) * (value - null) > 0:
            return text
    return repr(value)


# An `effect_unit` that states the effect is per copy of the allele: only then does copies x effect
# mean anything (the model reviewer, 2026-12-14: rs5742904's "OR 7.0" and rs76353203's "OR 0.6" in
# coronary 2.3.8 are carrier estimates, which a per-copy bar doubled for two copies).
# The allele may be named between ("years of life per G allele": Longevity Map's lifespan rows, where a page quoted
# that unit and then said the study did not specify how the effect changes with each copy; the lead's per-person
# check-report, 2026-12-24), with a note in brackets after it ("per C (13-T) allele"). The letters are matched as
# written, upper case, so "per Gene" stays out.
_PER_COPY_UNIT = re.compile(
    r"\b[Pp][Ee][Rr]\s+(?:[ACGT]+\s+(?:\([^)]*\)\s+)?)?(?i:copy|allele|effect\s+allele|additional\s+allele)\b"
)


# A unit that names per copy only to deny or doubt it ("per copy not stated") states no model (the model
# reviewer, 2026-12-14: 107 draft Skin hair rows read as per copy).
_DOSAGE_DOUBT = re.compile(
    r"\b(?:not\s+(?:stated|given|reported|confirmed|clear|known|specified)|unknown|unclear|uncertain|unconfirmed|"
    r"unspecified|assumed|presumed|presumably|probably|possibly)\b|\?|"
    # The same denial with a verb: "the study does not say whether this is per copy" doubled the figure of 196 results
    # for two copies (gut 0.3.10; the module seat, 2026-12-26).
    r"\b(?:does|do|did)(?:\s+not|n['\u2019]t)\s+(?:say|state|give|report|specify|tell|show|print|explain|make)\b|"
    # A unit saying no rule is stated ("with no stated rule for what two copies do": Skin's 105 Hair colour rows read
    # as an estimate for two copies; the lead, 2026-12-24) names copies only to deny a model. "no copy" stays out.
    r"\bno\s+(?:stated|given|reported|known|clear|specified|rule|model)\b|"
    r"\bwithout\s+(?:an?\s+)?(?:stated|given|reported|specified|rule|model)\b",
    re.IGNORECASE,
)


def _states_per_copy(variant: dict) -> bool:
    """Whether some clause of the unit (split on ";") says per copy without doubting it. The doubt is read in
    that clause only: Big Five's "...per copy of the effect allele, ...; the scale is not stated" doubts the
    scale, not the dosage, while "...; per copy not stated" doubts the dosage."""
    clauses = str(variant.get("effect_unit") or "").split(";")
    return any(_PER_COPY_UNIT.search(c) and not _DOSAGE_DOUBT.search(c) for c in clauses)


# A unit stating a genotype-level estimate (carriers against non-carriers) rather than a per-copy one (issue 47;
# the maintainer, 2026-12-20, of Factor V Leiden's "OR 4.22 as reported": the strongest finding had no picture).
_ONE_COPY_UNIT = re.compile(r"\b(?:heterozygo\w*|one copy|a single copy|single copy)\b", re.IGNORECASE)
_TWO_COPY_UNIT = re.compile(r"\b(?:homozygo\w*|two copies|both copies)\b", re.IGNORECASE)
_CARRIER_UNIT = re.compile(r"\bcarriers?\b", re.IGNORECASE)


def genotype_model_copies(variant: dict) -> Optional[frozenset[int]]:
    """The copies of the effect allele a genotype-level estimate is for, read from its unit: {1} (heterozygotes,
    one copy), {2} (homozygotes, two copies), {1, 2} (carriers); None when the unit states a per-copy model, no
    genotype-level one, or doubts it. Such an estimate applies to the reader's genotype as stated, never per copy."""
    unit = str(variant.get("effect_unit") or "")
    if not unit or _states_per_copy(variant) or _DOSAGE_DOUBT.search(unit):
        return None
    one, two = bool(_ONE_COPY_UNIT.search(unit)), bool(_TWO_COPY_UNIT.search(unit))
    if one != two:
        return frozenset({1}) if one else frozenset({2})
    if not one and _CARRIER_UNIT.search(unit):
        return frozenset({1, 2})
    return None


def _carrier_words(model: frozenset[int]) -> str:
    return {frozenset({1}): "carriers of one copy", frozenset({2}): "carriers of two copies"}.get(model, "carriers")


# A ratio in words, never its acronym (issue 47: "do you really think that users understand what OR acronym is").
_RATIO_WORDS = {"OR": "the odds", "HR": "the risk", "RR": "the risk"}


_MEASURE_NAMES = {"OR": "odds ratio (OR)", "HR": "hazard ratio (HR)", "RR": "risk ratio (RR)",
                  "BETA": "beta: a difference on the study's own scale", "LOG(OR)": "log odds ratio",
                  "LOG(HR)": "log hazard ratio"}


_DESIGN_ACRONYMS = {"gwas": "GWAS", "twas": "TWAS", "ewas": "EWAS", "phewas": "PheWAS", "rct": "RCT", "mr": "MR",
                    "wgs": "WGS", "wes": "WES"}
_DESIGN_WORD = re.compile(r"[A-Za-z]+")


def study_design_words(design: object) -> str:
    """A study's design as a reader meets it: the vocabulary's lower-case codes written as the acronyms they are
    ("gwas" under Study design on every row; the module seat's click-through, 2026-12-23) and its underscores as
    spaces. Text a module wrote in its own capitals is left alone."""
    text = str(design or "").replace("_", " ")
    # A genome-wide scan is said in words, the acronym kept after it for professionals: "GWAS" alone still stood under
    # Study design (the module seat's substitute reviewer, sleep 1.0.9, 2026-12-24).
    text = _DESIGN_WORD.sub(lambda m: _DESIGN_ACRONYMS.get(m.group(0), m.group(0)), text)
    text = re.sub(r"\bGWAS\b", "genome-wide scan (GWAS)", text)
    # "meta analysis" said once as what it is (the lead, 2026-12-24: "GWAS meta analysis" could be glossed).
    return re.sub(r"\bmeta[ -]analys[ie]s\b", "meta-analysis (several studies pooled)", text, flags=re.I)


_NOT_SLUG = re.compile(r"[^a-z0-9]+")


def anchor_slug(title: object) -> str:
    """A heading's text as an id part, so a link to one trait reaches that trait in every person's report: numbered
    by position, "group3" was fractures in one report and migraine in the other (the module seat, 2026-12-23)."""
    return _NOT_SLUG.sub("-", str(title or "").lower()).strip("-") or "other"


def measure_name(measure: str) -> str:
    """An effect measure's name in words for the details, the acronym kept after it for professionals."""
    return _MEASURE_NAMES.get(measure.strip().upper(), measure.strip())


def ratio_words(measure: str) -> str:
    """What a ratio multiplies, in words: "the odds" for an odds ratio, "the risk" for a hazard or risk ratio."""
    m = measure.strip().upper()
    m = m[4:-1] if m.startswith("LOG(") and m.endswith(")") else m
    return _RATIO_WORDS.get(m, "the odds")


def short_unit(unit: str) -> str:
    """An `effect_unit` cut to its first clause, without its source key (`(pmid-…#q1)`): the collapsed row and
    the key show this; the whole text stays under Technical details."""
    # Only a parenthesis that cites a source goes: "0 (blue) to 6 (dark brown)" keeps its ends (Anton,
    # 2026-12-14, through the model reviewer: the sign's meaning was hidden once both were cut).
    text = re.sub(r"\s*\((?:pmid|doi)-[^)]*\)", "", unit or "")
    # A comma inside brackets is not the clause's end: "napping frequency (Never/rarely, Sometimes, Usually), per copy
    # of G" was cut to "napping frequency (Never/rarely" (the module seat's substitute reviewer, sleep, 2026-12-24).
    depth = 0
    for i, ch in enumerate(text):
        if ch in "([":
            depth += 1
        elif ch in ")]":
            depth = max(depth - 1, 0)
        elif ch in ";," and depth == 0:
            return text[:i].strip()
    return text.strip()


_NAMED_ENDS = re.compile(r"-?\d+(?:\.\d+)?\s*\(([^)]+)\)\s*(?:to|-|–)\s*-?\d+(?:\.\d+)?\s*\(([^)]+)\)")


def bar_ends(kind: str, unit: str) -> tuple[str, str]:
    """The words at the bar's two ends, visible on the bar (Anton, 2026-12-14: "− bluer" / "+ browner").

    Named only from the unit's own words: a scale written "0 (blue) to 6 (dark brown)" gives "− blue" and "+ dark brown",
    each sign held to its word by a no-break space (the reviewer saw "−" alone above "toward" in Chromium). Otherwise a ratio's ends are lower and higher odds, a beta's lower and higher on its
    scale; never a label read from the sign or the row's direction.
    """
    named = _NAMED_ENDS.search(unit or "")
    if named:
        return f"−\u00a0{named.group(1).strip()}", f"+\u00a0{named.group(2).strip()}"
    if kind == "log-ratio":
        return "−\u00a0lower odds", "+\u00a0higher odds"
    return "−\u00a0lower", "+\u00a0higher"


def _effect_bar_text(variant: dict, copies: int, per_copy: float, kind: str,
                     model: Optional[frozenset[int]] = None) -> str:
    """The bar's number in words: what the person's copies add up to, and the study's per-copy value; for a
    genotype-level estimate (``model``), the study's figure for the genotype it was measured on. A ratio reads
    "1.3× the odds", a beta its sign and unit, never an acronym (issue 47)."""
    measure = str(variant.get("effect_measure") or "")
    plural = "copy" if copies == 1 else "copies"
    # A beta's unit is named once, in the table's key, beside the bar's ends; the number keeps its sign.
    no_unit = ""
    if kind == "log-ratio":
        words = ratio_words(measure)
        # The study's own figure for a genotype keeps its digits from 10 up: "11×" stood beside the module's "11.45×" for
        # two copies of factor V Leiden (the module seat's thrombophilia review, 2026-12-25). A figure added up here from
        # a per-copy one is no study's, and stays at two.
        ratio = lambda v: f"{v:.4g}" if model is not None and 10 <= v < 1000 else _ratio_number(v)  # noqa: E731
        times = lambda x: f"{ratio(math.exp(x))}× {words}"  # noqa: E731
    else:
        # A bare "-0.014, 1 copy" says nothing of what was measured: where the module gives no unit, so does the line
        # (the lead, Bones, 2026-12-25).
        no_unit = "" if measured_unit(str(variant.get("effect_unit") or "")) else " (the module gives no unit)"
        times = lambda x: ("+" if x > 0 else "") + _effect_number(x, 0)  # noqa: E731
    if model is not None:
        who = _carrier_words(model)
        if copies == 0:
            allele = str(variant.get("effect_allele") or "the effect allele")
            return f"You carry no {allele}: the study's {times(per_copy)} is for {who}"
        return f"{times(per_copy)} for {who}, like you{no_unit}"
    if copies == 0:
        # The version by its letter and a beta with its unit (the module seat's sleep review, 2026-12-24: a phone card
        # read "(+0.013 per copy in the study)" with no unit, and "effect allele" is a term no reader was told).
        allele = str(variant.get("effect_allele") or "")
        version = f"{allele}, the version studied" if allele else "the version studied"
        unit = "" if kind == "log-ratio" else short_unit(measured_unit(str(variant.get("effect_unit") or "")))
        figure = f"{times(per_copy)} {unit}".strip() if unit else times(per_copy)
        # The number first, as in the lines for one and two copies: a person's name in a sentence on each such row of a
        # comparison was read as repeated text (Anton, 2026-12-28).
        return f"0 copies of {version} (each copy: {figure}{'; the module gives no unit' if no_unit else ''})"
    if _one_or_two_copies(variant):
        # "per copy", never "for one copy": that read as the person's total, false for two X chromosomes (the reviewer).
        return f"{times(per_copy)} per copy; the file does not show whether it is one copy or two here (X chromosome){no_unit}"
    # The effect once (three simulated readers, 2026-12-21: "1.04× for 1 copy (1.04× per copy)" said it twice).
    if copies == 1:
        # Mirror letters, one of each (`_strand_settled`): one copy whichever strand, said on the bar itself, since the
        # key says no bar where the strand is unconfirmed (the lead, 2026-12-24, of a grey "+0.017, 1 copy").
        if variant.get("strand_settled"):
            return f"{times(per_copy)}, 1 copy whichever strand the study used{no_unit}"
        return f"{times(per_copy)}, 1 copy{no_unit}"
    return f"{times(copies * per_copy)}, {copies} {plural} ({times(per_copy)} each){no_unit}"


def _reported_number(variant: dict) -> str:
    """The study's own digits for its size (rs1805006's 2.97, never "3"; the model reviewer, 2026-12-15), up to six,
    never shown on or across no effect; "" without a usable size."""
    measure = str(variant.get("effect_measure") or "")
    size = variant.get("effect_size")
    null = EFFECT_MEASURE_NULLS.get(measure)
    if null is None or not isinstance(size, (int, float)) or isinstance(size, bool) or not math.isfinite(size):
        return ""
    value = float(size)
    text = f"{value:.6g}"
    if value != null and (float(text) - null) * (value - null) <= 0:
        text = _effect_number(value, null)
    return text


def _headline_number(value: float, null: float) -> str:
    """A number where a reader looks (a headline, a collapsed cell): at most three significant digits ("1.05×
    the odds", never "1.04702×"), more only where three would land on or across no effect (`_effect_number`).
    The study's own digits stay in the row's details and the run manifest (the lead, 2026-12-24)."""
    if null == 1 and _stated_near_one(value):
        return _stated_near_one(value)
    text = f"{value:.3g}"
    if "e" in text:
        text = f"{value:.0f}"
    if value != null and (float(text) - null) * (value - null) <= 0:
        text = _effect_number(value, null)
    return text


def _shown_reported_number(variant: dict) -> str:
    """`_reported_number` cut to what a headline shows; "" without a usable size."""
    full = _reported_number(variant)
    if not full:
        return ""
    null = EFFECT_MEASURE_NULLS[str(variant.get("effect_measure") or "")]
    return _headline_number(float(variant["effect_size"]), null)


def _reported_effect_text(variant: dict) -> str:
    """A size with no per-copy model, in words and without copy arithmetic: "study figure: 4.22× the odds", or a
    beta's sign and unit; never an acronym or "as reported" (issue 47). At most three significant digits: the
    study's own are in the details' raw value."""
    number = _shown_reported_number(variant)
    if not number:
        return ""
    measure = str(variant.get("effect_measure") or "")
    if EFFECT_MEASURE_NULLS.get(measure) == 1:
        return f"study figure: {number}× {ratio_words(measure)}"
    unit = short_unit(str(variant.get("effect_unit") or ""))
    signed = number if number.startswith("-") else f"+{number}"
    return f"study figure: {signed}" + (f" {unit}" if unit else "")


_BAR_GREY = (156, 163, 175)
_BAR_TONES = {"risk": (220, 38, 38), "protective": (22, 163, 74)}


def bar_tone(variant: dict, offset: float) -> str:
    """The colour family of a bar about the reader: the module's direction where it gives one (risk, protective);
    else, for a disease (a `MONDO_` trait), the way the reader's own copies move the chance, red toward higher and
    green toward lower (Anton, 2026-12-24: "if a trait is bad, higher risk is red, lower is green ... with
    exceptions for SNPs where direction does not mean bad/good"). Grey for no copy of the counted letter, for a
    direction the module calls contested, and for every trait that is not a disease: there neither end is the
    bad one. The *Higher risk* badge and the section's counts still follow the module's direction alone."""
    direction = variant.get("direction")
    if direction in _SIGNED_DIRECTIONS:
        return direction
    disease = str(variant.get("trait_efo_id") or "").startswith(_DISEASE_ONTOLOGY_PREFIX)
    if not disease or direction == "contested" or not offset:
        return "neutral"
    return "risk" if offset > 0 else "protective"


def _bar_colour(tone: str, offset: float) -> str:
    """Grey at no effect, shading to red (risk) or green (protective) as the bar lengthens (the maintainer,
    2026-12-14: "Very protective - neutral - Very risky (green to red)"); a trait module stays grey."""
    end = _BAR_TONES.get(tone)
    if end is None:
        return "#%02x%02x%02x" % _BAR_GREY
    share = 0.35 + 0.65 * min(abs(offset), 1.0)
    return "#%02x%02x%02x" % tuple(round(g + (e - g) * share) for g, e in zip(_BAR_GREY, end))


def _one_or_two_copies(variant: dict) -> bool:
    """Two equal letters on X that carry the version studied: two copies, or a man's one (`x_pair`). Nothing is
    multiplied by two there. Whether a man's one copy counts as one or as two depends on how the study coded men, which
    no module states, so the study's figure per copy stands alone, in words and in the bar (the model reviewer,
    Big Five 3.2.19, 2026-12-27: "+0.0084, 2 copies" stood first, with the one-copy note after it)."""
    return bool(variant.get("x_pair")) and variant.get("effect_copies") == 2


def _bar_missing_reason(variant: dict) -> Optional[str]:
    """Why a row gets no bar, in the run manifest's words; None when it gets one."""
    if variant.get("other_sex"):
        return f"the module says this matters in {variant['other_sex']} only"
    if variant.get("effect_size") in (None, ""):
        return "no estimate given; the module rates this evidence tier D" if variant.get("tier") == "D" \
            else "no effect size"
    if _effect_per_copy(variant) is None:
        return "effect measure not reported or not usable"
    if variant.get("no_bar"):
        return _NO_BAR_FLAGS[variant["no_bar"]][0]
    if variant.get("effect_copies") is None:
        return "no effect allele to count"
    # An inferred genotype gets its bar too, drawn paler and marked (Anton, 2026-12-24: "why do you not draw
    # progress bars for inferred? ... they have to have progress bars"); `effect_bar["inferred"]` says so.
    if not _states_per_copy(variant):
        model = genotype_model_copies(variant)
        if model is None:
            return "the structured study unit (effect_unit) is missing or does not say per copy"
        if _one_or_two_copies(variant) and model != frozenset({1, 2}):
            return (f"the study's estimate is for {_carrier_words(model)}, and at this place on the X chromosome a file "
                    "writes one copy and two the same way")
        if variant["effect_copies"] and variant["effect_copies"] not in model:
            return f"the study's estimate is for {_carrier_words(model)}, not your genotype"
    return None


def apply_trait_labels(variants: list[dict], module_label: str, *, use_category: bool = True) -> None:
    """The Phenotype column: the row's `category` (the trait in a several-trait module), else the module's own
    name (just-dna-curation docs/FORMATS.md, 2026-12-14: "the row's trait, else the module's single trait"). The
    compiled module has no trait-label column, so these two are what there is."""
    for v in variants:
        v["trait_label"] = (category_words(v.get("category") or "") if use_category else "") or module_label


def apply_section_conditions(variants: list[dict], module_name: str, commonness: Optional[list[dict]] = None) -> None:
    """How common the condition of a row's own section is, at what age it comes, and women against men, for the
    Condition column beside its odds (Anton, 2026-12-28: the heading that says it scrolls away). Read by the row's
    own `category`, never an average over a module; a section without a figure says that it is not known, and a table
    none of whose sections has one shows no column (`section_facts`). ``commonness``: the module's own README rows
    (`readme_commonness`), which come first for how common the condition is."""
    for v in variants:
        section = v.get("category") or ""
        row = commonness_for(commonness or [], [section], only_table=not section)
        found = with_readme(section_facts(module_name, section), section, row)
        if found is None and commonness and section:
            found = SectionFacts(name=section.strip().partition(": ")[0])  # its neighbours have a figure, it has none
        v["section_condition"] = found.model_dump() if found else None


def _raw_measure_words(measure: str) -> str:
    """How the details name a measure that is no ratio: a beta as "difference per copy (beta)", since "beta -0.025"
    alone stood outside the technical fold (the module seat's click-through, 2026-12-23); any other as written."""
    return "difference on the study's scale:" if measure.strip().upper() == "BETA" else measure


def _study_estimate(variant: dict) -> Optional[dict]:
    """What the collapsed row shows for a size it draws no personal bar for (the maintainer, through the model
    reviewer, 2026-12-18: "beta −0.064 as reported" is unreadable).

    ``unresolved``: the module cannot say which of the reader's alleles the estimate is for (strand_unconfirmed),
    so nothing about the reader is drawn or said. ``dot``: a ratio estimate (OR, HR, RR) placed as the study gave
    it, per copy of its allele, on a log axis centred on 1; never multiplied by the reader's copies, whatever its
    dosage model. ``words``: any other measure, said as the study's direction. The raw value and its unit go to
    the details (``raw``). None without a usable size.
    """
    per_copy = _effect_per_copy(variant)
    if per_copy is None:
        return None
    measure = str(variant.get("effect_measure") or "").strip()
    size = float(variant["effect_size"])
    unit = str(variant.get("effect_unit") or "").strip()
    # The details' value in words, the acronym only in the measure's name (issue 47), at the headline's digits: "Study
    # estimate 1.04702×" (the lead, sleep, 2026-12-25). Technical details' Effect size keeps the study's own digits.
    number = _shown_reported_number(variant) or f"{size:.6g}"
    signed = number if number.startswith("-") else f"+{number}"
    raw = (f"{number}× {ratio_words(measure)}" if EFFECT_MEASURE_NULLS.get(measure) == 1
           else f"{_raw_measure_words(measure)} {signed}") + (f"; {unit}" if unit else "")
    allele = str(variant.get("effect_allele") or "").strip()
    if variant.get("no_bar") == "strand_unconfirmed" or not allele:
        mirror = _is_mirror_site(variant)
        return {"kind": "unresolved", "raw": raw,
                "text": ("The study's version cannot be matched to yours: "
                         + ("this spot's two versions are mirror letters (A and T, or C and G), which swap "
                            "places on the other DNA strand, and the study's strand is not known, so neither is which of "
                            "your letters it meant."
                            if mirror else "the module could not confirm which DNA strand the study wrote it on.")
                         + " No effect is shown for you.")}
    kind, value = per_copy
    key = _study_note_key(variant)
    note = _STUDY_NOTES.get(key, "")
    # The commonest reason stood in 84 cells of one page (Anton, 2026-12-28): it is on hover and in the table's key.
    said_once = {"text": "", "note": note} if key == "unit" else {"text": note, "note": ""}
    if kind == "log-ratio" and EFFECT_MEASURE_NULLS.get(measure) == 1:
        # At most three significant digits in the headline (rs1805006's OR 2.97, never "3"; 1.04702 reads 1.05):
        # the study's own digits are Technical details' Effect size and the manifest's `study_value`.
        side = "Higher odds" if value > 0 else "Lower odds" if value < 0 else "No difference"
        # "per A" claims a per-copy model; with none stated it is "for allele A" (the model reviewer, 2026-12-19:
        # "Study OR 7.15 per A" beside "The study did not specify how the effect changes with each copy").
        per = "per" if _states_per_copy(variant) else "for allele"
        if (model := genotype_model_copies(variant)) is not None:
            # Factor V Leiden's one-copy 4.22 read "for allele T, you carry 2" beside a two-copy finding of 11.45
            # (the module seat's request, thrombophilia 3.0.6, 2026-12-25).
            per = f"for {_carrier_words(model)} of"
        words = ratio_words(measure)
        if variant.get("effect_copies") == 0:
            # "1.7× the odds, Higher odds" stood unqualified beside people without the version (LPA, MYOC, Fuchs
            # spots; the module seat, 2026-12-25): the figure is about its carriers, and the reader is not one.
            side = "about people who carry it"
        return {"kind": "dot", "raw": raw, "log": value, "allele": allele, "measure": measure, "number": number,
                "words": words, "side": side, "per": per, "label": f"Study: {number}× {words} {per} {allele}", **said_once}
    ends = _scale_ends(unit)
    if value == 0:
        said = "made no difference"
    elif ends:
        said = (f"was linked to values toward {ends[1] if value > 0 else ends[0]} "
                f"(the scale runs from {ends[0]} to {ends[1]})")
    elif str(variant.get("trait_efo_id") or "").startswith(_DISEASE_ONTOLOGY_PREFIX):
        # A disease's estimate says which way the chance went, whatever its scale; the scale stays in the details
        # ("a higher value" beside a scale-unstated Beta was hard to read for glaucoma: the model reviewer, 2026-12-19).
        said = f"was linked to {'a higher' if value > 0 else 'a lower'} chance of {_disease_words(variant)}"
    else:
        said = f"was linked to {'a higher' if value > 0 else 'a lower'} value" + (f" ({short_unit(unit)})" if unit else "")
    # No dot here: only why there is no personal bar.
    said_once = {k: t.split(" The dot")[0] for k, t in said_once.items()}
    return {"kind": "words", "raw": raw, "note": said_once["note"],
            "text": f"In the study, the {allele} version {said}. {said_once['text']}".strip()}


_DISEASE_ONTOLOGY_PREFIX = "MONDO_"


def _disease_words(variant: dict) -> str:
    """The disease a row's category names, as running text: "Glaucoma (open-angle), further loci from biobanks
    worldwide" gives "glaucoma (open-angle)"; an acronym keeps its capitals; no category, "the disease studied"."""
    name = category_words(str(variant.get("category") or "")).split(", ")[0].strip()
    if not name:
        return "the disease studied"
    return name[0].lower() + name[1:] if name[1:2].islower() else name


_STUDY_NOTES: dict[str, str] = {
    "unit": "The study did not specify how the effect changes with each copy. The dot shows the study estimate.",
    "dosage_model_poor": "The study's per-copy model fits poorly here. The dot shows its estimate for one copy.",
    "genotype": "The study's figure is for another genotype than yours. The dot shows the study estimate.",
}


def _study_note_key(variant: dict) -> str:
    reason = variant.get("effect_missing") or ""
    if variant.get("no_bar") == "dosage_model_poor":
        return "dosage_model_poor"
    if "not your genotype" in reason:
        return "genotype"
    return "unit" if "effect_unit" in reason else ""


_MIRROR_PAIRS = ({"A", "T"}, {"C", "G"})


def _is_mirror_site(variant: dict) -> bool:
    """Whether the position's two alleles are complements (A/T, C/G), which no strand flip can tell apart.

    Asked of the position (`ref`, `alt`), not of the reader's letters alone: a reader with two equal letters got the
    other explanation of the same row (sleep 1.0.12's review, 2026-12-25)."""
    alleles = {a.upper() for a in _genotype_alleles(variant.get("genotype") or variant.get("genotype_str")) if a}
    alleles |= {a.upper() for f in ("ref", "alt") for a in re.split(r"[^A-Za-z]+", str(variant.get(f) or "")) if a}
    alleles |= {str(variant.get("effect_allele") or "").upper()} - {""}
    return any(alleles == pair for pair in _MIRROR_PAIRS)


def _strand_settled(variant: dict) -> bool:
    """Whether an unconfirmed strand leaves the reader's count of the study's allele unchanged: the reader has one
    copy of each of two mirror letters (A/T or C/G) and the study's allele is one of them. Read on the other strand
    the study's A is T, and the reader has exactly one of either, so one copy is certain; which letter it is stays
    unknown (the model reviewer's case on Bones, joints and pain, 2026-12-23: 10 such rows on Anton's report and
    11 on Livia's said "cannot be matched to yours").

    A row without a size names no allele itself; its studies do (Brain ageing 0.1.0, rs11688767 A/T: the headline gave
    a direction and the details said it could not be matched)."""
    alleles = [a.upper() for a in _genotype_alleles(variant.get("genotype") or variant.get("genotype_str")) if a]
    if len(alleles) != 2 or set(alleles) not in _MIRROR_PAIRS:
        return False
    own = str(variant.get("effect_allele") or "").strip().upper()
    named = {own} if own else {str(s.get("effect_allele") or "").strip().upper() for s in variant.get("studies") or []} - {""}
    return bool(named) and named <= set(alleles)


def _length_word(variant: dict) -> str:
    """"shorter" or "longer" for the studied version of an insertion or deletion, "" for a change of one letter: "per
    copy of T" beside the module's "1 shortened" named a letter both versions begin with (rs5827412, 2026-12-25)."""
    effect, ref = (str(variant.get(k) or "").strip().upper() for k in ("effect_allele", "ref"))
    others = [ref] if effect != ref else [a.upper() for a in re.split(r"[^A-Za-z]+", str(variant.get("alt") or "")) if a]
    if not effect or not ref or not others:
        return ""
    if all(len(effect) < len(o) for o in others):
        return "shorter"
    return "longer" if all(len(effect) > len(o) for o in others) else ""


def _scale_ends(unit: str) -> Optional[tuple[str, str]]:
    """A scale's named low and high ends, when its unit names them: "(blond lowest, black highest)" or
    "0 (blue) to 6 (dark brown)"; None otherwise. Skin's rs7405453 reads "toward blond", not "a lower value"."""
    m = re.search(r"\(([^(),]+?) lowest, ([^(),]+?) highest\)", unit)
    if m:
        return m.group(1).strip(), m.group(2).strip()
    m = re.search(r"\d+\s*\(([^()]+)\)\s+to\s+\d+\s*\(([^()]+)\)", unit)
    if m:
        return m.group(1).strip(), m.group(2).strip()
    return None


def apply_study_estimates(variants: list[dict]) -> None:
    """`_study_estimate` for each row drawn without a bar; dots share one axis per table (a module has one per
    category, `group_by_category`), the largest |ln| at its edge (at least ln 1.25, so a table of tiny ratios does not
    fill the axis). One axis for the whole module put every insomnia dot at the centre of a scale set by one restless
    legs row, under a note naming "this table's largest study dot" (sleep 1.0.12's review, 2026-12-25)."""
    for v in variants:
        # A row asking for the study's figure only has it in *How it was measured* (`measure_note`), once per position.
        v["effect_study"] = _study_estimate(v) if v.get("effect_missing") and not v.get("study_only") else None
    tables: dict[str, list[dict]] = {}
    for v in variants:
        if v.get("effect_study") and v["effect_study"]["kind"] == "dot":
            tables.setdefault(str(v.get("category") or ""), []).append(v["effect_study"])
    for dots in tables.values():
        span = max([abs(d["log"]) for d in dots] + [math.log(1.25)])
        for d in dots:
            d["left"] = round(50 + 50 * max(-1.0, min(1.0, d["log"] / span)), 2)
            d["ends"] = (f"{math.exp(-span):.2f}", f"{math.exp(span):.2f}")


_FIELD_NAME = re.compile(r" \([a-z]+(?:_[a-z]+)+\)")


def without_field_names(text: Optional[str]) -> str:
    """A reason without the data field it names in brackets, "(effect_unit)": the run manifest keeps it, a reader's
    hover text does not (sleep 1.0.12's review, 2026-12-25)."""
    return _FIELD_NAME.sub("", text or "")


_DOSE_CLAUSE = re.compile(
    r"[,;]?\s*\b[Pp][Ee][Rr]\s+(?:[ACGT]+\s+(?:\([^)]*\)\s+)?)?(?i:copy|allele|effect\s+allele|additional\s+allele)\b.*$", re.S
)


def measured_unit(unit: str) -> str:
    """What a measured value is measured in, for *How it was measured*: the whole unit without its source key and
    without its dose clause, which the note states itself. Its commas stay: "a step between the answers slow, steady
    and brisk, per copy of the effect allele" was cut to "a step between the answers slow", and a unit over 60
    characters (reaction time's) was dropped (the module seat's substitute reviewer, sleep 1.0.9, 2026-12-24)."""
    text = re.sub(r"\s*\((?:pmid|doi)-[^)]*\)", "", unit or "")
    text = _DOSE_CLAUSE.sub("", text).strip(" ,;")
    while text.endswith(")") and text.count(")") > text.count("("):
        text = text[:-1].rstrip(" ,;")
    return text


_COMPARED_WITH = re.compile(r"\b(?:against|versus|vs\.?|compared (?:with|to))\s+([^,;()]+)", re.IGNORECASE)
_EVERYONE_ELSE = re.compile(r"\b(?:others?|every(?:one|body) else|the rest)\b", re.IGNORECASE)
_NON_CARRIERS = re.compile(r"\bnon-?carriers?\b", re.IGNORECASE)
_RECESSIVE = re.compile(r"\brecessive\b", re.IGNORECASE)


def _genotype_comparison(unit: str, model: frozenset[int], version: str) -> str:
    """Whom a carrier's estimate is set against, from the unit's own words. Two copies are often compared with
    everyone else, people with one copy included, never to be told as "people who do not carry it" (the module
    seat's reviewer on LILRB5, 2026-12-26). One or two copies without a named group stay unnamed; "carriers" alone
    have only non-carriers to be set against."""
    named = _COMPARED_WITH.search(unit)
    group = named.group(1).strip() if named else ""
    if _EVERYONE_ELSE.search(group) or (not group and _RECESSIVE.search(unit)):
        return "compared with everyone else in the study" + (", people with one copy included" if model == {2} else "")
    if group and not _NON_CARRIERS.search(group):
        return f"compared with {group}"
    if group or model == {1, 2}:
        return f"compared with people who do not carry {version}"
    return "the comparison group is not given by the module"


def measure_note(variant: dict) -> dict:
    """How a row's effect was measured and against whom, from what the module states (Anton, 2026-12-24: "people by
    default think that odds are compared with heritability ... odds ratios say nothing" without their comparison).

    ``how``: what kind of number it is and for what dose ("Odds, per copy of T", "Risk, for carriers of one copy",
    "A shift in a measured value, per copy of A"); ``versus``: the people it is set against; ``stated`` False when
    the module gives the row no size. Nothing is worked out here: no starting chance (how common the condition is
    without the variant) is given, because modules do not record one (the lead with the curation lead, 2026-12-24).
    """
    measure = str(variant.get("effect_measure") or "").strip()
    if variant.get("effect_size") in (None, "") or not measure:
        return {"stated": False, "ratio": False, "how": "No size given by the module", "versus": ""}
    allele = str(variant.get("effect_allele") or "").strip()
    key = measure.lower()
    key = key[4:-1] if key.startswith("log(") and key.endswith(")") else key
    if key in _RATIO_MEASURES:
        what = ratio_words(measure).removeprefix("the ").capitalize()   # "Odds" or "Risk"
    else:
        unit = measured_unit(str(variant.get("effect_unit") or ""))
        what = "A shift in a measured value" + (f" ({unit})" if unit else "")
    model = None if _states_per_copy(variant) else genotype_model_copies(variant)
    length = _length_word(variant)
    version = f"the {length} version" if length else f"the {allele} version" if allele else "the version studied"
    allele = f"the {length} version" if length else allele
    if _states_per_copy(variant):
        dose = f"per copy of {allele}" if allele else "per copy of the version studied"
        versus = f"each copy compared with one copy fewer of {version}"
    elif model is not None:
        dose = f"for {_carrier_words(model)}" + (f" of {allele}" if allele else "")
        versus = _genotype_comparison(str(variant.get("effect_unit") or ""), model, version)
    else:
        dose = f"for {version}"
        # No comparison group is named: a study silent on the dose never said that its figure sets carriers against
        # people without a copy (the module seat and the model reviewer on gut 0.3.10, 2026-12-26; the reviewer's words).
        versus = (f"The study reported this figure for {version}. It did not say how the result differs between people "
                  "with one copy and people with two.")
    if variant.get("study_only") and (number := _shown_reported_number(variant)):
        signed = number if key in _RATIO_MEASURES or number.startswith("-") else f"+{number}"
        what = f"{signed}× {ratio_words(measure)}" if key in _RATIO_MEASURES and not measure.lower().startswith("log(") \
            else f"{what}: {signed}"
    return {"stated": True, "ratio": key in _RATIO_MEASURES, "how": f"{what}, {dose}", "versus": versus}


def apply_effect_bars(variants: list[dict]) -> bool:
    """Place each row on a no-effect-centred bar; returns whether any row has one (the maintainer, 2026-12-14).

    Position = copies of the effect allele × the per-copy effect (`_effect_per_copy`; one copy where two equal letters
    on X may be one, `_one_or_two_copies`), divided by the
    largest two-copy effect among the rows sharing its scale (`_effect_scale_key`), so the bar's edge is
    the strongest effect this table could show on that scale. A row gets no bar without an effect allele
    it can count, a usable size, an `effect_unit` stating a per-copy model (`_states_per_copy`), or with a
    flag in `_NO_BAR_FLAGS`; such a row with a size shows it as reported (`effect_reported`). A bar on an
    inferred genotype carries `inferred: True` and is drawn paler with a dashed edge (Anton, 2026-12-24;
    until then such a row had none, since a reviewer read an inferred bar as a measured one). Colour comes from the row's effective
    direction (risk, protective), never from the sign: a trait module's rows, whose direction
    `apply_directionality` already cleared, stay neutral. Call it after `apply_directionality`.
    """
    spans: dict[tuple[str, ...], float] = {}
    placed: list[tuple[dict, tuple[str, ...], int, float, str]] = []
    for v in variants:
        v["effect_bar"] = None
        v["effect_reported"] = ""
        v["effect_study_value"] = ""
        v["effect_measure_words"] = measure_name(str(v.get("effect_measure") or "")) if v.get("effect_measure") else ""
        v["effect_missing"] = _bar_missing_reason(v)
        v["measure_note"] = measure_note(v)
        if v["effect_missing"] is not None:
            # A size with no per-copy model is shown as reported, with no dosage arithmetic.
            v["effect_reported"] = "" if v.get("study_only") else _reported_effect_text(v)
            v["effect_study_value"] = _reported_number(v)
            caveat = _NO_BAR_FLAGS[v["no_bar"]][1] if v.get("no_bar") else ""
            if v["effect_reported"] and caveat:
                v["effect_reported"] += f" ({caveat})"
            continue
        kind, per_copy = _effect_per_copy(v)
        copies = v["effect_copies"]
        key = _effect_scale_key(v, kind)
        # A genotype-level estimate (carriers against non-carriers) is the reader's whole effect, never per copy.
        model = None if _states_per_copy(v) else genotype_model_copies(v)
        reach = abs(per_copy) if model is not None else 2 * abs(per_copy)
        spans[key] = max(spans.get(key, 0.0), reach)
        placed.append((v, key, copies, per_copy, kind, model))
    apply_study_estimates(variants)
    for v, key, copies, per_copy, kind, model in placed:
        span = spans[key]
        counted = 1 if _one_or_two_copies(v) else copies
        effect = (per_copy if copies else 0.0) if model is not None else counted * per_copy
        offset = (effect / span) if span else 0.0
        direction = bar_tone(v, offset)
        v["effect_bar"] = {
            "offset": round(offset, 4),
            "left": round(50 + min(offset, 0.0) * 50, 2),
            "width": round(abs(offset) * 50, 2),
            "tone": direction,
            "colour": _bar_colour(direction, offset),
            "text": _effect_bar_text(v, copies, per_copy, kind, model),
            "kind": kind,
            # The reader's whole effect on the row's own scale (ln of a ratio, else the beta), for `standout_rows`.
            "effect": effect,
            # `per_copy`: copies × the per-copy effect; `genotype`: the study's figure for the reader's genotype.
            "model": "genotype" if model is not None else "per_copy",
            # The genotype under the bar was inferred, not read: the template draws it paler and says so.
            "inferred": bool(v.get("restored")),
            "unit": short_unit(str(v.get("effect_unit") or "")) if kind != "log-ratio" else "",
            # The key under the table names the whole unit, as *How it was measured* does: cut at its first comma it
            # read "Units: a step between the answers never or rarely." (the lead, sleep, 2026-12-24).
            "key_unit": measured_unit(str(v.get("effect_unit") or "")) if kind != "log-ratio" else "",
            "ends": bar_ends(kind, str(v.get("effect_unit") or "")),
        }
    return bool(placed)


STANDOUT_ROWS = 3
#: Two positions this close, for one trait, take one place among the largest effects: they are often one finding seen
#: through two markers (coronary's rs4977574 and rs2891168, 45 bases apart, took two of Son 2's three places;
#: 2026-12-25). Not always (Skin's MC1R changes), so the line says "may be".
STANDOUT_NEAR_BP = 25_000


def _one_trait(a: dict, b: dict) -> bool:
    """One disease or measurement: the same ontology term, else the same table heading (ABO's two spots stood in two
    tables of one disease, "well-known" and "smaller effects")."""
    terms = str(a.get("trait_efo_id") or ""), str(b.get("trait_efo_id") or "")
    return terms[0] == terms[1] if all(terms) else (a.get("trait_label") or "") == (b.get("trait_label") or "")


def _near(a: dict, b: dict) -> Optional[int]:
    """The bases between two rows of one trait where they are `STANDOUT_NEAR_BP` apart or less; else None."""
    if not a.get("chrom") or a.get("chrom") != b.get("chrom") or a.get("start") is None or b.get("start") is None \
            or not _one_trait(a, b):
        return None
    apart = abs(int(a["start"]) - int(b["start"]))
    return apart if 0 < apart <= STANDOUT_NEAR_BP else None


def _standout_size(v: dict) -> Optional[tuple[float, str, Optional[int]]]:
    """|ln ratio| and words for a read row that stands out: the reader's own bar on a ratio scale, else the study's
    ratio for an allele the reader carries (most modules state no per-copy model, so most rows draw no bar: coronary
    and thrombophilia drew none). The study's figure is said as the study's; the reader's copies are returned apart,
    so the template says whose they are ("you carry 1", or a named person's in a comparison)."""
    if v.get("restored") or v.get("other_sex"):
        return None
    bar = v.get("effect_bar")
    if bar:
        return (abs(bar["effect"]), bar["text"], None) if bar["kind"] == "log-ratio" and bar["effect"] != 0.0 else None
    study = v.get("effect_study")
    copies = v.get("effect_copies")
    if not study or study["kind"] != "dot" or study["log"] == 0 or not isinstance(copies, int) or copies < 1:
        return None
    return abs(study["log"]), f"study: {study['number']}× {study['words']} {study['per']} {study['allele']}", copies


# "odds ratio of alcohol-related cirrhosis in heavy drinkers per copy of the effect allele": the people the figure was
# measured in. Read only from a ratio's unit, and only where the words name people ("pain in the knee" does not).
_UNIT_GROUP = re.compile(
    r"^(?:odds|hazard|risk) ratio of [^;,()]*\bin ((?:(?!\bin\b)[^;,()])*?\b(?:people|men|women|children|adults|patients|"
    r"drinkers|smokers|carriers|users|athletes)\b(?:(?!\bin\b)[^;,()])*?),? per (?:copy|\w+ allele)\b", re.IGNORECASE)


def studied_group(unit: str) -> str:
    """The people a ratio was measured in, in its unit's own words ("heavy drinkers"); "" where the unit names none.
    *What stands out* gave 2.07 times the odds of alcohol-related cirrhosis without saying that it is about heavy
    drinkers (the module seat's substitute reviewer, gut 0.3.10, 2026-12-26)."""
    found = _UNIT_GROUP.search((unit or "").strip())
    return found.group(1).strip() if found else ""


def standout_rows(variants: list[dict], module_label: str = "", limit: int = STANDOUT_ROWS) -> list[dict]:
    """The largest effects read from the file, for a section's *What stands out* line (Anton's call B, 2026-12-21:
    the table keeps tier then effect size; this line names the largest).

    Ratio scales only (odds, hazard or risk ratios), since those compare across rows; a beta's units differ by
    trait. Inferred rows never stand out, nor a row whose reader carries no copy of the effect allele
    (`_standout_size`). Ranked by |ln ratio|, the table's order breaking ties. Each names its trait only where it
    differs from ``module_label`` (a one-trait module's rows all say its name). Call it after `apply_effect_bars`
    and `apply_trait_labels`.
    """
    sized = [(size, v) for v in variants if (size := _standout_size(v))]
    sized.sort(key=lambda sv: -sv[0][0])
    places: list[tuple[tuple, dict, list[dict]]] = []
    for size, v in sized:
        beside = next(((near, apart) for _, first, near in places if (apart := _near(first, v))), None)
        if beside:
            beside[0].append({"v": v, "apart": beside[1]})
        else:
            places.append((size, v, []))
    return [
        # The row itself (`v`), not a copy of its gene: `apply_variant_biology` fills genes in later from Ensembl.
        {
            "v": v,
            "text": text,
            "near": near,
            "group": studied_group(str(v.get("effect_unit") or "")),
            "copies": copies,
            "tone": v.get("direction") if v.get("direction") in _SIGNED_DIRECTIONS else "neutral",
            "phenotype": "" if (v.get("trait_label") or "") == module_label else (v.get("trait_label") or ""),
        }
        for (_, text, copies), v, near in places[:limit]
    ]


def _study_effect_unit(studies: list[dict], effect_allele: str, effect_size: object = None,
                       effect_measure: str = "", stat_significance: str = "") -> str:
    """The unit of the study whose estimate the row carries, for the row's effect allele; else "".

    First the studies whose `effect_size` and `effect_measure` equal the row's own: the row's number is
    theirs, so their unit is its unit (the model reviewer, Skin 0.3.1: rs12913832's OR 0.74 is the tanning
    study's, beside a hair-colour beta and two skin betas in other units). Without such a study, every study
    naming the row's allele. A study naming another allele is never read, and two different units mean none.
    One paper can print the row's number for two outcomes (gut 0.3.11, rs263771: 0.018 for the dental score with
    dentures and for the examined teeth alone); the row's own ``stat_significance`` then says which it carries, never
    the order of the studies, and a tie it does not settle stays without a unit (the model reviewer, 2026-12-26).
    """
    if not effect_allele:
        return ""
    same_allele = [s for s in studies if s.get("effect_unit") and s.get("effect_allele") == effect_allele]
    if isinstance(effect_size, (int, float)) and not isinstance(effect_size, bool):
        own = [s for s in same_allele
               if isinstance(s.get("effect_size"), (int, float)) and math.isclose(s["effect_size"], effect_size)
               and (s.get("effect_measure") or "") == (effect_measure or "")]
        own_units = {s["effect_unit"] for s in own}
        if len(own_units) > 1 and stat_significance:
            own_units = {s["effect_unit"] for s in own if s.get("stat_significance") == stat_significance} or own_units
        if len(own_units) == 1:
            return own_units.pop()
        # The row may carry a study's estimate turned to the other allele: OR 0.956 per C copy is 1/1.046 per T
        # copy (coronary 2.4.1, MECOM rs11721038, PMID 36474045; the model reviewer, 2026-12-18). Read only on
        # the inverse at the digits the row prints, so a per-copy unit carries over and the bar and its "as reported" note agree.
        inverted = [s for s in studies
                    if s.get("effect_unit") and s.get("effect_allele") and s["effect_allele"] != effect_allele
                    and (s.get("effect_measure") or "") == (effect_measure or "")
                    and _is_inverse(s.get("effect_size"), effect_size, effect_measure or "")]
        inverted_units = {s["effect_unit"] for s in inverted}
        if len(inverted_units) == 1:
            return inverted_units.pop()
    units = {s["effect_unit"] for s in same_allele}
    return units.pop() if len(units) == 1 else ""


def _is_inverse(theirs: object, ours: float, measure: str) -> bool:
    """Whether a study's estimate is the row's for the other allele: the reciprocal of a ratio, the negation of a
    difference or log ratio (`EFFECT_MEASURE_NULLS`); False for an unknown measure."""
    if not isinstance(theirs, (int, float)) or isinstance(theirs, bool):
        return False
    null = EFFECT_MEASURE_NULLS.get(measure.strip())
    if null == 1:
        # A module prints the turned ratio rounded (OR 0.75 per T is written 1.33 per C, bones 0.1.6), so the
        # reciprocal is compared at the row's own digits, never fewer than two: 1.4 is 1.40 with its zero lost.
        digits = max(2, len(repr(float(ours)).partition(".")[2]))
        return theirs > 0 and ours > 0 and (math.isclose(theirs * ours, 1.0, rel_tol=1e-6)
                                            or math.isclose(round(1 / theirs, digits), ours, rel_tol=1e-9))
    if null == 0:
        return theirs != 0 and math.isclose(theirs, -ours, rel_tol=1e-6)
    return False


def _short_population(text: str, limit: int = 60) -> str:
    """A study's free-text population cut to its first clause and at most ``limit`` characters."""
    first = re.split(r"[;(]", text, maxsplit=1)[0].strip().rstrip(",")
    return first if len(first) <= limit else first[: limit - 1].rstrip() + "…"


def _evidence_summary(studies: list[dict], animals: bool = False) -> Optional[dict]:
    """Papers, analyses and population for the collapsed row (just-dna-curation, 2026-12-14).

    Papers are distinct PubMed ids (a DOI where a paper has none), analyses the study rows (one paper often reports several). The
    population says how it is known (Anton, coronary 1.1.3: "Population not specified" beside a studies
    table listing "European; Asian"):

    - ``coded``: every study carries structured `ancestry`, shown in words;
    - ``partial``: some do, shown in words with "N studies uncoded";
    - ``text``: none do but some state a `population` in prose, shown shortened, "population not coded";
    - ``missing``: neither, *Population not specified*.

    ANIMALS (a module about another species): the codes are human ancestries, so the breed in words is all a study can
    state, and "not coded" says nothing about it (Dog traits: on all 38 rows; the model reviewer, 2026-12-30).

    ``ancestry_codes`` (the superpopulation codes, upper case) is what the sample's ancestry is matched
    against. Agreement between studies is not computed: no module states it, and reading it off
    conclusions would be the report's own inference.
    """
    if not studies:
        return None
    pmids = {s.get("pmid") or s.get("doi") for s in studies if s.get("pmid") or s.get("doi")}
    coded = [s for s in studies if any(a and a.strip() for a in (s.get("ancestry") or []))]
    codes = sorted({a.strip().upper() for s in coded for a in s["ancestry"] if a and a.strip()})
    words = sorted({ancestry_text(c) for c in codes})
    texts = list(dict.fromkeys(_short_population(s["population"]) for s in studies
                               if (s.get("population") or "").strip()))
    if coded and len(coded) == len(studies):
        coverage = "coded"
        shown = ", ".join(words[:3]) + (f" and {len(words) - 3} more" if len(words) > 3 else "")
    elif coded:
        uncoded = len(studies) - len(coded)
        coverage = "partial"
        shown = ", ".join(words[:3]) + f"; {uncoded} {'study' if uncoded == 1 else 'studies'} uncoded"
    elif texts:
        coverage = "text"
        shown = "; ".join(texts[:2]) + (f" and {len(texts) - 2} more" if len(texts) > 2 else "")
        shown += "" if animals else " (population not coded)"
    else:
        coverage, shown = "missing", "Population not specified"
    return {
        "papers": len(pmids),
        "analyses": len(studies),
        "population": shown,
        "population_coverage": coverage,
        "ancestry_codes": codes,
        "uncoded": len(studies) - len(coded),
        # The shared standard's label (just-dna-curation docs/FORMATS.md). The compiled module carries no
        # study roles, so only "single source" is known; the rest is "unknown", never read off signs.
        "agreement": "single source" if len(pmids) == 1 else "unknown",
    }


def apply_ancestry_match(variants: list[dict], superpopulation: Optional[str]) -> dict:
    """Stamp each row's `ancestry_match` and count the read rows by state (Anton, 2026-12-14).

    Only read rows are counted: an inferred row was never sequenced, and its evidence says nothing new.
    """
    counts = {"included": 0, "not_included": 0, "no_match_coded": 0, "text_only": 0, "no_population": 0,
              "not_inferred": 0}
    for v in variants:
        if v.get("texts_withheld"):
            v["ancestry_match"] = None      # its studies are left out, which says nothing of whom they looked at
            continue
        v["ancestry_match"] = ancestry_match(v.get("evidence_summary"), superpopulation)
        if v.get("restored"):
            continue
        if v["ancestry_match"] != "unknown":
            counts[v["ancestry_match"]] += 1
        elif superpopulation is None:
            counts["not_inferred"] += 1
        elif (v.get("evidence_summary") or {}).get("population_coverage") == "text":
            # The studies name populations in words but carry no codes (the model reviewer: "no study names
            # its ancestry" contradicted details that did name them).
            counts["text_only"] += 1
        else:
            counts["no_population"] += 1
    counts["assessable"] = counts["included"] + counts["not_included"] + counts["no_match_coded"]
    counts["read"] = counts["assessable"] + counts["text_only"] + counts["no_population"] + counts["not_inferred"]
    return counts


def _display_tiebreak(variant: dict) -> tuple[str, ...]:
    """A total order for rows the ranking key ties on (equal |weight|, equal evidence level).

    Without it the tie keeps input order, and since polars 2 a lazy `collect()` runs the streaming
    engine, which does not keep row order through the joins the report builds on: two runs over one
    sample listed rs429358 and rs7412 (both |0.5|) in opposite orders.
    """
    return (
        str(variant.get("rsid") or ""),
        str(variant.get("genotype_str") or ""),
        str(variant.get("gene") or ""),
        str(variant.get("drug") or ""),
        str(variant.get("conclusion") or ""),
    )


# What the section of gene pairs is called, on the page, its tab and At a glance. It was "Combined results", which a
# reader took for "combined from every category" (Livia, 2026-12-24); the name now says what is combined.
GENE_RESULTS_TITLE = "Gene types: positions read together"


# Under these a reading is marked weak (the lead, 2026-12-24, on Anton's "the caller's confidence must be shown").
# Marks only: nothing is dropped or re-judged here, the quality filter already decided what counts as read.
WEAK_DEPTH = 15           # fewer reads than this cover the position
WEAK_GENOTYPE_QUALITY = 20  # GQ under this: the caller gives more than 1 chance in 100 that the genotype is wrong
WEAK_HET_SHARE = 0.25     # a two-letter result where one letter has under this share of the reads


def _number(value: object) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return None if isinstance(value, float) and math.isnan(value) else float(value)
    return None


def caller_confidence(row: dict) -> Optional[dict]:
    """How surely the sequencer's caller read this position, from the VCF fields the run's output keeps on every
    row (QUAL, FILTER, GT, GQ, DP, AD, PS), with the reasons a reading is weak (Anton, 2026-12-24).

    None for an inferred genotype (there is no record to quote) and for a row carrying none of the fields.
    ``weak`` lists each reason in plain words: few reads (`WEAK_DEPTH`), a low genotype quality
    (`WEAK_GENOTYPE_QUALITY`), or a two-letter result whose rarer letter has under `WEAK_HET_SHARE` of the reads
    of the two letters called, or a FILTER the file's own caller did not pass (the default quality filter drops such a
    record, so only a run that accepts that filter shows one: seven public dogs' SOD1 read as an ordinary reading, the
    model reviewer, 2026-12-29). A field the file does not state is None and never weak: unknown is not low.
    """
    if row.get(EVIDENCE_COLUMN) == EVIDENCE_RESTORED:
        return None
    depth, gq, qual = _number(row.get("DP")), _number(row.get("GQ")), _number(row.get("qual"))
    reads = [int(n) for n in (row.get("AD") or []) if _number(n) is not None]
    letters = [str(row.get("ref") or "")] + [a for a in str(row.get("alt") or "").split("|") if a]
    gt = str(row.get("GT") or "")
    filt = str(row.get("filter") or "").strip()
    if depth is None and gq is None and qual is None and not reads and not gt and not filt:
        return None
    per_letter = [{"letter": letters[i] if i < len(letters) and letters[i] else f"letter {i + 1}", "reads": n}
                  for i, n in enumerate(reads)]
    weak: list[str] = []
    if filt and filt.upper() not in ("PASS", "."):
        weak.append(f"the file itself marks this reading as low quality ({filt})")
    if depth is not None and depth < WEAK_DEPTH:
        weak.append(f"only {int(depth)} reads cover this position (under {WEAK_DEPTH})")
    if gq is not None and gq < WEAK_GENOTYPE_QUALITY:
        weak.append(f"the caller's confidence in these two letters is low (GQ {int(gq)}, under {WEAK_GENOTYPE_QUALITY})")
    called = [int(i) for i in re.split(r"[/|]", gt) if i.isdigit()]
    share = None
    if len(called) == 2 and called[0] != called[1] and all(i < len(reads) for i in called):
        pair = reads[called[0]] + reads[called[1]]
        if pair:
            share = min(reads[called[0]], reads[called[1]]) / pair
            if share < WEAK_HET_SHARE:
                weak.append(f"one of the two letters is in only {round(share * 100)}% of the reads "
                            f"(under {round(WEAK_HET_SHARE * 100)}%)")
    return {
        "depth": None if depth is None else int(depth), "genotype_quality": None if gq is None else int(gq),
        "call_quality": qual, "filter": filt or None, "reads_per_letter": per_letter,
        "minor_share": None if share is None else round(share, 3),
        "phased": "|" in gt, "phase_set": row.get("PS"), "gt": gt or None, "weak": weak,
    }


def _build_variant(row: dict, studies_by_rsid: dict[str, list[dict[str, str]]], animals: bool = False) -> dict:
    """The view model for one annotated variant, shared by every report shape.

    **Render-if-present, never a fixed field list.** The 0.5 artifact carries 37 columns and the
    template used to render 11 because the view model predated the rest; every authored axis in
    ``_AUTHORED_AXES`` is carried through here and given an ``{% if %}`` row in the template macro,
    so a module that populates ``effect_size`` or ``negatives`` shows it the day it is published.
    Our corpus leaves most of them empty — every module we hold is a Gen-I port authored against 0.2
    and mechanically uplifted — but that is a property of the corpus, not of the format, and the
    compiler correctly never fills a cell an author left blank. Absent means *render nothing*, never
    a fabricated default.
    """
    weight = row.get("weight", 0.0) or 0.0
    genotype = row.get("genotype")
    rsid = row.get("rsid", "") or ""
    state = row.get("state")
    direction = row.get("direction")
    clin_sig = _effective_clin_sig(
        row.get("clin_sig"), row.get("pathogenic"), row.get("benign"), row.get("clinvar")
    )

    variant = {
        "rsid": rsid,
        # The authored identity, carried for the run manifest (`run_manifest.py`), never displayed.
        "variant_key": row.get("variant_key") or "",
        # The module's position, for Ensembl's prediction of what the variant is (`variant_biology`, RM19).
        "chrom": row.get("chrom") or "",
        "start": row.get("start"),
        "gene": row.get("gene", "") or "",
        "genotype_str": _genotype_str(genotype),
        "ref": row.get("ref", "") or "",
        "alt": _alt_str(row.get("alts")),
        "zygosity": _zygosity(genotype),
        "effect_allele": (row.get("effect_allele") or "").strip(),
        "x_pair": x_pair(row.get("chrom"), row.get("start"), genotype),
        "effect_copies": _effect_copies(genotype, row.get("effect_allele")),
        # Each allele of the genotype cell, marked where it is the study's effect allele (the
        # maintainer, 2026-12-13: "for bases different we can also have a color (or bold)").
        "genotype_marks": _genotype_marks(genotype, row.get("effect_allele")),
        "weight": weight,
        "weight_shown": True,
        "weight_color": _variant_color(weight, state, direction),
        "state": row.get("state", "") or "",
        # The 0.3 axis, derived when the column is empty. Format 1.0 removes `state`, so the
        # template renders this and never the raw column.
        "direction": _effective_direction(direction, state, weight),
        "conclusion": row.get("conclusion", "") or "",
        "tier": _flag_tier(row.get("flags")),
        "one_sex": _flag_one_sex(row.get("flags")),
        "category": (row.get("category") or "").strip() if isinstance(row.get("category"), str) else "",
        # The module's one-line result for this genotype (`annotations.phenotype`, e.g. "Two C: slightly
        # more napping"): the report voice's first layer, shown in the table's Result column (RM14).
        "phenotype": condition_words(row.get("phenotype")) if isinstance(row.get("phenotype"), str) else "",
        # A ClinVar row's condition names one by one, as its panel wrote them (`_conditions`).
        "conditions": _conditions({"phenotype": row.get("phenotype") if isinstance(row.get("phenotype"), str) else ""}),
        "clinvar": row.get("clinvar", False),
        "clin_sig": clin_sig,
        "clin_sig_label": _clin_sig_label(clin_sig),
        # One read copy of a (likely) pathogenic variant: carrier status when the condition is recessive,
        # possibly enough when it is dominant. The format carries no mode-of-inheritance field; the condition
        # names often say it, and the row states that (`inheritance`), never both branches (Anton, 2026-12-22).
        "one_copy_pathogenic": (
            clin_sig in _PATHOGENIC_CLIN_SIG and _zygosity(genotype) == "het"
            and row.get(EVIDENCE_COLUMN) != EVIDENCE_RESTORED
        ),
        # What the row's own condition names say of inheritance, with the copies read (`inheritance_label`).
        "inheritance": inheritance_label(
            finding_inheritance(_conditions({"phenotype": row.get("phenotype") if isinstance(row.get("phenotype"), str) else ""}),
                                row.get("gene")), _zygosity(genotype)),
        # Format 0.7 (RM130): whether the clinical authorities consulted agree with each other about
        # this subject. Only `discordant` is a badge; `concordant`/`single`/`none`/`unchecked` and a
        # module with no concordance table all render nothing — an authority that could not be
        # consulted is not agreement, and its absence is not a finding either. `opposed` says the
        # split crosses the pathogenic/benign line. Nothing resolves the split.
        "clin_sig_contested": row.get(_CONCORDANCE_COLUMN) == "discordant",
        "clin_sig_opposed": bool(row.get(_OPPOSED_COLUMN)) if row.get(_OPPOSED_COLUMN) is not None else None,
        # ClinVar's review behind this call, from the module's `clinical_assertions` table (RM14): a
        # one-star single submission and an expert panel's call otherwise read alike. None renders nothing.
        "clinvar_review": _best_assertion(row.get(_ASSERTIONS_COLUMN), clin_sig),
        # Keyed by rsID where the row has one, else by coordinate — a coordinate-authored variant's
        # citations are keyed the same way in `studies.parquet`. See `_study_key`.
        "studies": _row_studies(studies_by_rsid, rsid, row),
        # Pharmacogenomics facts, present only on a pharm_variants-led module. Empty strings
        # elsewhere, so the template can show them unconditionally.
        # Whether the caller supplied this genotype or the engine inferred it from the absence of any
        # record at the site. Never merged into another field: an inferred reference genotype and a
        # sequenced one carry different weight and the reader has to be able to see which is which.
        "restored": row.get(EVIDENCE_COLUMN) == EVIDENCE_RESTORED,
        "restored_flank_bp": row.get(FLANK_COLUMN),
        # The record as the file wrote it, when the engine read this insertion or deletion from another
        # spelling of it (`indel_spelling`); the row itself shows the module's spelling. None otherwise.
        "file_spelling": file_spelling(row),
        # The caller's own numbers for a read genotype, and why a reading is weak (`caller_confidence`).
        "caller": caller_confidence(row),
        # How many loci the authored key resolved onto (format 0.6, RM87 — `locus_count`, stamped by
        # the compiler, `1` on a row that was not expanded). `> 1` means the module authored **one**
        # row for an rsID that resolves to several positions, so the compiler paired that genotype
        # with every one of them and **at most one of the resulting rows is the variant the author
        # meant** — nothing on the row says which.
        #
        # Restoration withholds these outright (`restoration.hom_ref_rows`), because an unobserved
        # hom-ref row at N loci fabricates N results. A *called* row is different: the sample really
        # was sequenced there and really carries that genotype, so withholding would discard an
        # observation. It is labelled instead. The `ref`-agreement filter in the engine already drops
        # the members whose reference allele contradicts the call, which is most of them; what
        # survives to here is the same-`ref` case (a pseudoautosomal locus on X and Y, a paralogous
        # rsID over two positions with the same reference base), where every member matches equally
        # well and the ambiguity is real rather than resolvable.
        #
        # `None` on a pre-0.6 artifact, which is every module we have published — the template then
        # renders nothing, exactly as for an absent authored axis. Do not coalesce it to 1.
        "locus_count": row.get("locus_count"),
        "locus_index": row.get("locus_index"),
        "drug": row.get("drug", "") or "",
        "evidence_level": row.get("evidence_level", "") or "",
        "phenotype_category": row.get("phenotype_category", "") or "",
        "response": row.get("response", "") or "",
        # `pharm_variants.pmid` (format 0.7, RM132): the citation for *this row's own* drug/genotype
        # claim. A different axis from `evidence_level`, which is somebody else's grading *of* the
        # evidence where this points *at* it — so the template shows both or neither, never one
        # standing in for the other. Empty on `weights`-led rows, whose citations live in
        # `studies.parquet` and arrive through `studies` above.
        "pmid": row.get("pmid", "") or "",
        # The unit a beta is stated in; rows share a bar scale only within one unit (`apply_effect_bars`).
        "effect_unit": (row.get("effect_unit") or "").strip() if isinstance(row.get("effect_unit"), str) else "",
        # Whether the module says this genotype calls for a step, and its short text (`action_steps`).
        "actionability": row.get("actionability") or "",
        "conclusion_concise": row.get("conclusion_concise") or "",
    }
    for axis in _AUTHORED_AXES:
        variant[axis] = _axis_text(axis, row.get(axis))
    raw_flags = row.get("flags")
    raw_flags = raw_flags if isinstance(raw_flags, (list, tuple)) else ([raw_flags] if isinstance(raw_flags, str) else [])
    # The first flag that withholds the bar, by name (its reason and caveat in `_NO_BAR_FLAGS`), else None.
    # One copy of each mirror letter settles the count whichever strand the study wrote on (`_strand_settled`):
    # the flag then withholds only the bold letter, since which of the two is the study's stays unknown.
    variant["strand_settled"] = "strand_unconfirmed" in raw_flags and _strand_settled(variant)
    variant["study_only"] = STUDY_ONLY_FLAG in raw_flags
    variant["no_bar"] = next((f for f in raw_flags if f in _NO_BAR_FLAGS
                              and not (variant["strand_settled"] and f == "strand_unconfirmed")), None)
    if variant["strand_settled"]:
        variant["genotype_marks"] = [{**m, "effect": False} for m in variant.get("genotype_marks") or []]
    if variant["no_bar"] == "strand_unconfirmed":
        # Which of the reader's letters the study's allele is cannot be said, so nothing marks or counts it on the
        # reader's genotype: no bold letter, no "1 of 2" (the model reviewer, 2026-12-19: lipid rs28601761 bolded a
        # letter "the study measured" beside "cannot be matched"). The study's allele stays in its evidence.
        variant["effect_copies"] = None
        variant["genotype_marks"] = [{**m, "effect": False} for m in variant.get("genotype_marks") or []]
    variant["evidence_summary"] = _evidence_summary(variant["studies"], animals)
    if not variant["effect_unit"]:
        variant["effect_unit"] = _study_effect_unit(variant["studies"], variant["effect_allele"],
                                                    row.get("effect_size"), row.get("effect_measure") or "",
                                                    str(row.get("stat_significance") or ""))
    # The meta-table's per-row facts (format 0.8, `meta_resolved.parquet`), absent on every module
    # without a `meta.csv`. `tradeoff` is true or null, never false: null renders nothing.
    for target in _META_RESOLVED_COLUMNS.values():
        value = row.get(target)
        variant[target] = "" if value is None else value
    # One read copy for a recessive condition: a matter for the person's children, never "higher risk" for them.
    variant["carrier"] = variant["one_copy_pathogenic"] and variant["inheritance"]["kind"] == "recessive"
    variant["ai_explain_links"] = _build_variant_ai_links(variant)
    return variant


def _study_key(rsid: object, chrom: object, start: object, ref: object) -> Optional[str]:
    """The key a study row and a variant row are matched on: the rsID, else the coordinate.

    A ``StudyRow`` names its subject the same way a ``VariantRow`` does — by rsID where the module
    authored one, and by coordinate where it did not (`REQUIRED_ANY_OF` was ``({rsid}, {chrom})``
    before RM47 relaxed it to ``()``). Keying study lookup on the rsID alone therefore drops every
    coordinate-authored citation: measured on cardio, **34,697 of 121,467 study rows (28.6%) carry a
    null rsid**, so 14,590 of 53,098 loci rendered with no grounding at all even though the module
    grounds every one of them. cancer and pathogenic have the same shape.

    Returns ``None`` when neither identity is available, so an unkeyable row is skipped rather than
    collected under a key that would collide with another variant's.
    """
    text = str(rsid).strip() if rsid is not None else ""
    if text:
        return text
    if chrom is None or start is None:
        return None
    contig, position = str(chrom).strip(), str(start).strip()
    if not contig or not position:
        return None
    # `ref` is part of the key because two records can share a position and differ only in reference
    # allele — the ClinVar dup/del mirror shape. An empty ref still keys, as an empty final field.
    return f"{contig}:{position}:{str(ref).strip() if ref is not None else ''}"


def once_per_study(studies: list[dict]) -> list[dict]:
    """A row's studies with those that would print the same line folded into one, `analyses_alike` counting them:
    a paper's one-copy and two-copy analyses stood as two identical lines (thrombophilia 3.0.6, 2026-12-25)."""
    lines: dict[tuple, dict] = {}
    for s in studies:
        key = tuple(str(s.get(c) or "") for c in ("pmid", "doi", "population", "study_design", "statistical_test",
                                                  "confidence", "confidence_unit", "conclusion"))
        lines.setdefault(key, {**s, "analyses_alike": 0})["analyses_alike"] += 1
    return list(lines.values())


def _row_studies(studies: dict[str, list[dict]], rsid: object, row: dict) -> list[dict]:
    """A row's studies: those keyed by its rsID, then those keyed by its position.

    A module may key a study by position although its variant row carries an rsID (eyes_ears 0.1.1:
    GTF2E2 rs35740987 is the deletion 8:30596692 CA>C, its study keyed `chrom:start:ref`); read by the
    rsID alone, the row lost its evidence (the model reviewer, 2026-12-18).
    """
    by_rsid = studies.get(_study_key(rsid, None, None, None) or "", []) if str(rsid or "").strip() else []
    by_locus = studies.get(_study_key(None, row.get("chrom"), row.get("start"), row.get("ref")) or "", [])
    return by_rsid + [s for s in by_locus if s not in by_rsid]


def _annotated_loci(annotated: pl.DataFrame) -> list[str]:
    """The ``chrom:start:ref`` keys of every row, for coordinate-keyed studies.

    A row with an rsID needs one too: its study may be keyed by position (`_row_studies`). Returns an
    empty list when the frame has no coordinate columns, which is the pre-0.5 artifact shape.
    """
    if not {"chrom", "start"}.issubset(annotated.columns):
        return []
    keys: set[str] = set()
    for row in annotated.select(
        [c for c in ("rsid", "chrom", "start", "ref") if c in annotated.columns]
    ).iter_rows(named=True):
        key = _study_key(None, row.get("chrom"), row.get("start"), row.get("ref"))
        if key is not None:
            keys.add(key)
    return sorted(keys)


def load_studies_for_variants(
    rsids: list[str],
    module_name: str,
    module_info: Optional[ModuleInfo] = None,
    loci: Optional[list[str]] = None,
) -> dict[str, list[dict[str, str]]]:
    """
    Load studies data for a set of variants from an HF module.

    Returns a mapping of :func:`_study_key` -> list of study dicts: keyed by rsID for a row that has
    one, and by ``chrom:start:ref`` for a coordinate-authored row.
    """
    with start_action(action_type="load_studies_for_variants", module=module_name):
        if not rsids and not loci:
            return {}

        studies_lf = _scan_optional_module_table(
            module_name,
            ModuleTable.STUDIES,
            module_info=module_info,
        )
        if studies_lf is None:
            return {}

        wanted_rsids, wanted_loci = set(rsids or []), set(loci or [])
        # Collect both identities in one pass. A coordinate-keyed study row is only reachable where
        # `studies.parquet` carries the coordinate columns at all — they arrived in 0.5, so a 0.3-era
        # artifact simply has no coordinate branch to take, and `_study_key` falls back to the rsid.
        columns = set(studies_lf.collect_schema().names())
        has_coords = {"chrom", "start"}.issubset(columns)
        studies_df = studies_lf.collect()

        result: dict[str, list[dict[str, str]]] = {}
        for row in studies_df.iter_rows(named=True):
            key = _study_key(
                row.get("rsid"),
                row.get("chrom") if has_coords else None,
                row.get("start") if has_coords else None,
                row.get("ref") if has_coords else None,
            )
            if key is None or (key not in wanted_rsids and key not in wanted_loci):
                continue
            result.setdefault(key, []).append({
                # `or ""`: a column that is present but null reads back as None, which Jinja prints
                # as the word "None" (RM12: legacy study rows showed the conclusion "None").
                # A preprint has no PubMed id: Longevity Map writes "NONE" and gives its DOI (rs75571981).
                "pmid": "" if str(row.get("pmid") or "").strip().upper() == "NONE" else row.get("pmid") or "",
                "doi": str(row.get("doi") or "").strip(),
                "population": row.get("population") or "",
                "p_value": row.get("p_value") or "",
                "conclusion": row.get("conclusion") or "",
                "study_design": row.get("study_design") or "",
                # Format 0.7 columns (RM140, RM160), render-if-present like every other axis.
                # `statistical_test` says which analysis produced this row's `p_value` /
                # `effect_size`; `study_design` describes the study and one study runs several
                # analyses, so a p-value from one and an effect size from another sit on one row
                # with nothing but this column to say so. `confidence` is the *citing source's*
                # own review state in its own units (CIViC's `submitted` / `accepted`) and is
                # meaningless without `confidence_unit` beside it — the model refuses one without
                # the other, and the template renders them as a pair or not at all.
                "statistical_test": row.get("statistical_test") or "",
                "confidence": row.get("confidence") or "",
                "confidence_unit": row.get("confidence_unit") or "",
                # The study's own unit and allele: a row with no `effect_unit` takes its study's (the model
                # reviewer, 2026-12-14: "Use study effect_unit"), see `_study_effect_unit`.
                "effect_unit": (row.get("effect_unit") or "").strip() if isinstance(row.get("effect_unit"), str) else "",
                "effect_allele": (row.get("effect_allele") or "").strip() if isinstance(row.get("effect_allele"), str) else "",
                # The study's own estimate: a row's unit is taken from the study whose estimate it is.
                "effect_size": row.get("effect_size"),
                # Not shown: it tells two outcomes of one paper with the same number apart (`_study_effect_unit`).
                "stat_significance": str(row.get("stat_significance") or ""),
                "effect_measure": (row.get("effect_measure") or "").strip() if isinstance(row.get("effect_measure"), str) else "",
                # Structured ancestry, the collapsed row's population when `population` is blank.
                "ancestry": [a for a in (row.get("ancestry") or []) if isinstance(a, str)]
                if isinstance(row.get("ancestry"), (list, tuple)) else ([row["ancestry"]] if isinstance(row.get("ancestry"), str) else []),
            })

        return result


def are_longevity_pathways(categories: set[str]) -> bool:
    """Whether a module's row categories are all Generation I's pathway categories.

    `build_longevity_report_data` files each row under one of `LONGEVITY_CATEGORIES` and shows nothing
    else, so a row whose `category` is outside them vanishes from the section. Longevity Map 2.0.0
    (the re-curation, `data/modules/longevitymap_v2/`) keeps the name `longevitymap` and fills
    `category` with the system a locus acts through (`general_ageing`, `heart_vessels`, ...): routed
    there, all 163 rows it matched on a public genome rendered as "0 Total variants". Null categories
    count as `other`, which is one of Generation I's.
    """
    return categories <= set(LONGEVITY_CATEGORIES)


def uses_longevity_pathways(module_name: str, module_info: Optional[ModuleInfo] = None) -> bool:
    """Whether a module's report belongs in the pathway section, judged by its annotations table.

    A module whose annotations carry no `category` (or that has no annotations table) keeps the pathway
    section, as before. One with any category outside Generation I's takes the generic module section,
    which renders its authored axes.
    """
    annotations = _scan_optional_module_table(module_name, ModuleTable.ANNOTATIONS, module_info=module_info)
    if annotations is None or "category" not in annotations.collect_schema().names():
        return True
    present = annotations.select(pl.col("category").drop_nulls().unique()).collect().to_series().to_list()
    return are_longevity_pathways(set(present))


def build_longevity_report_data(
    weights_parquet: Path,
    module_name: str = "longevitymap",
    module_info: Optional[ModuleInfo] = None,
) -> dict:
    """
    Build the full data structure needed for the longevity report template.

    Reads the annotated weights parquet, enriches with annotations and studies,
    groups variants by longevity pathway category, and computes summary statistics.

    Args:
        weights_parquet: Path to the user's longevitymap_weights.parquet
        module_name: Module name (default: "longevitymap")
        module_info: Optional ModuleInfo

    Returns:
        Dict with keys: categories, summary, module_name
    """
    with start_action(action_type="build_longevity_report_data", path=str(weights_parquet)):
        # Load and enrich weights
        enriched_df = load_annotated_weights(weights_parquet, module_name, module_info)

        # Keep the rows that matched a module entry (weight-agnostic: superhuman etc. have no weight)
        annotated = _annotated_rows(enriched_df)
        annotated, meta_findings = apply_meta_combinations(annotated, module_name, module_info)

        # Get all rsids for study lookup
        rsids = annotated.select("rsid").unique().to_series().to_list()
        studies_by_rsid = load_studies_for_variants(
            rsids, module_name, module_info, loci=_annotated_loci(annotated)
        )

        # Assign null categories to "other"
        annotated = annotated.with_columns(
            pl.col("category").fill_null("other").alias("category")
        )

        # Group variants by category
        categories: dict[str, dict] = {}
        for cat_key, cat_meta in LONGEVITY_CATEGORIES.items():
            cat_variants = annotated.filter(pl.col("category") == cat_key)

            if cat_variants.height == 0:
                categories[cat_key] = {
                    "title": cat_meta["title"],
                    "description": cat_meta["description"],
                    "variants": [],
                    "positive_count": 0,
                    "negative_count": 0,
                    "total_count": 0,
                }
                continue

            variants: list[dict] = [
                _build_variant(row, studies_by_rsid)
                for row in cat_variants.iter_rows(named=True)
            ]

            # Sort by absolute weight descending for better readability
            variants.sort(key=lambda v: (-abs(v["weight"]), *_display_tiebreak(v)))

            called = _called(variants)
            positive = sum(1 for v in called if _reader_sign(v) > 0)
            negative = sum(1 for v in called if _reader_sign(v) < 0)

            categories[cat_key] = {
                "title": cat_meta["title"],
                "description": cat_meta["description"],
                "variants": variants,
                "positive_count": positive,
                "negative_count": negative,
                "total_count": len(variants),
            }

        # Summary statistics
        total_positive = sum(c["positive_count"] for c in categories.values())
        total_negative = sum(c["negative_count"] for c in categories.values())
        total_variants = sum(c["total_count"] for c in categories.values())
        # Sum the view model, not the frame: a lead family with no `weight` column at all (every 0.4
        # family) made `annotated.select("weight")` raise ColumnNotFoundError. Latent while only
        # longevitymap took this path, live the moment routing stopped being a hardcoded name.
        total_weight = sum(
            v["weight"] for c in categories.values() for v in _called(c["variants"])
        )

        all_variants = [v for c in categories.values() for v in c["variants"]]
        module_weighted = module_authors_weights(module_name, module_info)
        apply_weight_visibility(all_variants, module_weighted)
        directional = apply_directionality(all_variants, module_is_directional(module_name, module_info))
        # Each pathway table puts its higher-risk rows first; the section lists them all (issue 46).
        risk_rows = [v for key, c in categories.items()
                     for v in apply_risk_order(c["variants"], directional, f"{module_name}-{key}")]
        apply_effect_bars(all_variants)
        # Longevity Map's categories are pathways, not traits: every row is about longevity.
        apply_trait_labels(all_variants, get_module_display_name(module_name), use_category=False)
        summary = {
            "total_variants": total_variants,
            "directional": directional,
            "weighted": _authors_weights(all_variants, module_weighted, module_info),
            "total_positive": total_positive,
            "total_negative": total_negative,
            "total_weight": round(total_weight, 2) if total_weight else 0.0,
            # Held apart from the total rather than folded into it: a restored row is the reference
            # genotype inferred from the absence of any call, and pooling it with sequenced results
            # in a headline count is exactly the merge `genotype_evidence` exists to prevent.
            "total_restored": _restored_count(categories.values()),
        }

        return {
            "categories": categories,
            "summary": summary,
            "module_name": module_name,
            "meta_findings": meta_findings,
            "risk_rows": risk_rows,
            # Every pathway table is about one trait, longevity: one label, shown beside each (issue 44).
            "heritability": heritability_for(
                readme_heritability(local_module_dir(module_info)),
                ["Longevity", get_module_display_name(module_name)], only_table=True),
            "commonness": commonness_for(
                readme_commonness(local_module_dir(module_info)),
                ["Longevity", get_module_display_name(module_name)], only_table=True),
            "tier_letters": readme_tier_letters(local_module_dir(module_info)),
        }


def build_module_report_data(
    weights_parquet: Path,
    module_name: str,
    module_info: Optional[ModuleInfo] = None,
    sex: str = "",
) -> dict:
    """
    Build report data for a generic HF annotation module
    (lipidmetabolism, coronary, vo2max, etc.).

    These modules don't use longevity pathway categories;
    variants are displayed in a single flat table.

    Args:
        weights_parquet: Path to the user's {module}_weights.parquet
        module_name: Module name
        module_info: Optional ModuleInfo
        sex: The sample's ("male", "female", "" unknown), for rows the module marks for one sex

    Returns:
        Dict with keys: variants, summary, module_name
    """
    with start_action(action_type="build_module_report_data", module=module_name, path=str(weights_parquet)):
        enriched_df = load_annotated_weights(weights_parquet, module_name, module_info)
        annotated = _annotated_rows(enriched_df)
        annotated, meta_findings = apply_meta_combinations(annotated, module_name, module_info)

        rsids = annotated.select("rsid").unique().to_series().to_list()
        studies_by_rsid = load_studies_for_variants(
            rsids, module_name, module_info, loci=_annotated_loci(annotated)
        )

        variants: list[dict] = [
            _build_variant(row, studies_by_rsid, about_animals(module_info)) for row in annotated.iter_rows(named=True)
        ]
        apply_sample_sex(variants, sex)

        # A pharmacogenomics module carries no weights, so ordering by |weight| would leave it in
        # scan order. Evidence level is its ranking axis: 1A is a prescribing guideline, 2B the
        # weakest tier we admit. A module's own `tier:` flag comes next, so a weightless module
        # (Big Five, sleep_rhythm_quirks) lists its best-supported rows first instead of by rsid.
        # Read rows come before inferred ones: an inferred hom-ref row with a risk state stood 8th in
        # coronary 2.2.0 on Anton's genome ("1.9x risk"), above sequenced results (RM14).
        # With every weight 0 (`weighting.scale: none`) the order fell to evidence, tier, then rsID, so
        # a moderate PCSK9 row stood 70th of 164 in coronary 2.3.6 behind neutral ones. Within a tier,
        # rows with a risk or protective direction now come first, then the larger authored effect
        # (just-dna-curation's review, RM14). A weighted module still orders by |weight| first.
        # Tier, then the larger effect (Anton, 2026-12-21: "sort by tier -> effect size"); weight and evidence level
        # only break ties. `apply_risk_order` then lifts the higher-risk rows, keeping this order within each class.
        variants.sort(
            key=lambda v: (bool(v.get("restored")), _tier_rank(v["tier"], about_animals(module_info)), -_effect_magnitude(v),
                           -abs(v["weight"]), -_evidence_rank(v["evidence_level"]),
                           v.get("direction") not in _SIGNED_DIRECTIONS, *_display_tiebreak(v))
        )

        # Direction counts are weight-aware with a state fallback so weight-less protective
        # modules (superhuman) still tally as beneficial rather than 0 positive / 0 negative.
        called = _called(variants)
        positive = sum(1 for v in called if _reader_sign(v) > 0)
        negative = sum(1 for v in called if _reader_sign(v) < 0)

        module_weighted = module_authors_weights(module_name, module_info)
        apply_weight_visibility(variants, module_weighted)
        directions = module_directions(module_name, module_info)
        directional = apply_directionality(variants, None if directions is None else bool(directions))
        risk_rows = apply_risk_order(variants, directional, module_name)
        apply_effect_bars(variants)
        apply_trait_labels(variants, get_module_display_name(module_name))
        apply_section_conditions(variants, module_name, readme_commonness(local_module_dir(module_info)))
        summary = {
            "total_variants": len(variants),
            "directional": directional,
            # Whether the module marks any row as risk; without it the counts are never said in risk words.
            "risk_authored": ("risk" in directions) if directions is not None
            else any(v.get("direction") == "risk" for v in variants),
            "weighted": _authors_weights(variants, module_weighted, module_info),
            "total_positive": positive,
            "total_negative": negative,
            "total_weight": round(sum(v["weight"] for v in called), 2),
            "total_restored": _restored_count([{"variants": variants}]),
            # Only an empty section needs it, and reading the lead table costs a scan.
            "clinvar_panel_positions": None if variants else clinvar_panel_positions(module_name, module_info),
        }

        return {
            "variants": variants,
            "summary": summary,
            "module_name": module_name,
            "meta_findings": meta_findings,
            "risk_rows": risk_rows,
            "standouts": standout_rows(variants, get_module_display_name(module_name)),
            "applies_to": readme_section(local_module_dir(module_info), APPLIES_TO_HEADING),
            "groups": describe_groups(group_by_category(variants), local_module_dir(module_info)),
            "only_section": only_section(variants, local_module_dir(module_info)),
            # The one table's label; a grouped module labels each group instead (describe_groups).
            "heritability": heritability_for(
                readme_heritability(local_module_dir(module_info)),
                [*dict.fromkeys(v["category"] for v in variants if v.get("category")),
                 get_module_display_name(module_name)],
                only_table=True,
            ),
            "commonness": commonness_for(
                readme_commonness(local_module_dir(module_info)),
                [*dict.fromkeys(v["category"] for v in variants if v.get("category")),
                 get_module_display_name(module_name)],
                only_table=True,
            ),
            "uncovered": uncovered_calls(enriched_df, module_name, module_info),
            "tier_text": readme_tier_text(local_module_dir(module_info)),
            "tier_letters": readme_tier_letters(local_module_dir(module_info)),
        }


def _place_answers(output: Path, module_name: str, module_info: Optional[ModuleInfo], variants: list[dict]) -> list[dict]:
    """One answer per medicine and gene (`medicine_answers`) over the module's own places, those the file gives no
    result at included, each with the run's reason. [] for a module that words no place shortly."""
    lead = scan_module_table(module_name, ModuleTable.LEAD, module_info=module_info)
    names = set(lead.collect_schema().names())
    fields = ["drug", "gene", "phenotype_category", "evidence_level", "rsid", "chrom", "start"]
    if not {"drug", "gene", "chrom", "start", "conclusion_concise"} <= names:
        return []
    places = (lead.filter(pl.col("conclusion_concise").is_not_null() & pl.col("start").is_not_null())
              .select([c for c in fields if c in names]).unique().sort("drug", "gene", "chrom", "start").collect())
    reasons = read_unread_sites(output.parent, module_name) or {}

    def site(row: dict) -> tuple[str, int]:
        return normalize_chrom(str(row.get("chrom") or "")), int(row.get("start") or 0)

    return medicine_answers(places.iter_rows(named=True), variants, lambda s: coverage_reason_text(reasons.get(s)), site)


def build_pharmacogenomics_report_data(
    weights_parquet: Path,
    module_name: str,
    module_info: Optional[ModuleInfo] = None,
) -> dict:
    """Build report data for a ``pharm_variants``-led module, grouped by drug.

    A weight-ranked flat table is the wrong shape here: a pharmacogenomics module states no weights
    at all (every one is 0.0), so ordering by ``|weight|`` leaves the section in scan order. The
    ranking axis is the ClinPGx evidence level — 1A is a prescribing guideline, 4 a case report —
    and the unit a reader acts on is the *drug*, not the variant.
    """
    with start_action(
        action_type="build_pharmacogenomics_report_data",
        module=module_name,
        path=str(weights_parquet),
    ):
        enriched_df = load_annotated_weights(weights_parquet, module_name, module_info)
        annotated = _annotated_rows(enriched_df)

        rsids = annotated.select("rsid").unique().to_series().to_list()
        studies_by_rsid = load_studies_for_variants(
            rsids, module_name, module_info, loci=_annotated_loci(annotated)
        )

        variants = [
            _build_variant(row, studies_by_rsid, about_animals(module_info)) for row in annotated.iter_rows(named=True)
        ]
        # A drug-response module weighs nothing and states no direction: every row showed "Weight 0.0" and its AI
        # prompt "Module weight: 0.0" and "Direction: unknown" (just-dna-curation's lead, 2026-12-22, on 433 rows of the
        # pair). The variant sections' rules apply here too: no weight column or prompt line, no placeholder direction.
        apply_weight_visibility(variants, module_authors_weights(module_name, module_info))
        apply_directionality(variants, module_is_directional(module_name, module_info))

        drugs: dict[str, dict] = {}
        for variant in variants:
            # A variant with no drug named is still a real match; grouping it under "" would render
            # an unlabelled section, so it goes to an explicit bucket the template can title.
            key = variant["drug"] or "(drug not stated)"
            bucket = drugs.setdefault(
                key, {"drug": key, "variants": [], "best_evidence": "", "genes": []}
            )
            bucket["variants"].append(variant)

        # Read rows first, in every drug and across drugs: Drug Response opened on 10 inferred rows of
        # 10 on a public genome, and its headline numbers counted annotation rows, mostly inferred
        # (RM14 item 4). A drug whose every row is inferred follows every drug with a read result.
        for bucket in drugs.values():
            bucket["variants"].sort(
                key=lambda v: (bool(v.get("restored")), -_evidence_rank(v["evidence_level"]), *_display_tiebreak(v))
            )
            read = _called(bucket["variants"])
            bucket["best_evidence"] = (read or bucket["variants"])[0]["evidence_level"]
            bucket["genes"] = sorted({v["gene"] for v in bucket["variants"] if v["gene"]})
            bucket["total_count"] = len(bucket["variants"])
            bucket["read_count"] = len(read)

        answers = _place_answers(weights_parquet, module_name, module_info, variants)
        for bucket in drugs.values():
            bucket["answers"] = [a for a in answers if a["drug"] == bucket["drug"]]
        # The module's short line is a row's result: without it every row opened on one sentence about the medicine.
        for variant in variants:
            variant["phenotype"] = variant["phenotype"] or short_result(variant["conclusion_concise"], variant["drug"])

        ordered = sorted(
            drugs.values(),
            key=lambda b: (b["read_count"] == 0, -_evidence_rank(b["best_evidence"]), -b["total_count"], b["drug"]),
        )

        def _position(v: dict) -> tuple[str, str, str]:
            return (v["rsid"], v["gene"], v["genotype_str"])

        read_positions = {_position(v) for v in _called(variants)}
        summary = {
            "total_variants": len(variants),
            # Positions, not annotation rows: one position carries a row per drug it is annotated for.
            "positions_read": len(read_positions),
            "positions_inferred": len({_position(v) for v in variants if v.get("restored")} - read_positions),
            "total_drugs": len(ordered),
            "drugs_read": sum(1 for b in ordered if b["read_count"]),
            "guideline_drugs": sum(
                1 for b in ordered
                if any((v["evidence_level"] or "").upper() in ("1A", "1B") for v in _called(b["variants"]))
            ),
        }

        return {
            "drugs": ordered,
            "answers": answers,
            "summary": summary,
            "module_name": module_name,
        }


def load_module_credits(
    module_name: str, module_info: Optional[ModuleInfo] = None
) -> list[dict]:
    """Licensing/attribution rows a report owes for redistributing this module's data.

    Restricted to ``layer == "annotation"``. SCHEMAS.md § SourceRow is explicit that only that layer
    carries the derivative-work obligation: a source consulted to place a coordinate (Ensembl, at
    layer ``resolution``) is recorded for provenance without tainting the module's own terms, so
    crediting it as a licence condition would misstate what is owed.

    The permission booleans are **tri-state** and are kept that way: ``None`` means the terms could
    not be established, which is not the same as "does not forbid".
    """
    sources_lf = _scan_optional_module_table(
        module_name, ModuleTable.SOURCES, module_info=module_info
    )
    if sources_lf is None:
        return []

    cols = sources_lf.collect_schema().names()
    if "layer" in cols:
        sources_lf = sources_lf.filter(pl.col("layer") == "annotation")

    credits: list[dict] = []
    for row in sources_lf.collect().iter_rows(named=True):
        credits.append(
            {
                "module": module_name,
                "source": row.get("source", "") or "",
                "license": row.get("license", "") or "",
                "license_url": row.get("license_url", "") or "",
                "attribution": row.get("attribution", "") or "",
                "notice": row.get("notice", "") or "",
                "dataset": row.get("dataset", "") or "",
                "share_alike": row.get("share_alike"),
                "commercial_use": row.get("commercial_use"),
                "redistribution": row.get("redistribution"),
                "declared_use": row.get("declared_use", "") or "",
            }
        )
    return credits


def build_report_credits(
    module_names: list[str], module_infos: dict[str, ModuleInfo]
) -> list[dict]:
    """One credits list for the whole report, deduplicated across the modules actually rendered.

    Two modules built from the same upstream release owe one attribution, not two, so rows are keyed
    on the terms rather than the module — but the modules that pulled each one are listed, because
    that is what makes the obligation checkable.
    """
    merged: dict[tuple, dict] = {}
    for name in module_names:
        for credit in load_module_credits(name, module_infos.get(name)):
            key = (
                credit["source"],
                credit["license"],
                credit["attribution"],
                credit["notice"],
            )
            existing = merged.get(key)
            if existing is None:
                credit["modules"] = [name]
                merged[key] = credit
            elif name not in existing["modules"]:
                existing["modules"].append(name)

    credits = list(merged.values())
    credits.sort(key=lambda c: (c["source"], c["license"]))
    return credits


# Display names for modules (loaded from modules.yaml via module_config)
MODULE_DISPLAY_NAMES: dict[str, str] = build_display_names_dict(DISCOVERED_MODULES)


def _read_annotation_manifest(modules_dir: Path) -> Optional[AnnotationManifest]:
    """The run's ``manifest.json``, or ``None`` when there is none or it cannot be read.

    Parsed through ``AnnotationManifest`` rather than as raw JSON on purpose: manifests written
    before the engine learned about lead tables carry no ``lead_table`` key at all, and the model's
    default supplies ``"weights"`` — which is what those runs actually were. Reading the dict
    directly would yield ``None`` and route them nowhere. The same holds for the provenance fields,
    which are absent from every manifest written before they existed and read back as ``None``.

    A missing or unreadable manifest is not an error: the report is also generated from a directory
    of parquets alone, and the caller falls back to the discovered ``ModuleInfo``.
    """
    manifest_path = modules_dir / "manifest.json"
    if not manifest_path.exists():
        return None

    try:
        return AnnotationManifest.model_validate_json(
            manifest_path.read_text(encoding="utf-8")
        )
    except (ValueError, OSError) as exc:
        log_message(
            message_type="warning",
            action="unreadable_annotation_manifest",
            path=str(manifest_path),
            reason=str(exc),
        )
        return None


def _module_outputs_from_manifest(modules_dir: Path) -> dict[str, ModuleOutputMapping]:
    """One ``ModuleOutputMapping`` per annotated module, keyed by module name."""
    manifest = _read_annotation_manifest(modules_dir)
    return {m.module: m for m in manifest.modules} if manifest else {}


def build_module_exclusions(manifest: Optional[AnnotationManifest]) -> list[dict]:
    """One row per module the run was asked for and did not annotate, with the engine's reason.

    The engine records these on the manifest (`skipped_modules` / `failed_modules`) and both CLIs
    print them, but the HTML report used to render only what succeeded — so a selected module that
    failed left no trace a reader could see. The run itself still succeeds by design (one module's
    failure must not cost the others), which makes the report the only place a reader would ever
    find out, and its silence read as "this module found nothing" rather than "this module was
    never read".

    The two kinds are held apart because they mean different things. *Skipped* is a statement about
    the module — its lead table carries no per-variant key, so there is nothing to join and no
    amount of retrying changes that. *Failed* is a statement about this run — an unreadable path, a
    schema clash — and is usually worth acting on.
    """
    if manifest is None:
        return []
    rows: list[dict] = []
    for name, reason in sorted(manifest.skipped_modules.items()):
        rows.append(
            {
                "name": name,
                "display_name": get_module_display_name(name),
                "kind": "skipped",
                "reason": reason,
            }
        )
    for name, reason in sorted(manifest.failed_modules.items()):
        rows.append(
            {
                "name": name,
                "display_name": get_module_display_name(name),
                "kind": "failed",
                "reason": reason,
            }
        )
    return rows


def phenotype_readings(candidates: list[dict], gene: str = "", by_pair: bool = False) -> list[dict]:
    """Group a gene's candidate diplotypes into the distinct results a reader has to choose between.

    A reader cares about *results* ("blood group AB"), not allele pairs: two diplotypes that give
    the same phenotype (RHCE Ce/cE and CE/ce) are one reading, and repeating the explanation twice
    is noise. Order is the caller's; each reading keeps its distinct conclusions (normally one) and
    the diplotypes behind it for the technical fold. A candidate needing a structural call keeps
    that flag, so the template can say the file cannot confirm it.

    ``by_pair`` keeps the pairs of one label apart: an undecided result whose pairs share the label disagrees about
    what the label means (`phenotype_caller._pairs_contradict`), so each is shown under its own pair.
    """
    readings: dict[str, dict] = {}
    for c in candidates:
        label = c.get("phenotype") or f"{c['haplotype_a']} / {c['haplotype_b']}"
        reading = readings.setdefault(
            f"{label} {c['haplotype_a']}/{c['haplotype_b']}" if by_pair else label,
            {"phenotype": label, "conclusions": [], "diplotypes": [], "needs_structural_call": False},
        )
        # A panel line restating "gene pair: label" adds nothing under that label's heading (statin 0.2.1, the model
        # reviewer, 2026-12-20).
        text = _reader_text(c, gene)
        if text and text not in reading["conclusions"]:
            reading["conclusions"].append(text)
        if c.get("conclusion_concise") and not reading.get("concise"):
            reading["concise"] = c["conclusion_concise"]
        pair = f"{c['haplotype_a']}/{c['haplotype_b']}"
        if pair not in reading["diplotypes"]:  # one pair per drug row repeated it (drug_response 0.1.0)
            reading["diplotypes"].append(pair)
        reading["needs_structural_call"] = reading["needs_structural_call"] or bool(c.get("not_assessable"))
    return list(readings.values())



def _restates_label(text: str, gene: str, candidate: dict) -> bool:
    """A panel line's generic text, "CYP2C19 *1/*17: Rapid Metabolizer", says only the headline again."""
    label = (candidate.get("phenotype") or "").strip()
    a, b = candidate.get("haplotype_a"), candidate.get("haplotype_b")
    # Either order: the panel wrote "SLCO1B1 *4/*37" for the pair the caller holds as *37/*4 (statin 0.2.1).
    said = {label} | {f"{gene} {pair}{sep}{label}" for pair in (f"{a}/{b}", f"{b}/{a}") for sep in (": ", " ")}
    return bool(label) and text.strip().rstrip(".") in said


def _one_label_undecided(status: str, candidates: list[dict]) -> bool:
    """An undecided gene whose confirmable pairs all carry one label: what they disagree on is not in the label."""
    return status == "ambiguous" and len({c.get("phenotype") for c in candidates if not c.get("not_assessable")}) == 1


def conclusion_parts(candidates: list[dict], gene: str = "", medicines: Optional[dict[str, list[str]]] = None) -> dict:
    """`factor_conclusions` of a called result, and whose each text is where the file fits several pairs of gene
    versions that say different things (GitHub issue 60: "the other (*1) is the common form" and "the other (*17)
    works harder" stood as one answer). ``own_for`` goes with ``own``: "*1/*4", "*1/*4 or *17/*4", or "" for a text
    every fitting pair has. ``fits`` is how many pairs fit, 0 where nothing differs between them.
    ``medicines`` (`medicine_texts`) lets medicines that say the same share a paragraph, and gives one with a text per
    use its opening once, each use being one of ``own_points`` (nine paragraphs for CYP2C19 said one sentence nine
    times, 2026-12-30)."""
    texts = called_conclusions(candidates, gene)
    lead, own, tail = _own_sentences(texts) if len(texts) > 1 else ("", texts, "")
    own, closing = _shared_closing(own)
    tail = " ".join(s for s in (*closing, tail) if s)
    pairs: dict[str, list[str]] = {t: [] for t in texts}
    fitting: list[str] = []
    for c in candidates:
        if c.get("not_assessable"):
            continue
        pair = f"{c['haplotype_a']}/{c['haplotype_b']}"
        if pair not in fitting:
            fitting.append(pair)
        text = _reader_text(c, gene)
        if text and pair not in pairs[text]:
            pairs[text].append(pair)
    whose = ["" if len(p) == len(fitting) else " or ".join(p) for p in pairs.values()]
    paragraphs = _by_medicine([(text, w, (medicines or {}).get(whole, [])) for text, w, whole in zip(own, whose, texts) if text])
    return {"lead": [lead] if lead else [], "own": [p["text"] for p in paragraphs], "tail": [tail] if tail else [],
            "own_for": [p["for"] for p in paragraphs], "own_points": [p["points"] for p in paragraphs],
            "fits": len(fitting) if any(whose) else 0}


_LEANS_ON_THE_ONE_BEFORE = ("It ", "That ", "They ", "So ", "But ", "Those ", "These ")


def _shared_closing(texts: list[str]) -> tuple[list[str], list[str]]:
    """The texts without the sentences all of them close with in any order (each text's last three), and those
    sentences. One that leans on the sentence before it stays where it is."""
    if len(texts) < 2:
        return texts, []
    split = [_SENTENCE_SPLIT.split(t.strip()) for t in texts]
    shared = [s for s in split[0][-3:] if s and not s.startswith(_LEANS_ON_THE_ONE_BEFORE) and all(s in t[-3:] for t in split)]
    return [" ".join(s for s in t if s not in shared) for t in split], shared


def _by_medicine(paragraphs: list[tuple[str, str, list[str]]]) -> list[dict]:
    """Paragraphs of a called result (text, the gene versions it is for, its medicines), each medicine's several uses
    under its shared opening, and medicines whose paragraphs differ by the name alone in one."""
    groups: dict[tuple, list[str]] = {}
    for i, (text, whose, drugs) in enumerate(paragraphs):
        groups.setdefault((whose, drugs[0]) if len(drugs) == 1 else (whose, i, *drugs), []).append(text)
    alike: dict[tuple, dict] = {}
    for (whose, *named), texts in groups.items():
        drugs = [d for d in named if isinstance(d, str)]
        opening, points, _ = _own_sentences(texts) if len(texts) > 1 else ("", [], "")
        ended = [t[len(opening):].strip() for t in texts]
        whole = [(opening, ended)] if opening and all(points) else [(t, []) for t in texts]
        for text, uses in whole:
            entry = alike.setdefault((whose, _without_name(text, drugs), *(_without_name(u, drugs) for u in uses)),
                                     {"text": text, "for": whose, "points": uses, "others": []})
            if entry["text"] != text:
                entry["others"] += drugs
    return [{**e, "text": _same_holds(e["text"], e["others"])} for e in alike.values()]


def _without_name(text: str, drugs: list[str]) -> str:
    """A paragraph with its one medicine's name blanked, to tell whether two say the same."""
    return re.sub(rf"\b{re.escape(drugs[0])}\b", "\0", text, flags=re.IGNORECASE) if len(drugs) == 1 else text


def _same_holds(text: str, others: list[str]) -> str:
    return f"{text} The same holds for {_joined(sorted(others))}." if others else text


def _own_sentences(texts: list[str]) -> tuple[str, list[str], str]:
    """The sentences every text opens with, each text's own (which may be ""), and those every text ends with."""
    split = [_SENTENCE_SPLIT.split(t.strip()) for t in texts]
    lead = 0
    while all(len(s) > lead for s in split) and len({s[lead] for s in split}) == 1:
        lead += 1
    tail = 0
    while all(len(s) > lead + tail for s in split) and len({s[-1 - tail] for s in split}) == 1:
        tail += 1
    return (" ".join(split[0][:lead]), [" ".join(s[lead:len(s) - tail]) for s in split], " ".join(split[0][len(split[0]) - tail:]))


def factor_conclusions(texts: list[str]) -> dict:
    """Several conclusions of one called result (one per clinical context) share their opening and closing
    sentences; printed whole, each repeated them (drug_response 0.1.0 said "Clopidogrel arrives switched off..."
    three times; the model reviewer, 2026-12-20). The sentences every text opens with are said once before, those
    every text ends with once after, and each text keeps what is its own. One text is left whole."""
    if len(texts) < 2:
        return {"lead": [], "own": texts, "tail": []}
    lead, own, tail = _own_sentences(texts)
    return {"lead": [lead] if lead else [], "own": [o for o in own if o], "tail": [tail] if tail else []}


def called_conclusions(candidates: list[dict], gene: str = "") -> list[str]:
    """What a called result says, each distinct text once, in the module's order.

    Every candidate the file could confirm is part of the one answer: under the label rule they share
    one label, and a pair with one row per trait (Longevity Map 2.0.0's APOE pairs, RM8) contributes
    each trait's text. A candidate needing a structural call the file cannot make is left out. A row
    naming no trait is the pair's own result and comes first, so a text that points to "the second
    result" finds the trait row there; otherwise the module's order is kept.
    """
    texts: list[str] = []
    for c in sorted(candidates, key=lambda c: bool(c.get("phenotype"))):
        text = None if c.get("not_assessable") else _reader_text(c, gene)
        if text and text not in texts:
            texts.append(text)
    return texts


def _reader_text(candidate: dict, gene: str) -> Optional[str]:
    """What a result says to its reader: the module's lay register where it authors one (just-dna-format 0.10's
    `conclusion_lay`, the same claim written for a lay reader; the model reviewer, 2026-12-20, of statin's CYP2C9
    drugless pairs), else the detailed conclusion unless it only restates "gene pair: label"."""
    if candidate.get("conclusion_lay"):
        return candidate["conclusion_lay"]
    text = candidate.get("conclusion")
    if not text or (gene and _restates_label(text, gene, candidate)):
        return None
    return text


_PLACEHOLDER = re.compile(r"^\s*n/?a\b(?!-)[\s.;:,]*", re.IGNORECASE)


def detailed_conclusions(candidates: list[dict]) -> list[str]:
    """The detailed conclusions a lay register stood in for, each once, kept for the technical fold."""
    out: list[str] = []
    for c in candidates:
        # A placeholder says nothing: a line that is only "n/a", or one opening a line ("n/a No recommendation", statin
        # 0.3.0, where the guideline's implication is empty and its recommendation is not; the module seat, 2026-12-23).
        lines = [_PLACEHOLDER.sub("", ln).strip() for ln in (c.get("conclusion") or "").splitlines()]
        text = "\n".join(ln for ln in lines if ln)
        if c.get("conclusion_lay") and text and text not in out:
            out.append(text)
    return out


def detailed_pairs(candidates: list[dict]) -> dict[str, str]:
    """Which gene versions each detailed text belongs to, "*1 / *20 or *1 / *37", for a result that keeps more than one:
    two prescriber texts stood in one fold without saying whose each was (statin 0.3.3's review, 2026-12-25)."""
    texts = detailed_conclusions(candidates)
    if len(texts) < 2:
        return {}
    pairs: dict[str, list[str]] = {t: [] for t in texts}
    for c in candidates:
        pair = f"{c.get('haplotype_a')} / {c.get('haplotype_b')}"
        for text in detailed_conclusions([c]):
            if pair not in pairs[text]:
                pairs[text].append(pair)
    return {t: " or ".join(p) for t, p in pairs.items()}


# CPIC's clopidogrel indication codes in words (the model reviewer, 2026-12-20: "expand CVI ACS PCI, CVI non-ACS
# non-PCI and NVI"); the code stays after them as the technical label.
_CONTEXT_WORDS = {
    "CVI ACS PCI": "a heart or circulation reason with a heart attack or unstable chest pain (ACS), or a stent or "
                   "balloon opening of a heart artery (PCI)",
    "CVI non-ACS non-PCI": "a heart or circulation reason with neither a heart attack nor a procedure on a heart artery",
    "NVI": "after a stroke or mini-stroke, or for a procedure on the arteries of the brain or neck",
}


def clinical_context_words(code: Optional[str]) -> str:
    """A clinical context in words, e.g. "after a stroke or mini-stroke, ..."; an unknown code as written. CPIC's code
    goes on hover, never in the label (just-dna-curation's curator, 2026-12-25: "(CPIC: NVI)" is explained nowhere)."""
    return _CONTEXT_WORDS.get(code.strip(), code) if code else ""


#: A plain line longer than this is a sentence for the result's text, not a heading.
_PLAIN_HEADING_CHARS = 90


def plain_result(candidates: list[dict]) -> str:
    """The module's own short plain line for a called result, for its heading ("Clopidogrel switched on less than
    usual"), the panel's term following it. "" unless every confirmed pair that has such a line has the same one."""
    lines = {str(c["conclusion_concise"]).strip().rstrip(".") for c in candidates
             if c.get("conclusion_concise") and not c.get("not_assessable")}
    line = next(iter(lines)) if len(lines) == 1 else ""
    return line if len(line) <= _PLAIN_HEADING_CHARS else ""


def _joined(names: list[str]) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def medicines_line(drug_rows: list[dict]) -> str:
    """One line for a gene result that decides about several medicines: "Omeprazole and pantoprazole cleared faster than
    usual; clopidogrel switched on: usual or more". The first medicine's line alone stood for the gene, so two people
    with one result read of two medicines (drug_response 0.2.0, 2026-12-27). "" unless two medicines or more have a line."""
    said: dict[str, list[str]] = {}
    for row in sorted(drug_rows, key=lambda r: str(r.get("drug") or "")):
        drug, line = str(row.get("drug") or ""), str(row.get("concise") or "").strip().rstrip(".")
        if not drug or not line:
            continue
        named = line.lower().startswith(f"{drug.lower()} ")
        drugs = said.setdefault(line[len(drug):] if named else f": {line}", [])
        if drug not in drugs:
            drugs.append(drug)
    if len({d for drugs in said.values() for d in drugs}) < 2:
        return ""
    text = "; ".join(f"{_joined(drugs)}{rest}" for rest, drugs in said.items())
    return text[0].upper() + text[1:]


def telling_sites(gene: dict, alleles: list[dict]) -> list[dict]:
    """The positions that tell a gene's versions apart: some version (``alleles``, the module's rules) has another
    letter there than the reference. A module may also spell the usual version out at places no version changes (44 for
    TPMT, of which three tell its versions apart), and no result turns on those. Every position where the rules say
    nothing or name none."""
    sites = gene.get("sites") or []
    letters: dict[tuple[str, int], set[str]] = {}
    for allele in alleles:
        for d in allele["defined_by"]:
            letters.setdefault((str(d["chrom"]), d["start"]), set()).add(d["allele"])
    telling = [s for s in sites if letters.get((str(s.get("chrom")), s.get("start")), set()) - {s.get("ref")}]
    return telling or sites


def positions_assumed(gene: dict) -> dict[str, int]:
    """How many of a gene result's positions were taken as the usual letters (``assumed``) and how many were left open
    (``unread``), of how many (``positions``): what marks a result *inferred* or *partly inferred* everywhere. Only the
    positions that tell its versions apart count (`telling_sites`)."""
    evidence = [s.get("evidence") for s in gene.get("telling_sites") or gene.get("sites") or []]
    return {"assumed": evidence.count(EVIDENCE_RESTORED), "unread": evidence.count("no_call"), "positions": len(evidence)}


_PHENOTYPE_STATUS_ORDER = {"called": 0, "ambiguous": 1, "no_match": 2, "unknown": 3, "not_assessable": 4}


_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z])")


def phenotype_topic(readings: list[dict], gene_symbol: str) -> str:
    """What a gene's card is about, in the module's own words, for headings a lay reader can parse.

    A gene symbol (``RHCE``) reads as a code. The result labels a module writes already name the
    topic ("RhD positive" / "RhD negative", "Rh markers C+ …"), so the longest run of leading words
    every label shares is the topic ("RhD", "Rh markers"). With one reading, or no shared words, it
    falls back to the gene symbol, which the card also shows as a tag.
    """
    labels = [r["phenotype"].split() for r in readings if r.get("phenotype")]
    if len(labels) < 2:
        return gene_symbol
    shared: list[str] = []
    for words in zip(*labels):
        if len(set(words)) != 1:
            break
        shared.append(words[0])
    return " ".join(shared) if shared else gene_symbol


def factor_shared_sentences(readings: list[dict]) -> list[str]:
    """Pull the sentences every reading's conclusion shares out, so the report says them once.

    When a file cannot settle a result the report lists every possible reading, and a module's
    conclusions for sibling results legitimately share their general explanation ("Rh markers are
    proteins on red blood cells…"). Printed under each reading, that paragraph repeats three times
    and buries the one sentence that differs. This keeps each reading's distinct sentences on the
    reading (``distinct``) and returns the shared ones, in the first reading's order, for the card
    to print once. With fewer than two readings nothing is factored.
    """
    if len(readings) < 2:
        for r in readings:
            r["distinct"] = list(r["conclusions"])
            r["distinct_from"] = list(r["conclusions"])
        return []
    per_text = [[[s for s in _SENTENCE_SPLIT.split(c.strip()) if s] for c in r["conclusions"]] for r in readings]
    split = [[s for text in texts for s in text] for texts in per_text]
    common = set(split[0]).intersection(*map(set, split[1:]))
    for r, texts in zip(readings, per_text):
        # One paragraph per conclusion, as a decided result shows them: five drugs' sentences joined into one
        # paragraph filled a phone's screen (statin 0.3.0, the module seat, 2026-12-23).
        kept = [" ".join(s for s in text if s not in common) for text in texts]
        r["distinct"] = [paragraph for paragraph in kept if paragraph]
        r["distinct_from"] = [c for c, paragraph in zip(r["conclusions"], kept) if paragraph]
    return list(dict.fromkeys(s for s in split[0] if s in common))


def medicine_texts(rows: list[dict]) -> dict[str, list[str]]:
    """Each text a reader sees in a module's pair rows, with the medicines it is written for."""
    texts: dict[str, list[str]] = {}
    for row in rows:
        shown = row.get("conclusion_lay") or row.get("conclusion")
        if row.get("drug") and shown and row["drug"] not in texts.setdefault(shown, []):
            texts[shown].append(row["drug"])
    return texts


def _say_once_for_like_medicines(about: dict[str, list[str]]) -> dict[str, list[str]]:
    """Paragraphs that differ only by the name of their one medicine, printed once: the first as the module wrote it,
    then the medicines the same holds for (five statins said one thing five times, 2026-12-30)."""
    alike: dict[str, list[tuple[str, list[str]]]] = {}
    for paragraph, drugs in about.items():
        alike.setdefault(_without_name(paragraph, drugs), []).append((paragraph, drugs))
    out: dict[str, list[str]] = {}
    for group in alike.values():
        paragraph, drugs = group[0]
        others = sorted(d for _, more in group[1:] for d in more)
        out[_same_holds(paragraph, others)] = [*drugs, *others]
    return out


def name_medicines(gene: dict) -> None:
    """Say which medicine each paragraph of a possible result is about (``about``, beside ``distinct``), and print
    paragraphs that came out the same once, naming all of theirs. The sentence that names the medicine is shared by
    every possibility and so is printed apart, which left three thiopurine paragraphs that looked like one text
    repeated (just-dna-curation's module seat, 2026-12-28). A paragraph that names its medicines itself gets no heading,
    and the match is on the text the reader sees: five statins share one guideline text, so matched on that each
    statin's own paragraph was headed with all five (2026-12-30)."""
    drugs_of = gene["rules"].get("medicine_texts", {})
    for r in gene["readings"]:
        about: dict[str, list[str]] = {}
        for paragraph, text in zip(r["distinct"], r["distinct_from"]):
            named = about.setdefault(paragraph, [])
            named.extend(d for d in drugs_of.get(text, []) if d not in named)
        about = _say_once_for_like_medicines(about)
        r["distinct"] = list(about)
        r["about"] = [_joined(sorted(drugs)) if drugs and len(about) > 1 and not all(d.lower() in paragraph.lower() for d in drugs)
                      else "" for paragraph, drugs in about.items()]


def gene_pair_sections(module_dir: Optional[Path], genes: list[str]) -> list[dict]:
    """The sections a module puts its gene pairs in (its `diplotypes` table's `category`), each with the README's
    explanation and heritability row, as a variant table has them; one neither covers is left out. Statin's "Fluvastatin:
    how quickly your body clears it" reached no reader, so nothing said what CYP2C9 is for (the module seat's statin
    review, F3)."""
    path = module_dir / "diplotypes.parquet" if module_dir is not None else None
    if path is None or not path.exists():
        return []
    table = pl.scan_parquet(path)
    if not {"gene", "category"} <= set(table.collect_schema().names()):
        return []
    rows = (table.select("gene", "category").drop_nulls().filter(pl.col("gene").is_in(genes)).unique()
            .sort("category", "gene").collect())
    titles = list(dict.fromkeys(rows["category"].to_list()))
    sections = describe_groups([{"title": t, "category": t} for t in titles if t.strip()], module_dir) or []
    for s in sections:
        s["genes"] = rows.filter(pl.col("category") == s["title"])["gene"].to_list()
        s["slug"] = re.sub(r"[^a-z0-9]+", "-", s["title"].lower()).strip("-")
    return [s for s in sections if s["description"] or s["heritability"].get("found") or (s["commonness"] or {}).get("found")]


def versions_known(names: Optional[list[str]]) -> list[str]:
    """The gene versions a module knows, in reading order (``*2`` before ``*17``)."""
    return sorted(set(names or []), key=lambda n: [(0, int(p), "") if p.isdigit() else (1, 0, p) for p in re.findall(r"\d+|\D+", n)])


def build_phenotype_report_data(
    manifest: Optional[AnnotationManifest],
    modules_dir: Path,
    module_infos: Optional[dict[str, ModuleInfo]] = None,
) -> list[dict]:
    """One entry per phenotype module in the run, each with its per-gene calls, for the template.

    Reads ``{module}_phenotypes.parquet`` for every module the manifest recorded as
    ``kind == "phenotype"``, and for a weights-led module whose pairs were called too
    (``phenotypes_path`` set, RM8). The parquet is the caller's contract (see phenotype_caller), so this is a
    straight projection into template dicts — no interpretation. A module whose parquet is missing
    (an error the manifest already recorded under ``failed_modules``) is skipped here and surfaces in
    "Modules not read" instead.

    Returns ``[]`` when the run had no phenotype module, so the template renders no section at all and
    a variant-only report is byte-identical to one produced before this existed.
    """
    if manifest is None:
        return []
    entries: list[dict] = []
    from_chip = bool(chip_file_notes(modules_dir.parent))
    for output in manifest.modules:
        # A weights-led module with haplotypes and a combiner also had its pairs called (RM8).
        if output.kind != "phenotype" and output.phenotypes_path is None:
            continue
        parquet_path = modules_dir / f"{output.module}_phenotypes.parquet"
        if not parquet_path.exists():
            continue
        frame = pl.read_parquet(parquet_path)
        genes = [
            {
                "gene": row["gene"],
                "status": row["status"],
                "phenotype": row["phenotype"],
                "candidates": row["candidates"],
                "sites": row["sites"],
                "phase_would_decide": row["phase_would_decide"],
                # Absent on a parquet written before deletion alleles were read from coverage.
                "structural_evidence": row.get("structural_evidence") or [],
                "alleles_considered": row["alleles_considered"],
                "versions_known": versions_known(row["alleles_considered"]),
                "alleles_not_assessable": row["alleles_not_assessable"],
                "unpaired_haplotypes": row["unpaired_haplotypes"],
                "drug_rows": row["drug_rows"],
                "compiler_warnings": row["compiler_warnings"],
                # Required sites the file left unread that would change the answer (issue 48); absent on older parquets.
                "undecided_sites": row.get("undecided_sites") or [],
                # An open position of the module that could not be applied (format 0.14); absent on older parquets.
                "definition_unread": row.get("definition_unread") or [],
                "markers_seen": row.get("markers_seen") or [],
                "tested_change_found": row.get("tested_change_found"),
                "open_medicines": row.get("open_medicines") or [],
                "readings": phenotype_readings(row["candidates"], row["gene"],
                                               by_pair=_one_label_undecided(row["status"], row["candidates"])),
            }
            for row in frame.iter_rows(named=True)
        ]
        for gene in genes:
            gene["called_conclusions"] = called_conclusions(gene["candidates"], gene["gene"]) if gene["status"] == "called" else []
            gene["detailed_conclusions"] = detailed_conclusions(gene["candidates"])
            gene["detailed_pairs"] = detailed_pairs(gene["candidates"])
            # Each pair once: a drug module repeats a pair per clinical context (the model reviewer, 2026-12-20).
            gene["pair_lines"] = list({(c["haplotype_a"], c["haplotype_b"], c.get("phenotype"), c.get("activity_score"),
                                        bool(c.get("not_assessable"))): c for c in gene["candidates"]}.values())
            gene["concise"] = next((c.get("conclusion_concise") for c in gene["candidates"]
                                    if c.get("conclusion_concise") and not c.get("not_assessable")), None)
            gene["plain"] = (plain_result(gene["candidates"]) if gene["status"] == "called"
                             and gene["tested_change_found"] is not False else "")
            # By name, in every person's report: a module lists each pair's medicines in an order of its own.
            gene["drug_rows"] = sorted(gene["drug_rows"] or [], key=lambda d: str(d.get("drug") or ""))
            for d in gene["drug_rows"]:
                d["context_words"] = clinical_context_words(d.get("clinical_context"))
                d["answer"] = d.get("response") or d.get("concise") or ""
            if gene["status"] == "called":
                gene["concise"] = medicines_line(gene["drug_rows"]) or gene["concise"]
            gene["shared_explanation"] = factor_shared_sentences(gene["readings"])
            gene["topic"] = phenotype_topic(gene["readings"], gene["gene"])
        # Firm results first, then partial ones, then what the file could not read: a reader should
        # meet what their DNA does say before the caveats. Gene symbol breaks ties so the order is
        # stable across runs (the caller's order is not).
        genes.sort(key=lambda g: (_PHENOTYPE_STATUS_ORDER.get(g["status"], 9), g["gene"]))
        for gene in genes:
            # Read from a genotyping chip: each position by one probe with no read depth, so every result
            # carries a standing caveat (`phenotype_section.html.j2`), and positions the chip lacks are counted.
            gene["from_chip"] = from_chip
            gene["chip_missing"] = sum(1 for s in gene["sites"] if s.get("evidence") == "no_call") if from_chip else 0
        info = (module_infos or {}).get(output.module)
        withheld = info is not None and info.texts_withheld
        rules = {} if withheld else phenotype_rules(output.module, info)
        display_name, description = module_display(output.module, info)
        for gene in genes:
            gene["texts_withheld"] = withheld
            gene["rules"] = rules.get(gene["gene"], {"alleles": [], "pairs": [], "activity": [], "bins": [], "medicines": {}})
            gene["in_common"] = shared_by_every_pair(gene, gene["rules"].get("functions") or {})
            gene["telling_sites"] = telling_sites(gene, gene["rules"]["alleles"])
            name_medicines(gene)
            gene["conclusion_parts"] = (conclusion_parts(gene["candidates"], gene["gene"], gene["rules"].get("medicine_texts"))
                                        if gene["status"] == "called" else factor_conclusions([]))
            # Which medicine and situation each of this run's texts is for: the calls parquet keeps the text on the
            # pair and the medicine apart, so the module's own table joins them, and only a text this run holds counts.
            texts = [c.get("conclusion") for c in gene["candidates"] if not c.get("not_assessable")]
            for d in gene["drug_rows"]:
                about = gene["rules"]["medicines"].get((d["drug"], d.get("clinical_context")), ())
                d["conclusion"] = next((t for t in texts if t in about), None)
            # An unknown result sends nothing to an assistant: its prompt would carry a diplotype nobody read.
            gene["ai_explain_links"] = [] if gene["status"] == "unknown" else _build_phenotype_ai_links(display_name, gene)
            gene["phased_sites"] = sum(1 for s in gene["sites"] if s.get("phase_set") is not None)
        # A module that also has a per-position section (RM8) keeps `module-<name>` for that section,
        # so its pairs need their own anchor and their own name in the read counts.
        with_variants = output.kind != "phenotype"
        entries.append(
            {
                "module_name": output.module,
                "anchor": f"module-{output.module}-pairs" if with_variants else f"module-{output.module}",
                "panel_name": f"{display_name} ({GENE_RESULTS_TITLE.lower()})" if with_variants else display_name,
                "display_name": display_name,
                "description": description,
                "made_for": made_for(info.species, info.assembly) if info is not None else None,
                "how_it_works": readme_section(local_module_dir(info), "How this works"),
                "sections": gene_pair_sections(local_module_dir(info), [g["gene"] for g in genes]),
                "genes": genes,
                "members": phenotype_members(genes),
            }
        )
    return entries


#: The README section a model module states its published accuracy in, until the format has a field for it.
MODEL_ACCURACY_HEADING = "How accurate is it"
#: A line of that section stating the probability an outcome must reach to be named as the model's result
#: (`Calling threshold: 0.7`, as the model's authors set it), until the format has a field for it.
_CALLING_THRESHOLD_LINE = re.compile(r"^\s*(?:[-*]\s*)?\**calling threshold\**\s*:\**\s*([0-9]*\.?[0-9]+)\s*(%?)\**\.?\s*$",
                                     re.IGNORECASE)


def model_calling_threshold(module_dir: Optional[Path]) -> Optional[float]:
    """The module's calling threshold as a probability, read from its README's accuracy section, or None.

    A model's authors may say that an outcome is named only when its probability reaches a threshold (IrisPlex:
    0.7); under it the model has no result for the person, whatever the largest probability is. A percent is
    read as one ("70%"); a number outside (0, 1] is not a probability and is read as not stated.
    """
    for line in readme_section_lines(module_dir, MODEL_ACCURACY_HEADING):
        found = _CALLING_THRESHOLD_LINE.match(line)
        if found is None:
            continue
        value = float(found.group(1)) / (100 if found.group(2) else 1)
        return value if 0 < value <= 1 else None
    return None


def model_accuracy_paragraphs(module_dir: Optional[Path]) -> list[str]:
    """The accuracy section as shown: its paragraphs without the threshold line, which the section words itself."""
    lines = ["" if _CALLING_THRESHOLD_LINE.match(line) else line
             for line in readme_section_lines(module_dir, MODEL_ACCURACY_HEADING)]
    paragraphs = [" ".join(p.split()) for p in "\n".join(lines).split("\n\n")]
    return [p for p in paragraphs if p]


def _listed(words: list[str]) -> str:
    return words[0] if len(words) == 1 else f"{', '.join(words[:-1])} and {words[-1]}"


def probability_text(probability: float) -> str:
    """A probability as a reader sees it: a whole percent, never "0%" or "100%" for a model's estimate."""
    percent = probability * 100
    if percent < 1:
        return "under 1%"
    if percent > 99:
        return "over 99%"
    return f"{round(percent)}%"


def _positions_word(count: int) -> str:
    return f"{count} position{'' if count == 1 else 's'}"


def model_reading_sentence(sites: int, called: int, inferred: int, missing: Optional[list[str]] = None) -> str:
    """How the model's positions were read, in one plain statement: read directly, assumed reference, and, for
    a score the module allows from part of its positions, the ones that could not be read, by name."""
    unread = list(missing or [])
    if not inferred and not unread:
        return ("The one position was read directly from your file." if sites == 1
                else f"All {sites} positions were read directly from your file.")
    if called:
        said = [f"{called} of the {_positions_word(sites)} {'was' if called == 1 else 'were'} read directly from "
                "your file."]
    else:
        said = [f"None of the {_positions_word(sites)} was read directly from your file."]
    if inferred and not unread:
        rest = ("The other one is not listed in your file and is assumed to match the reference genome"
                if inferred == 1 else
                f"The other {inferred} are not listed in your file and are assumed to match the reference genome")
        if not called:
            rest = (f"{'It is' if sites == 1 else 'They are'} not listed in your file and "
                    f"{'is' if sites == 1 else 'are'} assumed to match the reference genome")
        said.append(f"{rest}, because positions close by were read. If one was in fact not sequenced, the result "
                    "would change.")
    elif inferred:
        said.append(f"{inferred} {'is' if inferred == 1 else 'are'} not listed in your file and "
                    f"{'is' if inferred == 1 else 'are'} assumed to match the reference genome, because positions "
                    "close by were read. If one was in fact not sequenced, the result would change.")
    if unread:
        said.append(f"{len(unread)} could not be read ({', '.join(unread)}) and "
                    f"add{'s' if len(unread) == 1 else ''} nothing to the score, so the score comes from part of "
                    "the model. The module allows it to be given without them.")
    return " ".join(said)


def model_ancestry_note(training: list[str], superpopulation: Optional[str]) -> str:
    """Who the model was built from, and whether that includes the reader's inferred ancestry."""
    codes = [c for c in training if c]
    if not codes:
        return ""
    if any(c.lower() == "multi" for c in codes):
        return "The model was built from people of several ancestries."
    words = [ancestry_text(c) for c in codes]
    built = f"The model was built from people of {' and '.join(words)} ancestry."
    if superpopulation and superpopulation.upper() not in {c.upper() for c in codes}:
        return (f"{built} Your DNA looks closest to the {ancestry_text(superpopulation)} reference group, "
                "which the model was not built from, so it may be less accurate for you.")
    return built


def _score_reference_lines(score: Optional[float], references: list[dict]) -> list[str]:
    """One sentence per reference group that publishes a mean and a standard deviation of the model's score."""
    groups: dict[tuple, dict[str, float]] = {}
    for row in references:
        if row.get("statistic") in ("mean", "sd"):
            groups.setdefault((row.get("ancestry"), row.get("cohort")), {})[row["statistic"]] = row["value"]
    lines = []
    for (ancestry, cohort), stats in groups.items():
        if score is None or "mean" not in stats or "sd" not in stats:
            continue
        who = cohort or (f"the {ancestry_text(ancestry)} reference group" if ancestry else "the reference group")
        distance = (score - stats["mean"]) / stats["sd"]
        side = "above" if distance >= 0 else "below"
        lines.append(f"In {who} the published average is {stats['mean']:.3g} with a standard deviation of "
                     f"{stats['sd']:.3g}, so your score is {abs(distance):.1f} standard deviations {side} that average.")
    return lines


def build_model_report_data(
    manifest: Optional[AnnotationManifest],
    modules_dir: Path,
    module_infos: Optional[dict[str, ModuleInfo]] = None,
) -> list[dict]:
    """One entry per module whose prediction model the run evaluated, for ``model_section.html.j2`` (RM24).

    Reads ``{module}_model.parquet`` (``model_caller``'s contract: one row per outcome) for every module the
    manifest records with a ``model_path``. A projection with the reader's wording added: the probabilities
    are the parquet's, never recomputed here. Returns ``[]`` for a run without one.
    """
    if manifest is None:
        return []
    entries: list[dict] = []
    for output in manifest.modules:
        if output.model_path is None:
            continue
        parquet_path = modules_dir / f"{output.module}_model.parquet"
        if not parquet_path.exists():
            continue
        info = (module_infos or {}).get(output.module)
        by_model: dict[str, list[dict]] = {}
        for row in pl.read_parquet(parquet_path).iter_rows(named=True):
            by_model.setdefault(row["model"], []).append(row)
        references: list[dict] = []
        if info is not None and info.score_references_url is not None:
            references = scan_module_table(output.module, ModuleTable.SCORE_REFERENCES, module_info=info).collect().to_dicts()
        display_name, description = module_display(output.module, info)
        threshold = model_calling_threshold(local_module_dir(info))
        models = []
        for handle, rows in by_model.items():
            first = rows[0]
            assessed = first["status"] != "not_assessed"
            identity = first["link"] == "identity"
            outcomes = [
                {"label": r["outcome"], "probability": r["probability"], "text": probability_text(r["probability"]),
                 "percent": round(r["probability"] * 100, 1), "most_likely": bool(r["most_likely"]),
                 "is_reference": bool(r["is_reference"])}
                for r in rows if assessed and not identity and r["probability"] is not None
            ]
            outcomes.sort(key=lambda o: (-o["probability"], o["label"]))
            best = next((o for o in outcomes if o["most_likely"]), None)
            # Outcomes level on the largest probability: the parquet marks none, and the section says so.
            top = outcomes[0]["probability"] if outcomes else None
            tied = [o for o in outcomes if best is None and math.isclose(o["probability"], top, rel_tol=1e-9)]
            # The module's calling threshold (README): under it the model names no outcome for this person.
            below_threshold = bool(outcomes and threshold is not None and top < threshold and not tied)
            if below_threshold:
                best = None
            missing_sites = list(first["missing_sites"] or [])
            positions = [
                {"gene": i.get("gene"), "rsid": i.get("rsid"), "chrom": i.get("chrom"), "start": i.get("start"),
                 # None in a run from before 2027-01-01, which did not record it.
                 "unread_reason": i.get("unread_reason"),
                 "effect_allele": i["effect_allele"], "observed": i.get("observed"), "dosage": i.get("dosage"),
                 "evidence": i["evidence"], "matched_by": i.get("matched_by"),
                 "restored_flank_bp": i.get("restored_flank_bp")}
                for i in first["inputs"]
            ]
            score = first["linear_predictor"] if identity and assessed else None
            models.append({
                "model": handle,
                "link": first["link"],
                "status": first["status"],
                "reason": first["reason"],
                "outcomes": outcomes,
                # As the module lists them, a model without a result included: a table for several people keeps it.
                "outcome_order": [r["outcome"] for r in rows if r["outcome"]],
                "best": best,
                "tied": tied,
                "tied_text": (f"{_listed([o['label'] for o in tied])} are level at {tied[0]['text']}" if tied else ""),
                "threshold": threshold if outcomes else None,
                "threshold_text": probability_text(threshold) if outcomes and threshold is not None else None,
                "below_threshold": below_threshold,
                "largest": outcomes[0] if below_threshold else None,
                # Without a module threshold, under one half the top outcome is a leaning, and the section says so.
                "leaning_only": bool(best and threshold is None and best["probability"] < 0.5),
                "score": score,
                "score_text": f"{score:.3g}" if score is not None else None,
                # A score from part of the model is not on the scale the reference groups were measured on
                # (an unread position adds nothing, as if it carried no counted letter), so it is not compared.
                "reference_lines": _score_reference_lines(score, [r for r in references if r.get("model") == handle])
                if identity and not missing_sites else [],
                "reference_withheld": bool(identity and assessed and missing_sites
                                           and any(r.get("model") == handle for r in references)),
                "positions": positions,
                "sites": first["sites"],
                "sites_called": first["sites_called"],
                "sites_inferred": first["sites_inferred"],
                "missing_sites": missing_sites,
                "reading": model_reading_sentence(first["sites"], first["sites_called"], first["sites_inferred"],
                                                  missing_sites)
                if assessed else "",
                "training_ancestry": list(first["training_ancestry"] or []),
                "ancestry_note": model_ancestry_note(list(first["training_ancestry"] or []), None),
                "weight_coverage": first["weight_coverage"],
                "pmid": first["pmid"] if (first["pmid"] or "").isdigit() else None,
                "doi": first["doi"],
            })
        with_variants = output.kind != "model"
        entries.append({
            "module_name": output.module,
            "anchor": f"module-{output.module}-model" if with_variants else f"module-{output.module}",
            "display_name": display_name,
            "tab_label": f"{display_name} (prediction)" if with_variants else display_name,
            "description": description,
            "icon": section_icon(output.module, info),
            "accuracy": model_accuracy_paragraphs(local_module_dir(info)),
            "calling_threshold": threshold,
            "how_it_works": readme_section(local_module_dir(info), "How this works"),
            "models": models,
        })
    return entries


# External links for identifiers. Each goes straight to the one human record the identifier names,
# never to a search page that could list another species or several hits, and each is built only for
# a well-formed identifier: a malformed one renders as plain text rather than a link to nowhere.
# Positions get no link: every genome-browser target we tried (Ensembl's new browser, UCSC behind a
# bot check) could not be verified to land on the right place, and a site with an rsID already links
# to dbSNP, which states its GRCh38 position.
_GENE_SYMBOL = re.compile(r"^[A-Z0-9][A-Za-z0-9-]*$")


def dbsnp_url(rsid: object) -> Optional[str]:
    """dbSNP's page for an rsID (it follows merges to the current record), or None if not an rsID."""
    return f"https://www.ncbi.nlm.nih.gov/snp/{rsid}" if isinstance(rsid, str) and RSID_PATTERN.match(rsid) else None


def hgnc_url(symbol: object) -> Optional[str]:
    """HGNC's report for an approved human gene symbol. HGNC names human genes, so no other species."""
    if not isinstance(symbol, str) or not _GENE_SYMBOL.match(symbol):
        return None
    return f"https://www.genenames.org/data/gene-symbol-report/#!/symbol/{symbol}"


_ENSEMBL_GENE_ID = re.compile(r"^ENSG\d{11}$")


def ensembl_gene_url(gene_id: object) -> Optional[str]:
    """Ensembl's page for a human gene by its stable id (ENSG…). Checked 2026-12-21: the classic URL redirects to the
    feature explorer page naming the gene; by symbol it is a 404, so a symbol never builds this link."""
    if not isinstance(gene_id, str) or not _ENSEMBL_GENE_ID.match(gene_id):
        return None
    return f"https://www.ensembl.org/Homo_sapiens/Gene/Summary?g={gene_id}"


def ensembl_variant_url(rsid: object) -> Optional[str]:
    """Ensembl's page for a variant by rsID. Checked 2026-12-21: redirects to the feature explorer page naming it."""
    return (f"https://www.ensembl.org/Homo_sapiens/Variation/Explore?v={rsid}"
            if isinstance(rsid, str) and RSID_PATTERN.match(rsid) else None)


def _no_link(_identifier: object) -> None:
    """The link filter of a report about another species: no identifier builds a link to a human record."""
    return None


#: Each step of `species.steps_off` as a reader's list names it. The page says only that these are not available for
#: the species yet; the reasons, which speak of human data, are the run manifest's (Anton, 2026-12-27, of a dog's page:
#: "why do we mention human").
_STEP_WORDS = {
    "restoration": "filling in the places the file leaves out",
    "ancestry": "ancestry",
    "prs": "polygenic scores",
    "ensembl": "the kind of each DNA change",
    "predictions": "effects predicted by a DNA model",
}


def species_report_notes(species_text: Optional[str]) -> dict:
    """What a report leaves out because its sample is not human: `{}` for a human sample (or a run from
    before the species was recorded), else `label`, the species in words, `notes`, one sentence per step (the run
    manifest's), and `not_yet`, the same steps in a reader's words (the page's).

    The steps are `species.steps_off`'s (restoration, ancestry, polygenic scores, Ensembl's variant data,
    prediction models), then one that is the report's own: links to dbSNP, HGNC and Ensembl's human pages,
    which name human records only.
    """
    match = resolve_species(species_text)
    if match.species_id == HUMAN_ID or not species_text:
        return {}
    notes = dict(steps_off(species_text))
    notes["identifier_links"] = (
        "Gene and variant names are not linked: dbSNP, HGNC and the Ensembl pages the report links to "
        "describe human records, and an identifier of the same spelling there is another variant or gene."
    )
    return {"label": match.label, "species_id": match.species_id, "notes": notes,
            "not_yet": [_STEP_WORDS[step] for step in notes if step in _STEP_WORDS],
            "common_name": match.species.common_name if match.species else "animal"}


def _ask_about_animal(value: object, animal: AnimalGenome, module_title: str = "") -> None:
    """Rebuild every `ai_explain_links` inside a report's view models, in place, as questions about the animal.

    Done once at the end, on the finished rows: the builders run in several places while a row is still being
    worded. A gene result (it has `readings`) names its module, the nearest `display_name` above it; an unknown one
    keeps no links."""
    if isinstance(value, dict):
        module_title = str(value.get("display_name") or module_title)
        if "ai_explain_links" in value:
            if "readings" not in value:
                value["ai_explain_links"] = _build_variant_ai_links(value, animal)
            elif value["ai_explain_links"]:
                value["ai_explain_links"] = _build_phenotype_ai_links(module_title, value, animal)
        for inner in value.values():
            _ask_about_animal(inner, animal, module_title)
    elif isinstance(value, list):
        for inner in value:
            _ask_about_animal(inner, animal, module_title)


def report_environment(human_links: bool = True) -> jinja2.Environment:
    """The Jinja environment the report renders in, with every filter and global its templates use.

    One definition for the generator and the tests: a template that gains a filter must not render
    in production and fail in a test's hand-built environment, or the other way round.

    `human_links=False` is the environment of a report about another species (`species_report_notes`): the
    four identifier filters build no link, so every template shows the identifier as plain text, as it does
    for a malformed one, and the assistants' shared sentences are the animal's.
    """
    env = jinja2.Environment(
        loader=jinja2.FileSystemLoader(str(Path(__file__).parent / "templates")),
        autoescape=True,
    )
    env.globals["section_icons"] = section_icons()
    env.globals["NO_DOSE_ADVICE"] = NO_DOSE_ADVICE
    # Another species' gene of the same name says nothing of how its conditions are inherited: a plain list there.
    env.filters["bold"] = bold_text
    env.filters["condition_groups"] = condition_groups if human_links else (lambda names, gene: [])
    env.filters["specific_finding"] = specific_finding if human_links else (lambda variant: [])
    env.globals["animal_tiers"] = ANIMAL_TIERS
    env.globals["condition_sources"] = sources_line if human_links else (lambda rows: "")
    env.globals["ancestry_cards"] = ancestry_cards
    env.globals["ancestry_account_url"] = FULL_ACCOUNT_URL
    env.globals["gtex_notice"] = GTEX_NOTICE
    env.globals["shared_question_parts"] = shared_question_parts(animal=not human_links)
    env.filters["with_shared_parts"] = partial(with_shared_parts, animal=not human_links)
    env.globals["gene_results_title"] = GENE_RESULTS_TITLE
    env.globals["weak_share"] = round(WEAK_HET_SHARE * 100)
    env.globals["weak_depth"] = WEAK_DEPTH
    env.globals["weak_gq"] = WEAK_GENOTYPE_QUALITY
    env.filters["weight_color"] = _weight_color
    env.filters["pgx_evidence"] = pgx_evidence_label
    env.filters["heritability_words"] = heritability_words
    env.tests["unmatched_to_reader"] = unmatched_to_reader
    env.filters["study_design_words"] = study_design_words
    env.filters["once_per_study"] = once_per_study
    env.filters["anchor_slug"] = anchor_slug
    env.filters["ancestry_people"] = ancestry_people
    env.filters["capitalize_first"] = lambda text: text[:1].upper() + text[1:]
    env.filters["pgx_evidence_hint"] = pgx_evidence_hint
    env.filters["genotype_str"] = _genotype_str
    env.filters["without_field_names"] = without_field_names
    env.filters["dbsnp_url"] = dbsnp_url if human_links else _no_link
    env.filters["hgnc_url"] = hgnc_url if human_links else _no_link
    env.filters["ensembl_gene_url"] = ensembl_gene_url if human_links else _no_link
    env.filters["ensembl_variant_url"] = ensembl_variant_url if human_links else _no_link
    env.globals["badge_glossary"] = BADGE_GLOSSARY
    env.globals["subject_words"] = subject_words
    return env


def phenotype_members(genes: list[dict]) -> list[dict]:
    """Every DNA position a phenotype module reads, as one table, in the order the results are shown.

    The phenotype counterpart of a variant module's table: per position, the gene, what the file
    showed and how it was read, and which gene versions the module recognises by a letter other than
    the reference there (``marks``), taken from the module's own allele definitions so the table and
    the rule cannot disagree. A position no version marks reads as the reference for every version, unless
    a version may carry either of several letters there (``either``, from two `haplotypes` lines or the 0.14
    open-positions table): that never marks the version, and it is not the reference in every version either,
    which is what a real drug_response page said of CYP2C19 *2 at rs3758581 (2026-12-25).
    """
    rows: list[dict] = []
    for gene in genes:
        defined = [(a["name"], d) for a in gene["rules"]["alleles"] for d in a["defined_by"]]
        for site in gene["sites"]:
            marks = [
                f"{name} ({d['allele']})"
                for name, d in defined
                if str(d["chrom"]) == str(site["chrom"]) and d["start"] == site["start"] and d["allele"] != site["ref"]
                and not d.get("either")  # a position where a version may carry either letter does not mark it
            ]
            either = [
                f"{name} ({d['allele']})"
                for name, d in defined
                if str(d["chrom"]) == str(site["chrom"]) and d["start"] == site["start"] and d.get("either")
            ]
            rows.append({**site, "gene": gene["gene"], "marks": marks, "either": either,
                         "rules_withheld": bool(gene.get("texts_withheld"))})
    return rows


class OwnDisplay(BaseModel):
    """What a module's manifest says the reader should see of it."""

    title: Optional[str] = None
    report_title: Optional[str] = None
    description: Optional[str] = None
    icon: Optional[str] = None
    color: Optional[str] = None


def _own_display(manifest_path: Path) -> Optional[OwnDisplay]:
    """The manifest's `display`, validated where this app's format can read the manifest, else as written.

    A manifest a newer compiler wrote can carry a code this format refuses (the preview dog module's
    `missing_species`, 2026-12-24). Discovery and the engine go on without the validated manifest, and the
    report then stopped with a validation error in the middle of rendering. The three display texts are plain
    strings whatever the format; nothing else of an unvalidated manifest is read here. None when the file is
    not JSON or states no display."""
    try:
        return OwnDisplay.model_validate(read_manifest(manifest_path).display, from_attributes=True)
    except (ValueError, OSError) as refused:
        log_message(message_type="warning", action="module_display_from_unvalidated_manifest",
                    path=str(manifest_path), reason=str(refused)[:300])
    try:
        written = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return None
    stated = written.get("display") if isinstance(written, dict) else None
    if not isinstance(stated, dict):
        return None
    return OwnDisplay(**{k: v for k, v in stated.items() if k in OwnDisplay.model_fields and isinstance(v, str)})


_YOUR_GENES = re.compile(r"^your genes and (?:your )?", re.IGNORECASE)


def plain_module_title(report_title: str, title: str) -> str:
    """The module's report title, else its title, never one that opens "Your genes and ...".

    As a tab that wording hides what the module is, and a comparison is not about one reader (Anton, 2026-12-25:
    "Why do we have obscure 'your genes and' naming and where is cognitive intelligence module?"). Such a module
    shows its short title; where that opens the same way, what follows the opening.
    """
    shown = title if title and _YOUR_GENES.match(report_title) else report_title or title
    plain = _YOUR_GENES.sub("", shown)
    return plain[:1].upper() + plain[1:] if plain != shown else shown


def section_icon(module_name: str, info: Optional[ModuleInfo]) -> dict:
    """What stands beside a module's heading and in its tab: its own ``logo``, else its icon (`module_icons`), and
    under the heading the species and reference genome it is made for."""
    module_dir = local_module_dir(info)
    return {**module_icon(module_name, *manifest_icon(module_dir)), "logo": module_logo(module_dir),
            "made_for": made_for(info.species, info.assembly) if info is not None else None}


def module_display(module_name: str, info: Optional[ModuleInfo]) -> tuple[str, str]:
    """A module's title and description for the report: the module's own manifest first, then modules.yaml.

    modules.yaml only knows the modules someone configured. An installed module states its own
    ``display.title`` / ``display.description`` in ``manifest.json``, and without this fallback the
    report printed "Apoe Epsilon" over "Annotation module: apoe_epsilon" for a module that says
    "APOE ε2/ε3/ε4" about itself. A remote module has no local manifest and keeps the config defaults.
    """
    module_dir = local_module_dir(info)
    display = (_own_display(module_dir / "manifest.json")
               if module_dir is not None and (module_dir / "manifest.json").exists() else None)
    # The module's own description travels with its version and is the curator's reader-facing scope; a
    # modules.yaml entry is a default written for an older build ("Lipid metabolism and cardiovascular risk
    # variants" over lipidmetabolism 3.0.1's overlap warning; the model reviewer, 2026-12-18). It wins.
    own_description = (display.description or "") if display is not None else ""
    # The title too (vo2max 3.0.2 renamed its report "Fitness: oxygen use and training gains" so no page heading is a
    # bare acronym; the modules.yaml default kept "VO2max / Athletic Performance" on every page; 2026-12-21).
    own_title = plain_module_title(display.report_title or "", display.title or "") if display is not None else ""
    title = own_title or get_module_display_name(module_name)
    description = own_description or get_module_description(module_name)
    # Say which source won wherever ours differs from the module's own (just-dna-curation, 2026-12-21: vo2max's new
    # title was overridden silently through a publish, an announcement and a review).
    if display is not None and module_name in MODULES_CONFIG.module_metadata:
        for key, own, default, shown in (("title", own_title, get_module_display_name(module_name), title),
                                         ("description", own_description, get_module_description(module_name),
                                          description)):
            if own != default:
                log_message(message_type="module_display_source", module=module_name, key=key,
                            shown="module" if shown == own else "modules.yaml default", module_value=own,
                            default_value=default)
    return title, description


_TRAIT_ITEM = re.compile(r"^[-*]\s+\*\*")
_TRAIT_ENTRY = re.compile(r"^[-*]\s+\*\*((?:(?!\*\*).)+):\*\*\s*(.*)$")
_EXPANSION = re.compile(r"\s*\([^()]*\)\s*$")
_TRAIT_LIST_HEADINGS = ("What each trait is", "What each section is")


def readme_trait_entries(module_dir: Optional[Path]) -> dict[str, str]:
    """The README's "What each trait is" list: each ``- **Label:** prose`` entry, wrapped lines joined.

    The interim source agreed with just-dna-curation's model reviewer (2026-12-19) until the format carries a
    per-trait field: a bold list label ending in a colon, with wrapped prose (skin_looks 0.4.1). The list may be
    headed "What each section is" instead, where a module's sections are not all traits (lipidmetabolism 3.0.4).
    """
    items: list[str] = []
    open_item = False
    for line in (line for heading in _TRAIT_LIST_HEADINGS for line in [*readme_section_lines(module_dir, heading), ""]):
        # The label itself may wrap (cat_traits 0.1.2), so the lines are joined before the label is looked for: read line
        # by line, such an entry was lost and its text was added to the entry above.
        if _TRAIT_ITEM.match(line.strip()):
            items.append(line.strip())
            open_item = True
        elif open_item and line.strip() and line.startswith((" ", "\t")):
            items[-1] = f"{items[-1]} {line.strip()}"
        else:
            open_item = False
    entries: dict[str, str] = {}
    for entry in filter(None, map(_TRAIT_ENTRY.match, items)):
        # Shown without its label, so it opens as a sentence ("years of schooling. Six spots, ..." stood under
        # the heading "How long people stayed in education": the module seat's reviewer, 2026-12-24).
        prose = entry.group(2).strip()
        entries[entry.group(1).strip()] = prose[:1].upper() + prose[1:]
    return entries


def bold_text(text: str) -> Markup:
    """A README paragraph for the page: escaped, with its ``**strong**`` words in bold and never as asterisks."""
    return Markup(re.sub(r"\*\*(?=\S)(.+?)(?<=\S)\*\*", r"<strong>\1</strong>", str(escape(text))))


def readme_trait_text(module_dir: Optional[Path], names: list[str]) -> list[str]:
    """A trait's plain-language explanation: its "What each trait is" entry, else a README section headed by
    its name (``##`` or ``###``); ``[]`` when none, or when more than one entry fits (never a guess).

    The maintainer, through the model reviewer (2026-12-18): each trait heading needs a plain-language explanation
    before its table. An entry matches the category exactly first, else once a trailing expansion such as
    "(IBS)" is set aside on either side.
    """
    wanted = [n.strip() for n in names if n and n.strip()]
    entries = readme_trait_entries(module_dir)
    exact = [text for label, text in entries.items() if label in wanted]
    loose = [text for label, text in entries.items()
             if _EXPANSION.sub("", label).lower() in {_EXPANSION.sub("", n).lower() for n in wanted}]
    for found in (exact, loose):
        if len(found) == 1:
            return [found[0]]
        if len(found) > 1:
            log_message(message_type="report:trait_text_ambiguous", names=wanted, matches=len(found))
            return []
    wanted_lower = {n.lower() for n in wanted}
    inside, body = False, []
    for line in readme_lines(module_dir):
        heading = re.match(r"^(#{2,3})\s+(.*?)\s*$", line)
        if heading or line.startswith("#"):
            if inside:
                break
            inside = bool(heading) and heading.group(2).lower() in wanted_lower
            continue
        if inside:
            body.append(line)
    paragraphs = [" ".join(p.split()) for p in "\n".join(body).split("\n\n")]
    return [p for p in paragraphs if p]


def readme_lines(module_dir: Optional[Path]) -> list[str]:
    """The module's README as lines, or ``[]`` without one on this machine."""
    if module_dir is None or not (module_dir / "README.md").exists():
        return []
    return (module_dir / "README.md").read_text(encoding="utf-8").splitlines()


_TIER_ITEM = re.compile(r"[-*]\s+\*\*Tiers?\s*[.:]?\s*\*\*\s*[.:]?\s*(.+?)(?:\n\s*\n|$)", re.S | re.I)


def readme_tier_text(module_dir: Optional[Path]) -> str:
    """The README's own words on what its tier letters mean: the first paragraph outside a table that speaks of
    "the tier" or "tiers" (statin's "The tier says what kind of evidence stands behind a row. **G** is ..."), with
    Markdown emphasis taken out. ``""`` where the README says nothing of it: the section then says the module does
    not explain them, never that its notes do (the module seat's reviewer on Cognitive, 2026-12-24: the pointer to
    Technical details led to "Not stated")."""
    if module_dir is None or not (module_dir / "README.md").exists():
        return ""
    text = (module_dir / "README.md").read_text(encoding="utf-8")
    # A list item labelled "**Tiers.**" (or "**Tier:**") is the module's own key, wherever its section is: cognitive
    # 3.0.0 defines A, B and E under "How the rows were chosen", and the report said it explained none (the lead,
    # 654686412).
    for item in re.split(r"\n(?=\s*[-*] )", text):
        found = _TIER_ITEM.match(item.strip())
        if found:
            return re.sub(r"(\*\*|__|\*|`)", "", " ".join(found.group(1).split()))
    for block in re.split(r"\n\s*\n", text):
        lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
        if not lines or any(ln.startswith(("|", "#", "```")) for ln in lines):
            continue
        paragraph = " ".join(lines)
        if re.search(r"\b(?:the|each|a row's|its) tiers?\b|\btiers? (?:says?|means?|letters?)\b", paragraph, re.I):
            return re.sub(r"(\*\*|__|\*|`)", "", paragraph)
    return ""


TIER_LETTERS_HEADING = "What the evidence letters mean"


def readme_tier_letters(module_dir: Optional[Path]) -> dict:
    """The README's ``## What the evidence letters mean`` section, for the information button beside the letters (Anton,
    2026-12-23; just-dna-curation's shape, 2027-01-02): ``intro``, its sentences above the table, and ``rows``, the
    table's ``[letter, meaning]`` pairs in its own order. ``{}`` without the section or its table: no button then, since
    the letters differ between modules."""
    intro: list[str] = []
    rows: list[list[str]] = []
    for line in readme_section_lines(module_dir, TIER_LETTERS_HEADING):
        text = re.sub(r"(\*\*|__|`)", "", line.strip())
        if not text.startswith("|"):
            if text and not rows:
                intro.append(text)
            continue
        cells = [c.strip() for c in text.strip("|").split("|")]
        if len(cells) < 2 or set("".join(cells)) <= set("-: ") or cells[0].lower() == "letter" or not cells[0] or not cells[1]:
            continue
        rows.append(cells[:2])
    return {"intro": " ".join(intro), "rows": rows} if rows else {}


def readme_section_lines(module_dir: Optional[Path], heading: str) -> list[str]:
    """The raw lines under ``## <heading>`` (any case), up to the next ``## `` heading."""
    inside, body = False, []
    for line in readme_lines(module_dir):
        if line.startswith("## "):
            if inside:
                break
            inside = line[3:].strip().lower() == heading.lower()
            continue
        if inside:
            body.append(line)
    return body


def only_section(variants: list[dict], module_dir: Optional[Path]) -> Optional[dict]:
    """The title and README text of a module whose rows all name one ``category``; None with several (each group has
    its own, `describe_groups`), with none, or where the README does not describe it. Without it Cancer risk 0.1.0,
    whose one section says its results apply only to someone who has a prostate, showed the women's results with no such
    word above the table (2026-12-28)."""
    names = {v.get("category") or "" for v in variants}
    if len(names) != 1 or names == {""}:
        return None
    name = names.pop()
    text = readme_trait_text(module_dir, [name, category_words(name)])
    return {"title": category_words(name), "description": text} if text else None


def describe_groups(groups: Optional[list[dict]], module_dir: Optional[Path]) -> Optional[list[dict]]:
    """Each trait group with its README explanation (`readme_trait_text`), empty where the module states none,
    its heritability label (`heritability_for`) and how common its condition is (`commonness_for`)."""
    table, common = readme_heritability(module_dir), readme_commonness(module_dir)
    for g in groups or []:
        g["description"] = readme_trait_text(module_dir, [g.get("category") or "", g["title"]])
        g["heritability"] = heritability_for(table, [g.get("category") or "", g["title"]], only_table=False)
        g["commonness"] = commonness_for(common, [g.get("category") or "", g["title"]], only_table=False)
    return groups


HERITABILITY_HEADING = "How heritable is it"
# What a README cell says where no estimate exists (just-dna-curation's contract), and what the reader is shown:
# "genes overall not yet found" read as "no genes were found" (the curator, 2026-12-23).
HERITABILITY_NOT_FOUND = "not yet found"
# "No estimate quoted here", not "published": often one is published and the module has not read it yet (the module
# seat's reviewer, 2026-12-24, reversing the wording of 2026-12-23).
HERITABILITY_NO_ESTIMATE = "no estimate quoted here"
HERITABILITY_NO_ESTIMATE_HERE = "no estimate available for this trait"


def heritability_gap(bars: list[dict]) -> dict:
    """Why a twin or family figure and a common-DNA one differ (Anton, 2026-12-25), for a label that draws both; {}
    otherwise. ``numbers`` sets the section's own two figures side by side, only where it draws one of each and the
    common-DNA one is lower: with several traits in one label no pair of them is known to be about the same trait."""
    twin, spots = ([b for b in bars if b["kind"] == kind and b["low"] is not None] for kind in HERITABILITY_KINDS)
    if not twin or not spots:
        return {}
    lower = len(twin) == len(spots) == 1 and spots[0]["low"] < twin[0]["low"] and spots[0]["high"] < twin[0]["high"]
    return {"numbers": {"twin": twin[0]["text"], "spots": spots[0]["text"]} if lower else None}


def heritability_words(h: Optional[dict]) -> dict:
    """One heritability label as shown: ``parts`` (each measure with its estimate), ``none`` (the measures with
    no published estimate, said once) and the README's ``meaning``. A section with no README row has neither
    parts nor meaning: the module states no estimate, which is not the same as none being published."""
    if not h or not h.get("found"):
        return {"found": False, "parts": [], "none": [], "meaning": ""}
    if h.get("estimates"):
        # The module's data file states the figures; the README's cells are their prose, never parsed for a bar.
        bars = h["estimates"]
        not_applicable = all(b["status"] == "not_applicable" for b in bars)
        return {"found": True, "parts": [f"{b['kind']} {b['text']}" for b in bars if b["low"] is not None],
                "none": [b["kind"] for b in bars if b["low"] is None and b["scale"] == "differences"],
                "meaning": h.get("meaning") or (bars[0]["note"] if not_applicable else ""), "bars": bars,
                "gap": heritability_gap(bars), "not_applicable": not_applicable}
    measures = (("genes overall", h["genes"]), ("common DNA spots", h["spots"]))
    missing = [name for name, cell in measures if cell.strip().lower() in (HERITABILITY_NOT_FOUND, "")]
    bars = [b for (name, cell), kind in zip(measures, HERITABILITY_KINDS) for b in heritability_bars(name, kind, cell)]
    return {"found": True, "parts": [_heritability_part(name, cell) for name, cell in measures if name not in missing],
            "none": missing, "meaning": h["meaning"], "bars": bars, "gap": heritability_gap(bars),
            "not_applicable": all(cell.strip().lower() == "not applicable" for _, cell in measures)}


# The two kinds of estimate a README row gives, as the bars name them.
HERITABILITY_KINDS = ("twin or family studies", "measured from common DNA spots")
_HERITABILITY_RANGE = re.compile(r"(\d+(?:\.\d+)?)\s*%?\s*(?:to|-|–|—)\s*(\d+(?:\.\d+)?)\s*(%|percent)?")
_HERITABILITY_ONE = re.compile(r"(\d+(?:\.\d+)?)\s*(%|percent)?")


_NAMED_FIGURE = re.compile(r"^\s*([^:;()\d][^:;()]{0,60}?)\s*:\s*(.*\d.*)$", re.S)


def _top_level_parts(cell: str) -> list[str]:
    """A cell split at each ";" outside brackets."""
    parts, depth, start = [], 0, 0
    for i, ch in enumerate(cell):
        if ch in "([":
            depth += 1
        elif ch in ")]":
            depth = max(depth - 1, 0)
        elif ch == ";" and depth == 0:
            parts.append(cell[start:i])
            start = i + 1
    parts.append(cell[start:])
    return [part.strip() for part in parts if part.strip()]


def heritability_bars(name: str, kind: str, cell: str) -> list[dict]:
    """One README cell as its bars: a cell naming several traits ("bad cholesterol: about 66 % (Chinese adult
    twins); good cholesterol: about 27 %; ...") gives one bar per named figure, each carrying its trait's name, never
    one unnamed bar for the first figure (the module seat's substitute reviewer, lipid 3.0.10, 2026-12-24: "about
    66 %" stood over every lipid, the first name cut off). A cell of one figure is `heritability_bar` as before, its
    trait named where the cell names one."""
    parts = _top_level_parts(cell)
    named = [_NAMED_FIGURE.match(part) for part in parts]
    if not parts or not all(named):
        return [heritability_bar(name, kind, cell)]
    bars = []
    for found in named:
        trait, figure = found.group(1).strip(), found.group(2).strip()
        bar = heritability_bar(name, kind, figure)
        # A rest that opens with a bracket keeps its own: more words may follow it ("(...). Gullet cancer: about 12 %").
        detail = bar.get("note", "").strip()
        detail = f" {detail}" if detail.startswith("(") else f" ({detail})" if detail else ""
        bar["note"] = trait[:1].upper() + trait[1:] + detail
        bar["trait"] = trait
        bars.append(bar)
    return bars


def heritability_bar(name: str, kind: str, cell: str) -> dict:
    """One kind of heritability as a bar from 0 to 100 % (Anton, 2026-12-24: "progress bars per each heritability:
    twin, snp ... a yellow subsegment to show uncertainty"): ``low`` and ``high`` in percent, equal for a single
    figure, the stretch between them being the range the sources give. Read from the cell's opening figure only
    (before any bracket or semicolon, where a cell adds the nearest other measure); a fraction such as 0.59 is read
    as 59 %. ``low`` is None where the cell gives no figure, or no figure that can be drawn, and ``text`` then says
    what the cell says; ``note`` is the rest of the cell, shown beside the bar, never dropped."""
    text = cell.strip()
    bar = {"name": name, "kind": kind, "low": None, "high": None, "text": "", "note": ""}
    if text.lower() in (HERITABILITY_NOT_FOUND, ""):
        return {**bar, "text": HERITABILITY_NO_ESTIMATE}
    if text.lower().startswith(HERITABILITY_NOT_FOUND):
        return {**bar, "text": HERITABILITY_NO_ESTIMATE_HERE,
                "note": text[len(HERITABILITY_NOT_FOUND):].strip(" ;,.:")}
    head = re.split(r"[(;]", text, maxsplit=1)[0]
    one, found = _HERITABILITY_ONE.search(head), _HERITABILITY_RANGE.search(head)
    if one is None:
        return {**bar, "text": text}
    # The cell's figure is its first number: a later range may be ages ("69 % among people aged 35 to 60") or another
    # measure ("46 % in women, and 17 to 39 % of cases run in families"), and was drawn in the figure's place.
    found = found if found and found.start() == one.start() else None
    figure = found or one
    # What follows the figure says whose it is, so it stays beside the bar with the rest of the cell.
    note = text[figure.end():].strip(" ;,")
    low, high = (float(found.group(1)), float(found.group(2))) if found else (float(one.group(1)),) * 2
    percent = "%" in figure.group(0) or "percent" in figure.group(0)
    if _HERITABILITY_BOUND.search(head[:figure.start()]):
        # "under 20 %" is a bound, not a value: drawn as a bar it read as exactly 20 % (the module seat's reviewer on
        # Bones, 2026-12-24). Words only.
        return {**bar, "scale": "bound", "text": text[:figure.end()].strip(" ,.:"), "note": note}
    after = _HERITABILITY_BOUND_AFTER.match(text[figure.end():]) or _HERITABILITY_BOUND_CLAUSE.search(text[figure.end():])
    if after and not found and (percent or high > 1):
        # A bound said after its number ("85 % at most", "(twins, an upper value)"): still a bound, never a bar (the
        # lead on skin's acne, 2026-12-24: a ceiling of 85 % was drawn as a measured 85 %). Words only.
        word = "at most" if after.group("most") else "at least"
        return {**bar, "scale": "bound", "text": f"{word} {high:g} %", "note": note}
    if not percent and high <= 1:
        low, high = low * 100, high * 100
    elif not percent:
        return {**bar, "text": text}
    if not 0 <= low <= high <= 100:
        return {**bar, "text": text}
    shown = f"{low:g} to {high:g} %" if high > low else f"{low:g} %"
    if name == "common DNA spots" and _SHARE_OF_INHERITED.search(text):
        # A share of what is inherited, whose whole is the twin figure: drawn beside it, Dupuytren's 67 % read as more
        # than the paper's 38.1 % of the differences (the module seat's reviewer on Bones, 2026-12-24). Words only.
        return {**bar, "scale": "inherited", "note": note,
                "text": f"{shown} of the inherited part, not of all the differences between people"}
    return {**bar, "low": low, "high": high, "text": ("about " if "about" in head.lower() else "") + shown, "note": note}


# A bound's words standing right before the figure ("under 20 %", "< 0.2", "at least about 40 %").
_HERITABILITY_BOUND = re.compile(
    r"(?:\b(?:under|below|less\s+than|up\s+to|at\s+most|over|above|more\s+than|at\s+least|exceed(?:s|ing)?)|[<>≤≥])"
    r"\s*(?:about\s*|~\s*)?$",
    re.IGNORECASE,
)

# The same bound right after the figure: "85 % at most", "85 % (at most)". "At least" anywhere else in the cell is about
# something else: "62 % (..., in 1,137 pairs of Danish twins where at least one had it)" was shown as "at least 62 %"
# (just-dna-curation's model reviewer, Heart and vessels 0.1.6, 2026-12-28).
_HERITABILITY_BOUND_AFTER = re.compile(
    r"\s*[,(]?\s*(?:as\s+)?(?:(?P<most>at\s+most)|(?P<least>at\s+least))\b(?!\s+(?:\d|one\b|two\b|half\b|some\b))", re.IGNORECASE,
)

# Or as a clause of its own that names the figure a bound and holds no other figure: "(twins, an upper value from twin
# studies)"; never "(the lower limit of the interval is 55 %)".
_HERITABILITY_BOUND_CLAUSE = re.compile(
    r"[(,;]\s*(?:an?|the|its)\s+(?:(?P<most>upper\s+(?:value|bound|limit|estimate)|ceiling)"
    r"|(?P<least>lower\s+(?:value|bound|limit|estimate)|floor))\b(?=[^\d(),;]*(?:[),;]|$))",
    re.IGNORECASE,
)

# A common-spots cell stating a share of what is inherited rather than of the differences between people: "67 % of
# what is inherited", "two thirds of the 80 % that is inherited", "of everything inherited".
_SHARE_OF_INHERITED = re.compile(r"\b(?:of|that is)\s+(?:what is\s+|everything\s+|all that is\s+)?inherited\b", re.I)


def _heritability_part(name: str, cell: str) -> str:
    """One measure with its cell. A cell that opens with the contract's "not yet found" and goes on (the nearest
    measure a study did publish, in brackets or after the words) keeps what follows, and its opening is said as no
    estimate for this trait: "genes overall not yet found for gripping weakly; the nearest measure is 48 to 55 %"
    read as no genes found (the model reviewer, Bones, joints and pain 0.1.0, 2026-12-23)."""
    text = cell.strip()
    if not text.lower().startswith(HERITABILITY_NOT_FOUND):
        return f"{name} {text}"
    rest = text[len(HERITABILITY_NOT_FOUND):].strip()
    if rest.lower().startswith("for "):  # the cell names the trait itself: "not yet found for gripping weakly; ..."
        return f"{name}: no estimate available {rest}"
    joined = f" {rest}" if rest[:1] in "(" else f"{rest}" if rest[:1] in ";,." else f": {rest}"
    return f"{name}: {HERITABILITY_NO_ESTIMATE_HERE}{joined}"


COMMONNESS_HEADING = "How common is it"
_PMID = re.compile(r"\bPMID:?\s*(\d+)", re.IGNORECASE)


def readme_commonness(module_dir: Optional[Path]) -> list[dict]:
    """The rows of the README's ``## How common is it`` table: how many people have or get each condition, so that
    "higher odds" means something (Anton, 2026-12-24; just-dna-curation's shape: ``| Report section | How common |
    Population | Source |``, its first cell a ``category``, as in the heritability table). A section the module has no
    defensible figure for has no row there. ``source`` keeps the cell's words, ``pmids`` its PubMed ids, linked."""
    rows: list[dict] = []
    for line in readme_section_lines(module_dir, COMMONNESS_HEADING):
        cells = [c.strip() for c in line.strip().strip("|").split("|")] if line.strip().startswith("|") else []
        if len(cells) < 4 or set("".join(cells)) <= set("-: ") or cells[0].lower() == "report section" or not cells[1]:
            continue
        source = _PMID.sub("", cells[3]).strip(" ,;.")
        rows.append({"section": cells[0], "common": cells[1], "population": cells[2],
                     "source": cells[3] if source else "", "pmids": _PMID.findall(cells[3])})
    return rows


def commonness_for(table: list[dict], names: list[str], *, only_table: bool) -> Optional[dict]:
    """One section's row of `readme_commonness`, matched as the heritability label is (`readme_row_for`); ``found:
    False`` where the module gives other sections a figure and this one none; None where it has no such table."""
    return readme_row_for(table, names, only_table=only_table) if table else None


def readme_heritability(module_dir: Optional[Path]) -> list[dict]:
    """The rows of the README's ``## How heritable is it`` table, one per report section.

    The contract just-dna-curation's module seat set on 2026-12-20 (77b87300; the maintainer: "Heritability
    label must be in all the relevant tables"): one table, ``| Report section | Genes overall (twin or family
    studies) | Common DNA spots | What it means |``, whose first cell is exactly a ``category`` of the module's
    rows (a module with one blank category names its trait instead). ``[]`` without the section or its table.
    """
    rows: list[dict] = []
    for line in readme_section_lines(module_dir, HERITABILITY_HEADING):
        cells = [c.strip() for c in line.strip().strip("|").split("|")] if line.strip().startswith("|") else []
        if len(cells) < 4 or set("".join(cells)) <= set("-: ") or cells[0].lower() == "report section":
            continue
        rows.append({"section": cells[0], "genes": cells[1], "spots": cells[2], "meaning": cells[3]})
    # The figures of the module's `heritability.csv` for each section (`heritability_estimates`); a section the file
    # lists and the README does not still gets a row, with no README text.
    estimates = heritability_estimates(module_dir)
    for row in rows:
        if row["section"] in estimates:
            row["estimates"] = estimates.pop(row["section"])
    rows += [{"section": section, "genes": "", "spots": "", "meaning": "", "estimates": found}
             for section, found in estimates.items()]
    return rows


# The data file just-dna-curation's `curate export` writes beside a module (its module seat, 2026-12-24, 115e3734):
# `category,kind,low,high,status,groups,pmid,note`, one line per report section and estimate, `low`/`high` shares 0-1.
HERITABILITY_FILE = "heritability.csv"
# The same facts as a table of the format (0.16, RM648; `just_dna_format.trait_facts.HeritabilityRow`): `category, trait,
# population, status, kind, low, high, bound, pmid, doi, caption, note`. Read before the CSV, which older modules carry.
HERITABILITY_TABLE = "heritability.parquet"
# The word for "a figure is stated": the curators' CSV, then the format.
_HERITABILITY_STATED = frozenset({"found", "estimated"})
# A note this short is printed beside its bar; a longer one waits in the fold.
HERITABILITY_CAPTION_CHARS = 100
# Each kind as the bar names it. `twin_or_family` (also written `twin`) and `common_variants` are shares of the
# differences between people; `share_of_heritable` is a share of what is inherited (its denominator is the twin
# figure), so it is never drawn on their scale (the module seat, 654536035: Dupuytren's 67 % would read as twice the
# paper's 38.1 %).
HERITABILITY_FILE_KINDS = {
    "twin_or_family": "twin or family studies",
    "twin": "twin or family studies",
    "common_variants": "measured from common DNA spots",
    "share_of_heritable": "share of the inherited part that common DNA spots explain",
    "one_region": "explained by one stretch of the genome",
}
_HERITABILITY_KIND_ORDER = ("twin_or_family", "twin", "common_variants", "share_of_heritable", "one_region")
# Kinds on a scale of their own, written in words and never drawn beside the two shares of the differences between
# people (just-dna-curation's lead, 171b8462: `one_region` is the share one named stretch explains, eye colour's 74 %).
_HERITABILITY_OWN_SCALE = {
    "share_of_heritable": ("inherited", "of the inherited part, not of all the differences between people"),
    "one_region": ("region", "of the differences between people, explained by one stretch of the genome alone"),
}
# What each absence is said as: none of them is a zero.
HERITABILITY_STATUS_WORDS = {
    "not_yet_found": HERITABILITY_NO_ESTIMATE,
    "not_estimated": HERITABILITY_NO_ESTIMATE,
    "not_applicable": "does not apply to this section",
    "unknown": "not known",
}


def heritability_estimates(module_dir: Optional[Path]) -> dict[str, list[dict]]:
    """The module's ``heritability.parquet``, else its ``heritability.csv``, by report section, each line as one bar
    (`estimate_bar`), in the order twin or family, common DNA spots, share of the inherited part. ``{}`` where the
    module has neither file."""
    if module_dir is None:
        return {}
    if (module_dir / HERITABILITY_TABLE).exists():
        lines = pl.read_parquet(module_dir / HERITABILITY_TABLE).to_dicts()
    elif (module_dir / HERITABILITY_FILE).exists():
        with (module_dir / HERITABILITY_FILE).open(encoding="utf-8", newline="") as handle:
            lines = list(csv.DictReader(handle))
    else:
        return {}
    by_section: dict[str, list[dict]] = {}
    for line in lines:
        by_section.setdefault((line.get("category") or "").strip(), []).append(estimate_bar(line))
    order = {kind: i for i, kind in enumerate(_HERITABILITY_KIND_ORDER)}
    return {section: sorted(bars, key=lambda b: order.get(b["source_kind"], len(order)))
            for section, bars in by_section.items() if section}


def _share(value: str | float | None) -> Optional[float]:
    """A share from 0 to 1 as a percent, None where the cell is empty or not such a share. The format's table holds
    numbers, a zero among them; the CSV holds text."""
    if isinstance(value, (int, float)):
        return value * 100 if 0 <= value <= 1 else None
    text = (value or "").strip()
    if not re.fullmatch(r"\d+(?:\.\d+)?", text):
        return None
    share = float(text)
    return share * 100 if share <= 1 else None


def _percent_text(value: float) -> str:
    return f"{float(f'{value:.3g}'):g}"


_HERITABILITY_BOUND_WORDS = {"at_most": "at most", "at_least": "at least"}


def estimate_bar(line: dict) -> dict:
    """One line of ``heritability.parquet`` or ``heritability.csv`` as a bar, the shape `heritability_bar` gives a README cell, plus ``scale``
    (``differences`` for a share of the differences between people, ``inherited`` for a share of the inherited part,
    which is shown in words only, as is ``region``, one stretch's share), the line's ``pmid``, or its ``doi``
    where the paper is not in PubMed, ``groups``, ``short`` (the few words written for a reader beside the bar: the
    format's ``caption``, the CSV's optional ``short``) and ``measured`` (the format's ``trait`` and ``population``:
    what was measured where the section does not say it, and in whom). A line with no
    figure keeps its row and says which absence it is (`HERITABILITY_STATUS_WORDS`), never a bar at zero."""
    source_kind = (line.get("kind") or "").strip()
    status = (line.get("status") or "").strip()
    low, high = _share(line.get("low")), _share(line.get("high"))
    pmid, trait, population = ((line.get(column) or "").strip() for column in ("pmid", "trait", "population"))
    if low is not None and high is None:
        high = low
    bar = {"name": source_kind or "estimate", "source_kind": source_kind,
           "kind": HERITABILITY_FILE_KINDS.get(source_kind, "estimate"),
           "scale": _HERITABILITY_OWN_SCALE.get(source_kind, ("differences", ""))[0],
           "low": None, "high": None, "text": "", "note": (line.get("note") or "").strip(),
           "pmid": pmid if pmid.isdigit() else "", "doi": "" if pmid.isdigit() else (line.get("doi") or "").strip(),
           "status": status, "measured": ", ".join(part for part in (trait, population) if part),
           "groups": (line.get("groups") or "").strip(),
           "short": (line.get("caption") or line.get("short") or "").strip()}
    # What a reader sees beside the bar: the `short` cell, else a note short enough to read there. Several lines of one
    # kind in one section (Lipid's three twin figures) were three identical labels until each said whose figure it is.
    bar["caption"] = bar["short"] or bar["measured"] or (bar["note"] if len(bar["note"]) <= HERITABILITY_CAPTION_CHARS else "")
    if status not in _HERITABILITY_STATED or low is None or high is None or high < low:
        return {**bar, "text": HERITABILITY_STATUS_WORDS.get(status, HERITABILITY_STATUS_WORDS["unknown"])}
    shown = f"{_percent_text(low)} to {_percent_text(high)} %" if high > low else f"{_percent_text(low)} %"
    bound = _HERITABILITY_BOUND_WORDS.get((line.get("bound") or "").strip())
    if bound:
        # A ceiling or a floor, never a measurement: words only (just-dna-curation's `bound` column, 654670471; the
        # bones twin figure "under 20 %" was drawn as exactly 20 %). A bound states one figure.
        return {**bar, "scale": "bound", "text": f"{bound} {_percent_text(high if bound == 'at most' else low)} %"}
    if source_kind in _HERITABILITY_OWN_SCALE:
        # Words only: a bar beside the others would put a share of another whole on their scale.
        return {**bar, "text": f"{shown} {_HERITABILITY_OWN_SCALE[source_kind][1]}"}
    return {**bar, "low": low, "high": high, "text": shown}


def heritability_for(table: list[dict], names: list[str], *, only_table: bool) -> dict:
    """One section's heritability label: its row of `readme_heritability` (`readme_row_for`)."""
    return readme_row_for(table, names, only_table=only_table)


def readme_row_for(table: list[dict], names: list[str], *, only_table: bool) -> dict:
    """One section's row of a README table keyed by report section, matched by name, else ``found: False``.

    Matched exactly first, then with a trailing expansion such as "(IBS)" set aside and case ignored, as the
    trait descriptions are; two matches are ambiguous and read as not found, never a guess. ``only_table``: the
    module renders one table, so a README with a single row labels it whatever its name (coronary's blank
    category, row "Coronary artery disease"). Never a neighbouring trait's row, never a zero.
    """
    wanted = [n.strip() for n in names if n and n.strip()]
    exact = [r for r in table if r["section"] in wanted]
    loose_names = {_EXPANSION.sub("", n).lower() for n in wanted}
    loose = [r for r in table if _EXPANSION.sub("", r["section"]).lower() in loose_names]
    for found in (exact, loose):
        if len(found) == 1:
            return {"found": True, **found[0]}
        if len(found) > 1:
            log_message(message_type="report:readme_row_ambiguous", names=wanted, matches=len(found))
            return {"found": False}
    if only_table and len(table) == 1:
        return {"found": True, **table[0]}
    return {"found": False}


def readme_section(module_dir: Optional[Path], heading: str) -> list[str]:
    """Paragraphs of one ``## <heading>`` section of a module's README, or ``[]`` when there is none.

    A phenotype result is produced by a rule ("A and B both show; O shows only when both copies are
    O"), and a lay reader needs that rule in words before the result makes sense. The format has no
    field for it, but the README travels with the module, so the report reads the section by name.
    Only a module on this machine has its README at hand; a remote one simply renders no block.
    """
    if module_dir is None or not (module_dir / "README.md").exists():
        return []
    lines = (module_dir / "README.md").read_text(encoding="utf-8").splitlines()
    wanted = f"## {heading}".lower()
    inside, body = False, []
    for line in lines:
        if line.startswith("## "):
            if inside:
                break
            inside = line.strip().lower() == wanted
            continue
        if inside:
            body.append(line)
    paragraphs = [" ".join(p.split()) for p in "\n".join(body).split("\n\n")]
    return [p for p in paragraphs if p]


# What the format's `function_status` says of a gene version, in words, the narrower claim first.
_LOWERED_FUNCTION: tuple[tuple[frozenset[str], str, str], ...] = (
    (frozenset({"no_function"}), "that does not work", "that do not work"),
    (frozenset({"no_function", "decreased_function"}), "that works less than usual or not at all",
     "that work less than usual or not at all"),
)


def shared_by_every_pair(gene: dict, functions: dict[str, str]) -> str:
    """What every pair of versions still fitting an ambiguous gene has in common, from the module's own function of each
    version (`allele_function.function_status`); "" where the module does not say it of all of them.

    TPMT *1/*3A and *3B/*3C both fit one file: which pair is open, a copy that does not work is not (just-dna-curation's
    module seat, 2026-12-28). It names no pair and gives no medicine; nothing is said while a version is unplaced or
    could not be assessed, since the pairs listed are then not all that fit."""
    if gene.get("status") != "ambiguous" or gene.get("alleles_not_assessable") or gene.get("unpaired_haplotypes"):
        return ""
    pairs = {(c.get("haplotype_a"), c.get("haplotype_b")) for c in gene.get("candidates") or []}
    if len(pairs) < 2 or any(c.get("not_assessable") for c in gene["candidates"]) \
            or any(functions.get(allele) is None for pair in pairs for allele in pair):
        return ""
    for statuses, one, both in _LOWERED_FUNCTION:
        fewest = min(sum(functions[allele] in statuses for allele in pair) for pair in pairs)
        if fewest:
            copies = f"at least one copy of {gene['gene']} {one}" if fewest == 1 else f"two copies of {gene['gene']} {both}"
            return f"Every pair of versions that fits has {copies}."
    return ""


def phenotype_rules(module_name: str, info: Optional[ModuleInfo]) -> dict[str, dict]:
    """Per gene, the rule a professional checks a call against, read through the caller's own loader.

    ``alleles`` lists each named version with the bases that define it. The combiner then comes in
    one of the format's two shapes: ``pairs`` (enumerative: every allele pair the module maps and the
    result it gives) or ``activity`` + ``bins`` (score-and-bin: each allele's activity value, and
    the score range each result covers). This is the phenotype module's equivalent of a variant
    row's evidence, and it lives in the professional fold. Empty when the module is not a phenotype
    module.
    """
    # A weights-led module that also carries pairs (RM8) has the same rule tables; without them its
    # positions table read "reference in every version" at both APOE sites.
    if info is None or (module_kind(info) != "phenotype" and not has_pair_combiner(info)):
        return {}
    definition = load_phenotype_definition(module_name, info)
    functions: dict[str, dict[str, str]] = {}
    if info.allele_function_url is not None:
        table = scan_module_table(module_name, ModuleTable.ALLELE_FUNCTION, module_info=info).collect()
        if "function_status" in table.columns:
            for row in table.select("gene", "allele", "function_status").drop_nulls().iter_rows(named=True):
                functions.setdefault(row["gene"], {})[row["allele"]] = row["function_status"]
    rules: dict[str, dict] = {}
    for gene, g in definition.genes.items():
        alleles = [
            {
                "name": name,
                "defined_by": [
                    {
                        "rsid": g.site_meta[key].get("rsid"),
                        "chrom": key.split(":")[0],
                        "start": int(key.split(":")[1]),
                        "allele": " or ".join(sorted(either_letters(base))) if either_letters(base) else base,
                        "either": either_letters(base) is not None,
                    }
                    for key, base in sites.items()
                ],
            }
            for name, sites in g.haplotype_alleles.items()
        ]
        # One row per pair and result: a drug module repeats a pair once per clinical context's row.
        pairs = [dict(p) for p in dict.fromkeys(
            (("pair", f"{d['haplotype_a']}/{d['haplotype_b']}"), ("phenotype", d.get("phenotype") or ""))
            for d in g.diplotypes)]
        activity = [{"allele": allele, "value": value} for allele, value in g.activity_values.items()]
        bins = [
            {
                "range": _score_range(b.get("measure_min"), b.get("measure_max")),
                "phenotype": b.get("phenotype") or "",
            }
            for b in g.activity_bins
        ]
        medicines: dict[tuple[str, Optional[str]], set[str]] = {}
        for d in g.diplotypes:
            if d.get("drug") and d.get("conclusion"):
                medicines.setdefault((d["drug"], d.get("clinical_context")), set()).add(d["conclusion"])
        rules[gene] = {"alleles": alleles, "pairs": pairs, "activity": activity, "bins": bins, "medicines": medicines,
                       "medicine_texts": medicine_texts(g.diplotypes), "functions": functions.get(gene, {})}
    return rules


def _score_range(low: Optional[float], high: Optional[float]) -> str:
    """An activity bin's bounds as a professional reads them: ``0``, ``0.25 to 0.5``, ``at least 1``."""
    if low is not None and high is not None:
        return f"{low:g}" if low == high else f"{low:g} to {high:g}"
    if low is not None:
        return f"at least {low:g}"
    if high is not None:
        return f"at most {high:g}"
    return "any"


def build_module_provenance(
    module_names: list[str],
    module_outputs: dict[str, ModuleOutputMapping],
    module_infos: dict[str, ModuleInfo],
) -> list[dict]:
    """One row per rendered module naming the bytes it came from.

    This is what lets a saved report be tied to the module version that produced it, and a stale
    one be told from a current one — the report used to name only the module, which is a moving
    target across a republish.

    Every field is reported exactly as far as it was established. A module discovered on
    HuggingFace has no manifest fetched at all (``scan_module_table`` reads the parquet URL and
    nothing else), so its version and digest are genuinely unknown here, and the template says so
    rather than implying an unversioned module. The digest is the module's own claim; whether the
    files matched it is ``files_match`` (``check_module_files``, RM7): True, False, or None when the
    run did not check (a remote module, or a manifest written before the check existed).
    """
    rows: list[dict] = []
    for name in module_names:
        output = module_outputs.get(name)
        info = module_infos.get(name)
        digest = (output.digest if output else None) or ""
        version = (output.version if output else None) or ""
        texts_version, texts_digest, _ = read_module_provenance(info)
        rows.append(
            {
                "name": name,
                "display_name": module_display(name, info)[0],
                "version": (output.version if output else None) or "",
                "digest": digest,
                # Merkle roots are 64 hex characters and the leading ones identify a build well
                # enough to compare two reports by eye; the full value stays in manifest.json.
                "digest_short": digest.split(":")[-1][:12],
                # The checks the module's own manifest says did not run, where its limits are shown.
                "skipped_checks": skipped_checks(local_module_dir(info)),
                "lead_table": (output.lead_table if output else None)
                or (info.lead_table if info is not None else "weights"),
                # What the module says its `weight` column means (format 0.6, RM92), verbatim and
                # unparsed. Empty means the module has not said — which the template must render as
                # *Not stated*, never as an assurance that the weights mean anything in particular.
                "weighting": (output.weighting if output else None) or "",
                "source_url": _shareable_source(
                    (output.source_url if output else None)
                    or (info.source_url if info is not None else "")
                    or "",
                    info,
                    (output.version if output else None) or "",
                ),
                "files_match": output.files_match if output else None,
                "files_check": (output.files_check if output else None) or "",
                "coverage": output.coverage if output else None,
                # The build the page's texts, studies and descriptions come from: the module as it is installed when
                # the page is drawn, which need not be the one that read the results above.
                "texts_version": texts_version or "",
                "texts_digest": texts_digest or "",
                "texts_differ": builds_differ((version, digest), (texts_version, texts_digest)),
                # The README this report read its section texts and heritability from: it sits outside the
                # digest, so the record names it by the publisher's own hash, and says whether the file here
                # is that one (None: not checked).
                **dict(zip(("readme_sha256", "readme_matches"), module_readme_hash(local_module_dir(info)))),
            }
        )
    return rows


#: What *Technical details* says for a module read from this computer instead of its path. It says
#: nothing of publication: a local copy of a published module read "not published" (just-dna-curation's
#: reviewer, sleep_rhythm_quirks 1.0.3 from the polygon).
LOCAL_MODULE_SOURCE = "This computer (a local installation)"


def _shareable_source(url: str, info: Optional[ModuleInfo] = None, version: str = "") -> str:
    """A module's source as a report may show it: a remote URL verbatim, a local path never.

    A report is downloaded and passed on; a filesystem path names the machine's folders and means
    nothing to anyone else (RM12: a coronary 2.1.0 report printed `data/interim/registered_modules`).
    Local means an absolute path or `file://` URL (`is_local_module_url`), or a relative path that
    exists here. A scheme-less `org/repo` is the HuggingFace shorthand discovery records for a published
    module, and is shown as it is: taking every scheme-less URL for local labelled all ten published
    modules "not published" (fd8cf62, caught by the Codex reading of both public reports).

    A local copy whose manifest carries a registry's identity and publication time (a Catalog install,
    or a download from a registry) names it: the module's own claim, which the *Build* column's
    files check verifies against the files read.
    """
    if not url:
        return ""
    if is_local_module_url(url) or ("://" not in url and Path(url).exists()):
        if info is not None and info.manifest_published_at and info.manifest_namespace:
            ident = f"{info.manifest_namespace}/{info.name}" + (f" {version}" if version else "")
            day = str(info.manifest_published_at)[:10]
            return f"This computer: a copy of {ident}, published to a module registry on {day}"
        return LOCAL_MODULE_SOURCE
    return url


def file_spelling(row: dict) -> Optional[str]:
    """How the file wrote a record the engine read at this row's position under the module's spelling
    (`chrom:position ref>alt`), or None for a row read as the file wrote it."""
    if row.get(FILE_START) is None:
        return None
    return f"{row.get('chrom')}:{row[FILE_START]} {row.get(FILE_REF)}>{(row.get(FILE_ALT) or '').replace('|', ',')}"


#: Why a module position has no row, for a reader (keys: `restoration.COVERAGE_REASONS`).
COVERAGE_REASON_TEXT: dict[str, str] = {
    # Plain words for a reader with no genetics background (the maintainer, 2026-12-13, of the Big Five
    # 3.1.0 report: "Will a normal non-bioinformatics user understand it?"; just-dna-curation's wording).
    # No "call", "position", "quality filter" or "map".
    # A reference genotype the file states (a chip's most common row) with no module row for it.
    "reference_genotype": "your DNA was read here and shows the common version, and the module describes only other versions",
    "no_reading": "your file has an entry here without a complete reading",
    "other_genotype": "your DNA has a version of this variant that the module has no information about",
    "nearby_indel_unresolved": "your file has a change of the same kind a few letters away, and it could not be told whether it is this one",
    "quality_filtered": "your DNA was read here, but not clearly enough to trust the result",
    # A genotyping-chip export (`restoration.chip_refusal`): no "probe", "array" or "position".
    "not_on_chip": "your file comes from a genotyping chip, which did not test this place in the DNA or gave no result there, so nothing is known here",
    "restoration_off": "your file lists no difference here, and with this kind of file that cannot be taken to mean the common version",
    "no_reference_row": "your test gave no result here, which usually means the common version, but the module says nothing about the common version",
    "large_change": "this is a large change in the DNA, and a file like yours usually lists only small ones, so whether you have it is not known",
    "ambiguous_position": "your test gave no result here, and this variant sits in more than one place in the DNA, so nothing can be assumed",
    "hard_region": "this part of the DNA is hard for any test to read (it repeats), so no result here means nothing",
    "requires_callable": "your test gave no result here, and the module asks for proof this part was read before it assumes the common version",
    "no_nearby_call": "your test did not read this part of the DNA, or not clearly",
    "unexplained": "for a reason this report could not tell",
    # A comparison's outer join only (`site_genotypes`): two records at the position that disagree.
    "conflicting_calls": "your file has more than one result here, and they disagree",
}


def chip_file_notes(sample_dir: Path) -> dict:
    """What a report says of a sample whose file is a genotyping-chip export, read from the record normalization
    kept beside its parquet (`restoration.VCF_FACET_NAME`); `{}` for any other sample, and for one with no record.

    ``label`` is the format in a reader's words (`input_formats`), ``positions`` how many places the file gives a
    result at, ``lifted_from`` and ``left_behind`` what the conversion to GRCh38 cost, ``no_result`` the places the
    chip tested and gave no result at, ``indel_codes`` the insertion and deletion results that cannot be read
    without the chip maker's own list.
    """
    path = sample_dir / VCF_FACET_NAME
    if not path.exists():
        return {}
    record = json.loads(path.read_text(encoding="utf-8"))
    if input_kind_of_record(record) != "chip":
        return {}
    chip = record.get("chip") or {}
    lift = record.get("liftover") or {}
    described = format_by_id(record.get(INPUT_FORMAT_KEY))
    unlifted = lift.get("unlifted_reasons") or {}
    return {
        "label": described.label if described is not None else "a genotyping-chip export",
        "positions": chip.get("rows_kept"),
        "lifted_from": record.get("lifted_from"),
        # Rows the conversion itself could not carry; rows with no result or an unread code never reached it.
        "left_behind": sum(count for reason, count in unlifted.items() if reason != "ref_unread") if unlifted else None,
        "no_result": chip.get("no_calls"),
        "indel_codes": chip.get("indel_codes"),
    }


def file_origin(sample_dir: Path) -> dict[str, bool]:
    """What the sample's file holds beside measured differences, by just-vcf's record (`VCF_FACET_NAME`): ``imputed``,
    genotypes calculated from the DNA around them (GitHub issue 77), and ``blocks``, a gVCF's stretches read and found
    like the reference, which normalization does not keep yet (issue 76). Both False without a record."""
    path = sample_dir / VCF_FACET_NAME
    record = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    return {"imputed": record.get("callset_type") == CallsetType.IMPUTED.value, "blocks": record.get("absence_means") == "blocks"}


def mark_imputed(sections: list[dict], phenotype_modules: list[dict], model_modules: list[dict]) -> None:
    """Mark every result taken from an imputed file, in place: no place of it is said to be read directly. The file
    mixes measured and calculated places and the prepared copy does not keep which is which, so all are marked."""
    for v in (v for section in sections for v in section_rows(section)):
        v["imputed"] = not v.get("restored")
    for gene in (g for entry in phenotype_modules for g in entry["genes"]):
        gene["from_imputed"] = True
    for model in (m for entry in model_modules for m in entry["models"]):
        model["reading"] = model["reading"].replace("read directly from your file", "taken from your file, which is imputed")


def coverage_reason_text(reason: Optional[str], person: bool = False) -> str:
    """`COVERAGE_REASON_TEXT` for one reason; about a named person (a comparison's cell, which names them before it),
    "their DNA", never "your DNA" (the lead, 2026-12-24: "Son 2: your DNA was read here...")."""
    text = COVERAGE_REASON_TEXT.get(reason or "", "not recorded why")
    return about_person(text) if person else text


#: Whom a report speaks of: a person, or an animal in a report on another species (the lead, 2026-12-27, of six dogs
#: compared in words about people). Used by the templates and by the comparison's own texts.
_PERSON_WORDS = {"one": "person", "many": "people", "many_own": "people's", "a_one": "a person", "everyone": "everyone", "anyone": "anyone",
                 "no_one": "no one", "doctor": "doctor", "young": "children", "you": "you", "your": "your", "you_have": "you have", "you_carry": "you carry"}
_ANIMAL_WORDS = {"one": "animal", "many": "animals", "many_own": "animals'", "a_one": "an animal", "everyone": "every animal",
                 "anyone": "any animal", "no_one": "no animal", "doctor": "vet", "young": "offspring"}


def subject_words(other_species: Optional[dict]) -> dict[str, str]:
    """The words a report uses for whom it is about; ``other_species`` is `species_report_notes`' answer."""
    if not other_species:
        return _PERSON_WORDS
    # The owner reads it: the file is theirs ("your file"), the letters are the animal's.
    animal = f"the {other_species.get('common_name') or 'animal'}"
    return {**_ANIMAL_WORDS, "you": animal, "your": f"{animal}'s", "you_have": f"{animal} has", "you_carry": f"{animal} carries"}


def about_person(text: str) -> str:
    """A reason worded for the reader, reworded about a person named just before it: "your" becomes "their"."""
    return re.sub(r"\b([Yy])our\b", lambda m: "Their" if m.group(1) == "Y" else "their", text)


def about_animal(text: str, words: dict[str, str]) -> str:
    """A reason worded for the reader, in a report on an animal (`subject_words`): the DNA is the animal's, the file
    and the test stay its owner's ("your DNA was read here" stood on a dog's page, 2026-12-30)."""
    return text.replace("your DNA", f"{words['your']} DNA").replace("whether you have it", f"whether {words['you_have']} it")


def _place_order(chrom: str, start: int) -> tuple[bool, int, str, int]:
    """Chromosomes as a reader counts them (2 before 10), the lettered ones after the numbered."""
    return (not chrom.isdigit(), int(chrom) if chrom.isdigit() else 0, chrom, start)


def module_coverage_notes(module_provenance: list[dict]) -> dict[str, dict]:
    """Module name to what its section says about positions not read (RM14, item 6).

    Only a module with coordinates has a count (`site_coverage`); one that read every position says
    nothing beyond the count. Reasons with no position are left out, the rest keep the engine's order.
    """
    notes: dict[str, dict] = {}
    for row in module_provenance:
        coverage = row.get("coverage")
        if not coverage or not coverage.get("sites"):
            continue
        reasons = [
            {"count": coverage[key], "text": text}
            for key, text in COVERAGE_REASON_TEXT.items()
            if coverage.get(key)
        ]
        notes[row["name"]] = {
            "sites": coverage["sites"],
            "read": coverage.get("read", 0),
            "not_read": coverage["sites"] - coverage.get("read", 0),
            "reasons": reasons,
            # Positions with a passing call, any genotype; None from a run before it was counted.
            "called": coverage.get("called"),
        }
    return notes


#: The `restoration_off` reason for a file whose build nothing names (GitHub issue 54), in the same plain words.
BUILD_UNKNOWN_REASON_TEXT = (
    "your test gave no result here, and your file does not say which version of the human reference it was read "
    "against, so no result cannot be taken to mean the common version"
)


def say_build_unknown(coverage_notes: dict[str, dict]) -> None:
    """For a sample whose file names no build (`restoration.build_unknown`): each section's count of places not read
    says why nothing was inferred, instead of the general "with this kind of file". Changes `coverage_notes` in
    place and marks each note `build_unknown`."""
    for note in coverage_notes.values():
        for reason in note["reasons"]:
            if reason["text"] == COVERAGE_REASON_TEXT["restoration_off"]:
                reason["text"] = BUILD_UNKNOWN_REASON_TEXT
        note["build_unknown"] = True


#: How many of a module's unread places a section of another species' report lists one by one.
UNLISTED_PLACES_SHOWN = 50


def say_unlisted_places(coverage_notes: dict[str, dict], modules_dir: Path, species: dict) -> None:
    """For a report about another species: say of each place a module could not read why, place by place.

    Nothing is inferred for such a genome (restoration is off for it), so a place its file does not list is
    exactly that, and never "not found": the reason's words say so with the species named, and the section
    lists the places (`places`: chromosome, position and the reason, from the run's own
    `{module}_unread_sites.parquet`, the first `UNLISTED_PLACES_SHOWN`). ``species`` is `species_report_notes`' answer.
    Changes `coverage_notes` in place.
    """
    species_label, words = species["label"], subject_words(species)
    unlisted = (
        f"the file does not list this place. For a {species_label} genome nothing is inferred at a place the "
        f"file leaves out, so this is not a result"
    )
    for module, note in coverage_notes.items():
        for reason in note["reasons"]:
            if reason["text"] == COVERAGE_REASON_TEXT["restoration_off"]:
                reason["text"] = unlisted
            reason["text"] = about_animal(reason["text"], words)
        note["other_species"] = species_label
        path = unread_sites_path(modules_dir, module)
        if not path.exists():
            continue
        sites = sorted(pl.read_parquet(path).iter_rows(named=True), key=lambda r: _place_order(r["chrom"], r["start"]))
        note["places"] = [
            {"chrom": row["chrom"], "start": row["start"],
             "why": about_animal(unlisted if row["reason"] == "restoration_off"
                                 else COVERAGE_REASON_TEXT.get(row["reason"], row["reason"]), words)}
            for row in sites[:UNLISTED_PLACES_SHOWN]
        ]


def builds_differ(run: tuple[Optional[str], Optional[str]], texts: tuple[Optional[str], Optional[str]]) -> Optional[bool]:
    """Whether two (version, digest) pairs name different builds of a module: by digest where both state one. Without
    both digests, two versions that differ are two builds, and one version is None: a module can be built again under
    its version, so nothing shows that the builds are the same (the model reviewer, 2026-12-28)."""
    if run[1] and texts[1]:
        return run[1] != texts[1]
    return True if run[0] and texts[0] and run[0] != texts[0] else None


def info_for_results(info: ModuleInfo, output: Optional[ModuleOutputMapping]) -> ModuleInfo:
    """The installed module as the report may use it beside *output*'s results: itself, or, where another build read
    them, a copy without the tables that explain a result (studies, ClinVar reviews and disagreements, combinations,
    reference scores), marked ``texts_withheld``. A result then stands with the text it was read with, and its place says
    that the matching explanation is not available, instead of showing another build's (the model reviewer, 2026-12-28)."""
    if output is None:
        return info
    version, digest, _ = read_module_provenance(info)
    if not builds_differ((output.version, output.digest), (version, digest)):
        return info
    return info.model_copy(update={
        "texts_withheld": True, "studies_url": None, "concordance_url": None, "clinical_assertions_url": None,
        "meta_url": None if info.model_terms_url is None else info.meta_url, "meta_resolved_url": None,
        "score_references_url": None})


def section_rows(section: dict) -> list[dict]:
    """Every variant row of one section's view model: a module's table, Longevity Map's pathways, a drug section."""
    if "variants" in section:
        return section["variants"]
    parts = list(section["categories"].values()) if "categories" in section else section.get("drugs") or []
    return [v for part in parts for v in part["variants"]]


def texts_of_another_build(module_provenance: list[dict], person: str = "") -> dict[str, list[dict]]:
    """Module name to what its section says when its results and its texts come from different builds of the module
    (Thrombophilia, 2026-12-28: results of 3.0.13 beside the studies of 3.0.14 put 1.04 beside 0.96 for one variant).

    ``person`` names whose results they are, on a page about several."""
    def named(version: str, digest: str, other: str) -> str:
        build = f"build {digest.split(':')[-1][:12]}"
        return build if not version else f"version {version}, {build}" if version == other and digest else f"version {version}"

    return {
        row["name"]: [{"person": person,
                       "run": named(row["version"], row["digest"], row["texts_version"]),
                       "texts": named(row["texts_version"], row["texts_digest"], row["version"]),
                       "unchecked": not row["texts_differ"]}]
        for row in module_provenance
        if row.get("texts_differ") or (row.get("texts_differ", False) is None and (row.get("version") or row.get("digest"))
                                       and (row.get("texts_version") or row.get("texts_digest")))
    }


def files_mismatch_warnings(module_provenance: list[dict]) -> dict[str, str]:
    """Module name to the library's reason, for every module whose files did not match (RM7).

    The template puts this at the top of the module's own section (desk #92's default: warn and go
    on), so a reader meets it before the results it qualifies.
    """
    return {row["name"]: row["files_check"] for row in module_provenance if row["files_match"] is False}


_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z])")
_GUIDELINE_LEVELS = frozenset({"1A", "1B"})


def _first_sentence(text: str) -> str:
    """The first sentence of a module's conclusion: the report voice's result layer."""
    return _SENTENCE_END.split(text.strip(), maxsplit=1)[0] if text and text.strip() else ""


def _conditions(variant: dict) -> list[str]:
    """A ClinVar row's condition names, which its panel writes as the row's `phenotype`, `|`-separated. A row built
    for the page already carries them (`conditions`), its `phenotype` being put in words (`condition_words`)."""
    if variant.get("conditions") is not None:
        return list(variant["conditions"])
    names = [part.strip() for part in (variant.get("phenotype") or "").split("|")]
    return [name for name in names if name and name.lower() not in ("not provided", "not specified")]


def condition_words(phenotype: str) -> str:
    """A result as a reader sees it: the condition names a ClinVar panel joins with `|` listed with semicolons, "not
    provided" left out where another is named ("Hereditary cancer-predisposing syndrome|not provided|Colon cancer"
    stood in a cell; the seven-person comparison, 2026-12-28). Any other result is unchanged."""
    text = phenotype.strip()
    if "|" not in text:
        return text
    return "; ".join(_conditions({"phenotype": text})) or "Condition not provided"


_INHERITANCE_HINTS = {
    "recessive": "Recessive: the condition usually appears only when both copies of the gene carry such a variant. "
                 "A person with one copy is usually a carrier: not expected to have the condition, and able to pass "
                 "the variant on. A child would have it only if each parent passed on a copy.",
    "dominant": "Dominant: one copy of the variant can be enough for the condition to appear.",
    "x_linked": "X-linked: the gene is on the X chromosome. Males have one X, so one copy can be enough for them; "
                "females have two, and one copy more often makes a carrier.",
    "mixed": "ClinVar lists both a recessive and a dominant form for these conditions, so which pattern applies "
             "depends on the condition.",
    "gene_both": "This gene has dominant conditions, where one copy can be enough, and recessive ones, where two are "
                 "needed. ClinVar's names do not settle which kind this variant causes, so it stays marked as a risk.",
    "unknown": "ClinVar's names for these conditions do not say whether one copy can be enough (dominant) or two are "
               "needed (recessive).",
}


def inheritance_of(conditions: list[str]) -> str:
    """How a ClinVar finding's conditions are inherited, read from their own names ("Autosomal recessive
    OCA2-related disorders"): ``recessive``, ``dominant``, ``x_linked``, ``mixed`` when the names give both, else
    ``unknown``. The module carries no mode-of-inheritance field, but the names often say it, and printing "if the
    condition is recessive ... if it is dominant" under a condition called recessive withheld what the page already
    showed (Anton, 2026-12-22)."""
    text = " ".join(conditions).lower()
    if "x-linked" in text or "x linked" in text:
        return "x_linked"
    recessive, dominant = "recessive" in text, "dominant" in text
    if recessive and dominant:
        return "mixed"
    return "recessive" if recessive else "dominant" if dominant else "unknown"


def finding_inheritance(conditions: list[str], gene: Optional[str]) -> str:
    """How a finding is inherited, by its conditions' names and how its gene's diseases are inherited: a value of
    `inheritance_of`, or ``gene_both`` (`gene_inheritance.settle`)."""
    settled = gene_inheritance.settle(inheritance_of(conditions), conditions, gene)
    # One of its conditions may need one copy only, though the gene or the other names say recessive.
    return "gene_both" if settled == "recessive" and one_copy_can_cause(conditions, gene) else settled


def copies_meaning(inheritance: str, zygosity: str) -> str:
    """What this number of copies means for a condition inherited this way, in a few words."""
    two = zygosity == "hom"
    return {
        "recessive": "two copies, as the condition needs" if two else "one copy makes a carrier, two are needed",
        "dominant": "one copy can be enough" + (", and there are two" if two else ""),
        "x_linked": "on the X chromosome: one copy can be enough for a male, a female with one is usually a carrier",
        "unknown": "its name does not say whether one copy is enough",
    }[inheritance]


def inheritance_label(inheritance: str, zygosity: str, conditions: Optional[list[str]] = None, *,
                      single_x: bool = False) -> dict:
    """The label a ClinVar finding shows for its inheritance and copy count, with the plain explanation behind it
    (the label's tooltip). One definite statement where the names say the mode; where they do not, the label says so
    and names no adviser as a stand-in for the answer. ``per_condition`` says what the copies mean for each
    condition by its own name (Livia, 2026-12-24, of "Recessive and dominant forms listed, one copy": which form
    is which), so a finding whose conditions differ is never one mixed label. ``single_x``: the two letters may be a
    man's one copy (`x_pair`)."""
    two = zygosity == "hom"
    copies = ("two copies, or the only one with a single X" if single_x else "two copies") if two else "one copy"
    label = {
        "recessive": f"Recessive condition, {copies}" if two else "Carrier: recessive condition, one copy",
        "dominant": f"Dominant condition, {copies}: one is enough",
        "x_linked": f"X-linked condition, {copies}",
        "mixed": f"Recessive and dominant forms listed, {copies}",
        "gene_both": f"{copies[0].upper()}{copies[1:]}; one can be enough for some conditions of this gene",
        "unknown": f"{copies[0].upper()}{copies[1:]}; inheritance not stated by ClinVar",
    }[inheritance]
    per_condition = []
    for name in conditions or []:
        kind = inheritance_of([name])
        per_condition.append({"name": name, "kind": kind, "meaning": copies_meaning(kind, zygosity)})
    return {"label": label, "hint": _INHERITANCE_HINTS[inheritance], "kind": inheritance,
            "per_condition": per_condition, "tone": "carrier" if inheritance == "recessive" and not two else inheritance}


#: What a gene with two different one-copy findings for a recessive condition says, by what the file's phasing settles
#: (GitHub issue 55: each was labelled "Carrier", twice "not expected to have the condition", while on opposite copies
#: the two can cause it). ``{gene}`` and ``{others}`` are filled per row.
_TWO_VARIANT_WORDS = {
    "unknown": ("Two variants in this gene, one copy of each",
                "Your file has one copy each of two different variants in {gene} listed as causing a recessive "
                "condition (this one and {others}). If they sit on different copies of the gene, both copies are "
                "affected and the condition can appear; if both sit on the same copy, you are a carrier. This file "
                "does not say which; a clinical test can."),
    "each_copy": ("Two variants in this gene, one on each copy",
                  "Your file has two different variants in {gene} listed as causing a recessive condition (this one "
                  "and {others}), and it places them on different copies of the gene, so both copies are affected "
                  "and the condition can appear. A clinical test can confirm it."),
    "same_copy": ("Carrier: two variants on the same copy",
                  "Your file has two different variants in {gene} listed as causing a recessive condition (this one "
                  "and {others}), and it places both on the same copy of the gene, so the other copy is intact: "
                  "usually a carrier, as with one variant."),
}


def _variant_place(v: dict) -> str:
    """One variant's identity across modules: its position where the row has one, else its rsID, else its key."""
    if v.get("chrom") and v.get("start") is not None:
        return f"{v['chrom']}:{v['start']}"
    return v.get("rsid") or v.get("variant_key") or ""


def _alt_copy(v: dict) -> Optional[tuple]:
    """``(phase set, copy)`` carrying the variant when the caller phased it (``0|1``: copy 1), else None."""
    caller = v.get("caller") or {}
    gt = caller.get("gt") or ""
    sides = gt.split("|")
    if not caller.get("phased") or caller.get("phase_set") is None or len(sides) != 2:
        return None
    carrying = [i for i, side in enumerate(sides) if side not in ("0", ".")]
    return (caller["phase_set"], carrying[0]) if len(carrying) == 1 else None


def apply_two_variant_genes(rows: list[dict]) -> None:
    """Relabel each read one-copy finding for a recessive condition whose gene has another such finding (GitHub
    issue 55). Two of them in one gene are not two carrier results: on opposite copies they can cause the condition.
    The file settles it only when the caller phased every one in one phase set (``same_copy`` or ``each_copy``);
    otherwise the label says it is not known (``unknown``). One variant listed by several modules counts once
    (`_variant_place`). Changes each row's ``inheritance`` in place, adding ``two_variants``: the phase verdict and
    the other variants' names."""
    by_gene: dict[str, dict[str, list[dict]]] = {}
    for v in rows:
        if (v.get("restored") or not v.get("one_copy_pathogenic") or not v.get("gene")
                or (v.get("inheritance") or {}).get("kind") != "recessive"):
            continue
        by_gene.setdefault(v["gene"], {}).setdefault(_variant_place(v), []).append(v)
    for gene, places in by_gene.items():
        if len(places) < 2:
            continue
        copies = [_alt_copy(vs[0]) for vs in places.values()]
        phase = "unknown"
        if all(copies) and len({c[0] for c in copies}) == 1:
            phase = "same_copy" if len({c[1] for c in copies}) == 1 else "each_copy"
        names = {place: vs[0].get("rsid") or place for place, vs in places.items()}
        label, hint = _TWO_VARIANT_WORDS[phase]
        for place, vs in places.items():
            others = [name for p, name in names.items() if p != place]
            words = {"label": label, "hint": hint.format(gene=gene, others=" and ".join(others)),
                     "kind": "recessive" if phase == "same_copy" else "two_variants",
                     "two_variants": {"phase": phase, "others": others}}
            for v in vs:
                v["inheritance"] = {**v["inheritance"], **words, "tone": "carrier" if phase == "same_copy" else "two_variants"}
                v["carrier"] = phase == "same_copy"


def medical_sections_first(modules: list[dict]) -> list[dict]:
    """Clinical sections first, then those with a direction (risk or protective), then trait sections.

    RM14 item 1. A section whose matched rows carry a ClinVar significance comes first, and so does an
    empty ClinVar panel (`clinvar_panel_positions`), whose "none found" is itself a clinical statement.
    A module that marks no row protective or risky describes traits (personality, sleep), and its
    thousands of rows stood between the reader and the clinical panels. Stable: each group keeps the
    run's order.
    """
    def rank(m: dict) -> int:
        if any(v.get("clin_sig") for v in m.get("variants") or []) or m["summary"].get("clinvar_panel_positions"):
            return 0
        return 1 if m["summary"]["directional"] else 2

    return sorted(modules, key=rank)


def _phenotype_anchor(mod: dict) -> str:
    """A phenotype module's anchor: its own, else `module-<name>` (a module with no per-position section)."""
    return mod.get("anchor") or f"module-{mod['module_name']}"


def _glance_links(v: dict, module_name: str) -> dict:
    """Where an At a glance entry's names lead: its own row, the gene's page (Ensembl where the snapshot names the
    gene's id, else HGNC) and the rsID's dbSNP page (Anton and Livia, 2026-12-24)."""
    biology = v.get("biology") or {}
    gene_id = biology.get("gene_id") if biology.get("gene") == v.get("gene") else None
    return {"row": v.get("row_target"), "row_ref": (module_name, v.get("row_anchor")),
            # Why the letters themselves are doubtful, said beside the result as in its row (the model reviewer, 2026-12-30).
            "weak": (v.get("caller") or {}).get("weak") or [],
            "gene_url": ensembl_gene_url(gene_id) or hgnc_url(v.get("gene")), "rsid_url": dbsnp_url(v.get("rsid"))}


def _strong_entry(v: dict, module_name: str) -> dict:
    """A top-tier row as At a glance names it, read or inferred."""
    return {
        **_glance_links(v, module_name),
        "gene": v["gene"], "rsid": v["rsid"], "genotype_str": v["genotype_str"], "direction": v["direction"],
        # The conclusion's first sentence is the result in words; a module's `phenotype` may be only the
        # trait's name ("Lipoprotein(a) level"), so it is the fallback.
        "sentence": _first_sentence(v["conclusion"]) or v["phenotype"],
        "modules": [],
    }


def _all_assumed(gene: dict) -> bool:
    """Whether a gene-level result rests only on positions the file does not list, each read as the usual
    letters (restoration's gates)."""
    sites = gene.get("telling_sites") or gene.get("sites") or []
    return bool(sites) and all(s.get("evidence") == EVIDENCE_RESTORED for s in sites)


def build_opening_summary(
    longevity: Optional[dict],
    other_modules: list[dict],
    pgx_modules: list[dict],
    phenotype_modules: list[dict],
    coverage_notes: dict[str, dict],
    module_display_names: dict[str, str],
) -> dict:
    """The report's first screen (RM14 item 1): the few read, well-evidenced results, then every panel.

    Both readings of the public genomes' reports (2026-11-30) found the results that matter (a clotting
    variant, ClinVar carrier findings) deep in the file after thousands of trait rows. Results read from
    the VCF come first:

    * ``clinvar``: a (likely) pathogenic row, with its conditions and whether it is one copy;
    * ``strong``: a row in its module's top evidence tier (``tier:S``) whose effect has a direction;
    * ``drugs``: a drug with a read result at a 1A/1B guideline level;
    * ``phenotype_calls``: a gene-level result the phenotype caller called;
    * ``panels``: every module section, with its rows read and inferred and the positions it checked,
      so a panel with nothing to report is visibly a panel that ran.

    Results that rest only on positions the file does not list are shown too, apart and marked (Anton,
    2026-12-23: "Why do we exclude inferred results? We should just have to mark them so users know not to
    rely on it much"; the model reviewer the same day: the statin Overview said it left inferred results out,
    then showed a combined call resting on absent positions alone): ``inferred_strong`` (a top-tier row with a
    direction), ``inferred_calls`` (a gene-level result none of whose positions the file lists) and
    ``inferred_drugs`` (a guideline-level drug with inferred results only). A (likely) pathogenic row is never
    inferred (restoration's gate), so ``clinvar`` has no twin.

    A variant seen by several modules is named once, with each module listed.
    """
    sections: list[tuple[str, str, str, list[dict]]] = []
    if longevity:
        variants = [v for c in longevity["categories"].values() for v in c["variants"]]
        sections.append((
            longevity["module_name"],
            module_display_names.get(longevity["module_name"], "Longevity Variants"),
            "variants",
            variants,
        ))
    for mod in other_modules:
        sections.append((mod["module_name"], mod["display_name"], f"module-{mod['module_name']}", mod["variants"]))

    clinvar: dict[tuple[str, str], dict] = {}
    strong: dict[tuple[str, str], dict] = {}
    inferred_strong: dict[tuple[str, str], dict] = {}
    panels: list[dict] = []
    # The results that would call for a step, and the undecided ones that could (`action_steps`).
    steps: list[dict] = []
    open_steps: list[dict] = []
    for name, display, anchor, variants in sections:
        read = _called(variants)
        steps.extend(s for s in (position_step(v, name, display, anchor, _glance_links(v, name)) for v in read) if s)
        for v in read:
            key = (v["rsid"] or v["gene"], v["genotype_str"])
            if v["clin_sig"] in _PATHOGENIC_CLIN_SIG:
                entry = clinvar.setdefault(key, {
                    **_glance_links(v, name),
                    "gene": v["gene"], "rsid": v["rsid"], "genotype_str": v["genotype_str"],
                    "clin_sig_label": v["clin_sig_label"], "one_copy": v["one_copy_pathogenic"],
                    "zygosity": v["zygosity"], "conditions": _conditions(v), "modules": [],
                    "x_pair": bool(v.get("x_pair")),
                    "inheritance": inheritance_label(finding_inheritance(_conditions(v), v["gene"]), v["zygosity"], _conditions(v),
                                                     single_x=bool(v.get("x_pair"))),
                    "review": None, "in_clinvar": False,
                })
                pair = {k: v["inheritance"][k] for k in ("label", "hint", "kind", "tone", "two_variants")
                        if (v.get("inheritance") or {}).get("two_variants")
                        or ((v.get("susceptibility") or v.get("other_sex")) and k != "two_variants")}
                entry["inheritance"].update(pair)
                entry["modules"].append({"name": name, "display_name": display, "anchor": anchor})
                # ClinVar is named only for a row its module marks as in ClinVar: from format 0.13 the
                # pathogenic flag and `clin_sig` mirror whichever source made the call (RM640, RM641; #50).
                entry["in_clinvar"] = entry["in_clinvar"] or bool(v.get("clinvar"))
                # The best-reviewed record any module carries for it (modules built without the
                # assertion pass have none).
                review = v.get("clinvar_review")
                if review and (entry["review"] is None or review["stars"] > entry["review"]["stars"]):
                    entry["review"] = review
            elif v["tier"] == "S" and v["direction"] in ("risk", "protective") and not v.get("other_sex"):
                entry = strong.setdefault(key, _strong_entry(v, name))
                entry["modules"].append({"name": name, "display_name": display, "anchor": anchor})
        for v in variants:
            if v.get("restored") and v["tier"] == "S" and v["direction"] in ("risk", "protective") and not v.get("other_sex"):
                entry = inferred_strong.setdefault((v["rsid"] or v["gene"], v["genotype_str"]), _strong_entry(v, name))
                entry["modules"].append({"name": name, "display_name": display, "anchor": anchor})
        note = coverage_notes.get(name) or {}
        panels.append({
            "display_name": display, "anchor": anchor,
            "read": len(read), "inferred": len(variants) - len(read),
            "sites": note.get("sites"), "sites_read": note.get("read"),
            "unit": "results",
        })

    drugs: list[dict] = []
    inferred_drugs: list[dict] = []
    for mod in pgx_modules:
        anchor = f"module-{mod['module_name']}"
        for number, d in enumerate(mod["drugs"], 1):
            levels = {(v["evidence_level"] or "").upper() for v in _called(d["variants"])}
            every = {(v["evidence_level"] or "").upper() for v in d["variants"]}
            for found, into in ((levels, drugs), (set() if levels & _GUIDELINE_LEVELS else every, inferred_drugs)):
                if found & _GUIDELINE_LEVELS:
                    # `drug_anchor` is the drug's own block in a single report; a comparison's one table has
                    # none, and searches it for the drug instead (`compare_report`).
                    into.append({"answer": glance_words(d.get("answers") or []), "drug": d["drug"], "genes": d["genes"], "evidence": min(found & _GUIDELINE_LEVELS),
                                 "gene_links": [{"gene": g, "url": hgnc_url(g)} for g in d["genes"]],
                                 "display_name": mod["display_name"], "anchor": anchor,
                                 "drug_anchor": f"drug-{mod['module_name']}-{number}"})
        steps.extend(place_steps(mod.get("answers") or [], mod["module_name"], mod["display_name"], anchor, _GUIDELINE_LEVELS))
        note = coverage_notes.get(mod["module_name"]) or {}
        panels.append({
            "display_name": mod["display_name"], "anchor": anchor,
            "read": mod["summary"]["positions_read"], "inferred": mod["summary"]["positions_inferred"],
            "sites": note.get("sites"), "sites_read": note.get("read"),
            "unit": "positions",
        })

    for mod in phenotype_modules:
        # Its positions are the ones its results combine (`phenotype_members`), each read, assumed or
        # missing (RM14 item 6): an empty panel otherwise read as "nothing found" with no denominator.
        members = mod.get("members") or []
        called = [g for g in mod["genes"] if g["status"] == "called"]
        assumed = sum(1 for g in called if _all_assumed(g))
        panels.append({
            "display_name": mod.get("panel_name") or mod["display_name"], "anchor": _phenotype_anchor(mod),
            # A result none of whose positions the file lists is counted as inferred, as At a glance heads it.
            "read": len(called) - assumed, "inferred": assumed if assumed else None,
            "sites": len(members) or None,
            "sites_read": sum(1 for m in members if m.get("evidence") == EVIDENCE_CALLED) if members else None,
            "unit": "results",
        })

    def _call(mod: dict, g: dict) -> dict:
        plain = g.get("plain")
        return {"gene": g["gene"], "headline": f"{plain} ({g['phenotype']})" if plain else g["phenotype"], "display_name": mod["display_name"],
                "anchor": _phenotype_anchor(mod),
                # A label such as "APOE ε2/ε4" is a code to a lay reader; the result's first sentence says it.
                # The module's table-cell register first, where it authors one (`conclusion_concise`).
                "sentence": "" if plain else g.get("concise") or next((t for t in (_first_sentence(c) for c in g.get("called_conclusions") or [])
                                                      if t and t != g["phenotype"]), ""),
                **positions_assumed(g),
                # None of its positions is listed in the file: on a whole-genome file they are read as the usual
                # letters (restoration's gates), and the result stands with that said (Anton, 2026-12-22: "it is
                # full-genome sequencing and the stuff is known"; D-entry in docs/DECISIONS.md). It was hidden as
                # "function unknown" from 2026-12-19.
                "all_assumed": _all_assumed(g),
                # Read from a genotyping chip: said beside the result here too (`from_chip`).
                "from_chip": bool(g.get("from_chip"))}

    # Every gene the file could not decide is said, so the summary never falls back to "no drug with a prescribing
    # guideline" over an undecided pharmacogene (the model reviewer, statin 0.2.0/0.2.1, 2026-12-19).
    phenotype_calls, inferred_calls, phenotype_undecided, phenotype_unapplied = [], [], [], []
    for mod in phenotype_modules:
        for g in mod["genes"]:
            if g["status"] == "called" and g["phenotype"]:
                entry = _call(mod, g)
                (inferred_calls if entry["all_assumed"] else phenotype_calls).append(entry)
                steps.extend([] if entry["all_assumed"] else medicine_steps(
                    g, mod["module_name"], mod["display_name"], entry["anchor"], entry["headline"], bool(entry["assumed"])))
            elif g["status"] == "not_assessable" and g.get("definition_unread"):
                # Not the file's doing: the module's own definition of the gene could not be applied (an open
                # position that could not be placed). Said apart, never under "Not decided from your file".
                phenotype_unapplied.append({"gene": g["gene"], "display_name": mod["display_name"],
                                            "anchor": _phenotype_anchor(mod), "reasons": list(g["definition_unread"])})
            elif g["status"] in ("ambiguous", "not_assessable", "unknown"):
                phenotype_undecided.append({"gene": g["gene"], "display_name": mod["display_name"],
                                            "anchor": _phenotype_anchor(mod), "status": g["status"],
                                            "in_common": g.get("in_common") or "",
                                            "positions": len(g.get("sites") or [])})
                undecided = open_step(g, mod["module_name"], mod["display_name"], _phenotype_anchor(mod))
                open_steps.extend([undecided] if undecided else [])

    return {
        "steps": steps,
        "open_steps": open_steps,
        "test_limits": medicine_test_limits(phenotype_modules),
        "clinvar": list(clinvar.values()),
        "strong": list(strong.values()),
        "drugs": sorted(drugs, key=lambda d: (d["evidence"], d["drug"])),
        "phenotype_calls": phenotype_calls,
        "phenotype_undecided": phenotype_undecided,
        "phenotype_unapplied": phenotype_unapplied,
        "inferred_strong": list(inferred_strong.values()),
        "inferred_calls": inferred_calls,
        "inferred_drugs": sorted(inferred_drugs, key=lambda d: (d["evidence"], d["drug"])),
        "panels": panels,
    }


_LINE_INDENT = re.compile(r"\n[ \t]+")
_BLANK_LINES = re.compile(r"\n{2,}")


def strip_indentation(html: str) -> str:
    """The rendered report without the template's indentation and blank lines (RM14 item 10: a third of
    a 25 MB report). A line break stays wherever whitespace was, so every whitespace-separated token is
    unchanged. Safe because the report has no `<pre>`, `<textarea>` or multi-line JS string literal; a
    template that adds one must render it outside this."""
    return _BLANK_LINES.sub("\n", _LINE_INDENT.sub("\n", html))


_PRS_CURATION_TEXT: dict[str, str] = {
    "in_review": "Being curated: read the percentile at face value",
    "no_direction": "Not curated: read the percentile at face value",
}


def module_pgs_scores(sample_dir: Path, module: str, info: Optional[ModuleInfo],
                      superpopulation: Optional[str]) -> list[dict]:
    """A module section's polygenic-score rows from its own `pgs.parquet` (`module_prs`); [] when it declares
    none. Shown in the module's section, apart from its per-variant rows (RM16; Anton, 2026-12-16)."""
    if info is None or info.pgs_url is None:
        return []
    lf = _scan_optional_module_table(module, ModuleTable.PGS, info)
    return module_prs_for_report(sample_dir, module, lf.collect() if lf is not None else None, superpopulation)


def module_trait_positions(module: str, info: Optional[ModuleInfo]) -> dict[str, int]:
    """How many positions of the module's lead table state each trait id. The module's own table, never one
    person's matched rows, so a comparison files a score under the same module for everyone."""
    if info is None:
        return {}
    lf = scan_module_table(module, ModuleTable.LEAD, module_info=info)
    names = lf.collect_schema().names()
    key = next((c for c in ("variant_key", "rsid") if c in names), None)
    if key is None or "trait_efo_id" not in names:
        return {}
    counts: dict[str, int] = {}
    for row in lf.select(key, "trait_efo_id").unique().collect().iter_rows(named=True):
        for trait in _row_trait_ids(row):
            counts[trait] = counts.get(trait, 0) + 1
    return counts


def place_requested_scores(sections: list[dict], module_infos: dict[str, ModuleInfo], views: list[dict]) -> set[str]:
    """Put each requested score into the section of the module about its trait, in place, and return the ids placed.

    A score apart from the module on its trait is not found: Anton looked for the intelligence scores in the
    cognitive module's tab, and they stood in one of their own (2026-12-25). The module is the one with the most
    positions on a trait id the score has; a score no module covers keeps the polygenic scores section, and one the
    module declares itself stays the module's.
    """
    if not views:
        return set()
    covers = [(s, module_trait_positions(s["module_name"], module_infos.get(s["module_name"]))) for s in sections]
    placed: set[str] = set()
    for view in views:
        ranked = [(sum(counts.get(t, 0) for t in view["trait_efo_ids"]), s) for s, counts in covers]
        best = max(ranked, key=lambda r: r[0], default=(0, None))
        if not best[0]:
            continue
        section = best[1]
        placed.add(view["pgs_id"])
        if all(v["pgs_id"] != view["pgs_id"] for v in section["pgs_scores"]):
            section["pgs_scores"].append(view)
            link_scores_to_sections(section["module_name"], section.get("groups"), [view])
    return placed


def _row_trait_ids(row: dict) -> set[str]:
    value = row.get("trait_efo_id") or []
    return {t.strip() for t in (re.split(r"[;,|\s]+", value) if isinstance(value, str) else value) if t and t.strip()}


def link_scores_to_sections(module_name: str, groups: Optional[list[dict]], scores: list[dict]) -> None:
    """Join each polygenic score a module declares to the trait section it is about, in place (the module seat's
    review of the lipid page, 2026-12-25: the scores stood in one block no section pointed to, titled "HDL
    cholesterol" where the section says "Good cholesterol").

    A section is a score's own when every trait its rows state is one the score declares, and no other section is:
    a mixed section ("More spots for cholesterol and blood fats") is about several traits, so it is never the one.
    The score takes the section's name (``section_title``) and a link to it; the section lists its scores under
    ``scores``. A score without one such section keeps the catalogue's name.
    """
    about = [(g, {t for v in g["variants"] for t in _row_trait_ids(v)}) for g in groups or []]
    for score in scores:
        declared = set(score.get("trait_efo_ids") or [])
        own = [g for g, traits in about if traits and traits <= declared]
        if len(own) != 1:
            continue
        group = own[0]
        score["section_title"] = group["title"]
        score["section_anchor"] = f"module-{module_name}-{anchor_slug(group['title'])}"
        if all(s["pgs_id"] != score["pgs_id"] for s in group.setdefault("scores", [])):
            group["scores"].append({"pgs_id": score["pgs_id"], "anchor": f"module-{module_name}-pgs-{score['pgs_id']}"})


def load_prs_results(sample_dir: Path) -> list[dict]:
    """The sample's checkpointed PRS rows (`prs_results.json`), or [] when none were computed.

    Written by the web UI's PRS tab; a report renders whatever was computed before it was generated.
    A file that is not a list of rows is treated as absent and logged, never half-read. **A chip sample's rows
    pass `module_prs.chip_rows`**: the tab's rows carry just-prs's percentile whatever share of the score the
    chip tested, and rows saved before the tab applied the rule are covered here.
    """
    path = sample_dir / PRS_CHECKPOINT_FILENAME
    if not path.is_file():
        return []
    rows = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        log_message(message_type="prs_checkpoint_unreadable", path=str(path))
        return []
    return chip_rows(sample_dir, readable_rows(rows))


def merge_prs_rows(checkpoint: list[dict], requested: list[dict]) -> list[dict]:
    """The web UI's checkpointed rows, then the run's requested ones; a requested score replaces the
    checkpoint's row for the same id, since it was scored for this report."""
    by_id = {str(r.get("pgs_id") or "").strip().upper(): r for r in checkpoint}
    by_id.update({r["pgs_id"]: r for r in requested})
    return [r for k, r in by_id.items() if k]


def _count_text(matched: object, total: object) -> str:
    if isinstance(matched, int) and isinstance(total, int) and total:
        return f"{matched:,} of {total:,}"
    return ""


def build_prs_section(rows: list[dict]) -> list[dict]:
    """PRS results grouped by trait, each trait its own table, apart from the per-variant tables (RM16).

    What a higher score means is just-prs's curation, shown only when the score's curation is
    resolved; otherwise the row says it is in review or not curated, never a direction worked out
    here (CLAUDE.md, "Curated score directions come from just-prs").
    """
    by_trait: dict[str, list[dict]] = {}
    for row in rows:
        pgs_id = str(row.get("pgs_id") or "").strip()
        if not pgs_id:
            continue
        trait = str(row.get("trait") or row.get("trait_reported") or "Other").strip() or "Other"
        status = str(row.get("curation_status") or "")
        means = str(row.get("higher_percentile_means") or "").strip()
        by_trait.setdefault(trait, []).append({
            "pgs_id": pgs_id,
            "percentile": str(row.get("percentile") or "").strip(),
            "panel": str(row.get("reference_panel_ancestry") or row.get("selected_ancestry") or "").strip(),
            "reliable": row.get("percentile_reliable"),
            "caveat": str(row.get("percentile_caveat") or "").strip(),
            "matched": _count_text(row.get("variants_matched"), row.get("variants_total")),
            "higher_means": score_meaning(means) if status == "resolved" and means else _PRS_CURATION_TEXT.get(
                status, "Not curated: read the percentile at face value"
            ),
            "curated": status == "resolved" and bool(means),
        })
    return [
        {"trait": trait, "scores": sorted(scores, key=lambda s: s["pgs_id"])}
        for trait, scores in sorted(by_trait.items(), key=lambda item: item[0].lower())
    ]


def _registry_id(name: str, info: Optional[ModuleInfo]) -> Optional[str]:
    """`namespace/name@version` where the module's manifest names a namespace; None otherwise."""
    if info is None or not info.manifest_namespace:
        return None
    return f"{info.manifest_namespace}/{name}@{info.manifest_version}" if info.manifest_version else f"{info.manifest_namespace}/{name}"


def with_run_sources(module_infos: dict[str, ModuleInfo], manifest: Optional[AnnotationManifest]) -> dict[str, ModuleInfo]:
    """Discovery's modules, plus each module of this run that discovery no longer knows, read from the local
    source the run recorded (`ModuleOutputMapping.source_url`).

    Without it, a run made against a review folder or a since-removed install renders its rows with no studies,
    README or heritability: Longevity Map 3.0.1 from a review folder showed "No study of these results gives a
    population" beside 690 studies coded EUR (Anton, 2026-12-21, in the comparison report). Discovery's own entry
    always wins; a remote or missing source is left alone.
    """
    merged = dict(module_infos)
    for out in (manifest.modules if manifest else []):
        if out.module in merged or not out.source_url or not is_local_module_url(out.source_url):
            continue
        if not Path(out.source_url).is_dir():
            continue
        found = discover_modules_from_source(Source(url=out.source_url)).get(out.module)
        if found is not None:
            log_message(message_type="report_module_from_run_source", module=out.module, source_url=out.source_url)
            merged[out.module] = found
    return merged


def build_report_context(
    modules_dir: Path,
    module_names: Optional[list[str]] = None,
    user_name: str = "",
    sample_name: str = "",
    pgs_ids: Optional[list[str]] = None,
    sex: str = "",
    saved_scores: bool = False,
) -> dict:
    """Everything one sample's report shows, before rendering: ``context`` (the template's variables) and what its run
    manifest is built from (``module_provenance``, ``registry_ids``, ``sections``, ``ancestry_record``).

    `generate_longevity_report` renders it; `compare_report` merges several samples' (RM20). Reads all available
    module parquet files from the modules directory; ``module_names`` limits them, ``pgs_ids`` are PGS Catalog scores
    the run asked for, scored for the sample beside the web UI's; ``saved_scores`` adds those an earlier run of this
    sample asked for, as saved (`saved_requested_rows`; a comparison wants them). ``sex`` settles rows that matter in one sex only
    (`apply_sample_sex`).
    """
    with start_action(action_type="build_report_context", modules_dir=str(modules_dir)):
        # Discover module infos
        manifest = _read_annotation_manifest(modules_dir)
        module_infos = with_run_sources(discover_hf_modules(), manifest)
        module_outputs = {m.module: m for m in manifest.modules} if manifest else {}
        module_infos = {name: info_for_results(info, module_outputs.get(name)) for name, info in module_infos.items()}
        module_exclusions = build_module_exclusions(manifest)
        lead_tables = {name: m.lead_table for name, m in module_outputs.items()}

        # Phenotype modules are a separate engine path with no weights parquet, so they never enter
        # `available_modules` (the variant loop below is untouched by them). Build their section here so
        # their names can reach `reported_modules` too — a single-module APOE run must take APOE's own
        # report title and filename stem, not the generic multi-module heading.
        phenotype_modules = build_phenotype_report_data(manifest, modules_dir, module_infos)
        phenotype_names = [entry["module_name"] for entry in phenotype_modules]
        # Prediction models (RM24) are a third path with their own parquet and section.
        model_modules = build_model_report_data(manifest, modules_dir, module_infos)
        model_names = [entry["module_name"] for entry in model_modules]

        # Find available parquet files
        available_modules: list[str] = []
        if module_names:
            for name in module_names:
                parquet_path = modules_dir / f"{name}_weights.parquet"
                # When a manifest exists it is the authority for *this run*. A parquet left by an
                # earlier run must not override a current skipped/failed outcome and leak stale rows
                # into the report.
                produced_this_run = manifest is None or name in module_outputs
                if produced_this_run and parquet_path.exists():
                    available_modules.append(name)
        elif manifest is not None:
            available_modules = [
                name
                for name in module_outputs
                if (modules_dir / f"{name}_weights.parquet").exists()
            ]
        else:
            for parquet_file in sorted(modules_dir.glob("*_weights.parquet")):
                mod_name = parquet_file.stem.replace("_weights", "")
                available_modules.append(mod_name)

        # A module the run could not read is still a module this report is about: it gets a row in
        # "Modules not read", and a single-module run that was skipped must not fall back to the
        # generic multi-module heading as though nothing had been selected.
        reported_modules = list(available_modules)
        for name in phenotype_names + model_names:
            if name not in reported_modules:
                reported_modules.append(name)
        for excluded in module_exclusions:
            if excluded["name"] not in reported_modules:
                reported_modules.append(excluded["name"])

        # Build report data for each module
        longevity_data: Optional[dict] = None
        other_modules_data: list[dict] = []
        pgx_modules_data: list[dict] = []

        for mod_name in available_modules:
            parquet_path = modules_dir / f"{mod_name}_weights.parquet"
            info = module_infos.get(mod_name)
            lead_table = lead_tables.get(mod_name) or (
                info.lead_table if info is not None else "weights"
            )
            # The module's own title first, as the page heading takes it (`module_display`): "Bones Joints Pain"
            # stood as the section's heading under the page's "Bones, joints and pain" (the module seat, 2026-12-23).
            display_name = module_display(mod_name, info)[0]

            # Route on the lead table, not the module name. A hardcoded `== "longevitymap"` meant
            # the next 0.4 family needed another branch; the engine now records `lead_table` on
            # every module it annotated, so this is a data change instead.
            if lead_table == "pharm_variants":
                mod_data = build_pharmacogenomics_report_data(parquet_path, mod_name, info)
                mod_data["display_name"] = display_name
                pgx_modules_data.append(mod_data)
            elif mod_name == "longevitymap" and uses_longevity_pathways(mod_name, info):
                longevity_data = build_longevity_report_data(parquet_path, mod_name, info)
            else:
                mod_data = build_module_report_data(parquet_path, mod_name, info, sex)
                mod_data["display_name"] = display_name
                # The curator's reader-facing scope ("a research preview"), shown under the section's heading.
                mod_data["description"] = module_display(mod_name, info)[1]
                other_modules_data.append(mod_data)

        for section in ([longevity_data] if longevity_data else []) + other_modules_data + pgx_modules_data:
            info = module_infos.get(section["module_name"])
            if info is not None and info.texts_withheld:
                for v in section_rows(section):
                    v["texts_withheld"] = True
        other_modules_data = medical_sections_first(other_modules_data)
        for section in ([longevity_data] if longevity_data else []) + other_modules_data + pgx_modules_data:
            section["icon"] = section_icon(section["module_name"], module_infos.get(section["module_name"]))
        # Two one-copy findings in one recessive gene, across every section of this person (issue 55).
        apply_two_variant_genes(
            [v for c in (longevity_data or {}).get("categories", {}).values() for v in c["variants"]]
            + [v for mod in other_modules_data for v in mod["variants"]]
        )
        # Two such variants in one gene can be the condition itself: those rows are higher risk again.
        for mod in other_modules_data:
            if any((v.get("inheritance") or {}).get("two_variants") for v in mod["variants"]):
                mod["risk_rows"] = apply_risk_order(mod["variants"], mod["summary"]["directional"], mod["module_name"])
                mod["summary"]["total_negative"] = sum(1 for v in _called(mod["variants"]) if _reader_sign(v) < 0)

        # The sample's inferred ancestry, once per normalized file (Anton, 2026-12-14: "why did you not
        # highlight correspondence with it in reports?"). Each section counts its read rows by whether their
        # studies include it; a row says so beside its population.
        #
        # A sample of another species gets none of the three steps below (`species_report_notes`): the
        # ancestry panels, the Ensembl snapshot and the PGS Catalog are human, and each would answer for a
        # dog's file with a human answer. The species is the run's own, from its manifest.
        other_species = species_report_notes(manifest.species if manifest else None)
        off = other_species.get("notes", {})
        # "Converting between assemblies is not available" stood on the page of dogs whose files had been converted.
        facet_path = modules_dir.parent / VCF_FACET_NAME
        if other_species and facet_path.exists() and json.loads(facet_path.read_text(encoding="utf-8")).get("lifted_from"):
            off.pop("liftover", None)
        # Common changes listed only as susceptibilities, before anything is counted or listed from the rows.
        if "ensembl" not in off:
            marked = {id(v) for v in apply_common_susceptibilities([v for mod in other_modules_data for v in mod["variants"]])}
            for mod in other_modules_data:
                if any(id(v) in marked for v in mod["variants"]):
                    mod["risk_rows"] = apply_risk_order(mod["variants"], mod["summary"]["directional"], mod["module_name"])
                    mod["summary"]["total_negative"] = sum(1 for v in _called(mod["variants"]) if _reader_sign(v) < 0)
        ancestry_record = None if "ancestry" in off else sample_ancestry(modules_dir.parent)
        superpopulation = usable_superpopulation(ancestry_record)
        expression_rows = 0
        sections = ([longevity_data] if longevity_data else []) + other_modules_data
        rows_of = [section["variants"] if "variants" in section else [
            v for c in section["categories"].values() for v in c["variants"]] for section in sections]
        if "ensembl" not in off:
            # One pass over the snapshot for the whole report: read a section at a time, 24 sections read it 24 times.
            read_ahead([v for rows in rows_of for v in rows])
        for section, rows in zip(sections, rows_of):
            counts = apply_ancestry_match(rows, superpopulation)
            # No counts where ancestry was not asked: "could not be inferred" would be said of a step not run.
            section["summary"]["ancestry_counts"] = None if "ancestry" in off else counts
            if "ancestry" in off:
                # Nor a mark on a row: "? ancestry match unknown" stood beside a dog's result, an answer to a
                # question nobody asked of it (the preview dog module on a real carrier, 2026-12-24).
                for row in rows:
                    row["ancestry_match"] = None
            # What kind of variant each row is, from the local Ensembl snapshot (RM19; Anton, 2026-12-14).
            if "ensembl" not in off:
                apply_variant_biology(rows)
                # Whether a nearby gene's activity goes with it, as GTEx measured (RM19).
                expression_rows += apply_variant_expression(rows)
            # The polygenic scores the module declares, scored for this sample (RM16; Anton, 2026-12-16).
            section["pgs_scores"] = [] if "prs" in off else module_pgs_scores(
                modules_dir.parent, section["module_name"], module_infos.get(section["module_name"]), superpopulation)
            link_scores_to_sections(section["module_name"], section.get("groups"), section["pgs_scores"])
        requested = [] if "prs" in off else requested_prs_rows(modules_dir.parent, pgs_ids or [], superpopulation)
        if saved_scores and "prs" not in off:
            asked = {r["pgs_id"] for r in requested}
            requested += [r for r in saved_requested_rows(modules_dir.parent, superpopulation) if r["pgs_id"] not in asked]
        placed_scores = place_requested_scores(
            ([longevity_data] if longevity_data else []) + other_modules_data, module_infos,
            requested_score_views(requested, score_trait_ids([r["pgs_id"] for r in requested]), superpopulation))

        # Phenotype modules are named in the provenance table too, so a saved report ties a phenotype
        # call to the module bytes behind it exactly as a variant module.
        credits = build_report_credits(available_modules, module_infos)
        module_provenance = build_module_provenance(
            list(dict.fromkeys(available_modules + phenotype_names + model_names)),
            module_outputs, module_infos
        )
        for entry in model_modules:
            for model in entry["models"]:
                model["ancestry_note"] = model_ancestry_note(model["training_ancestry"], superpopulation)


        origin = file_origin(modules_dir.parent)
        if origin["imputed"]:
            mark_imputed(([longevity_data] if longevity_data else []) + other_modules_data + pgx_modules_data,
                         phenotype_modules, model_modules)

        report_title = report_title_for_modules(reported_modules)
        report_description = report_description_for_modules(reported_modules)
        if len(reported_modules) == 1:
            # The page header says what the module's section says: its own manifest's title and description first
            # ("Annotation module: gut_liver_teeth" headed a module describing itself; the model reviewer, 2026-12-18).
            own_title, own_description = module_display(reported_modules[0], module_infos.get(reported_modules[0]))
            report_title = own_title or report_title
            report_description = own_description or report_description
        # A single phenotype module names itself from its own manifest when modules.yaml does not
        # know it (module_display), and the page header should say the same as the section would.
        if len(reported_modules) == 1 and len(phenotype_modules) == 1:
            report_title = phenotype_modules[0]["display_name"]
            report_description = phenotype_modules[0]["description"] or report_description

        coverage_notes = module_coverage_notes(module_provenance)
        if other_species:
            say_unlisted_places(coverage_notes, modules_dir, other_species)
        unknown_build = not other_species and build_unknown(modules_dir.parent / VCF_FACET_NAME)
        if unknown_build:
            say_build_unknown(coverage_notes)
        opening_summary = build_opening_summary(
            longevity_data, other_modules_data, pgx_modules_data, phenotype_modules, coverage_notes,
            MODULE_DISPLAY_NAMES,
        )
        # Issue 57: such a file's listed positions are still read as GRCh38, and a GRCh37 file read so showed dozens
        # of disease-causing variants the person does not have; the report opens on that warning.
        opening_summary["build_unknown"] = unknown_build

        context = dict(
            report_title=report_title,
            report_description=report_description,
            preview_row_limit=TABLE_PREVIEW_ROWS,
            user_name=user_name,
            sample_name=sample_name,
            longevity=longevity_data,
            other_modules=other_modules_data,
            pgx_modules=pgx_modules_data,
            phenotype_modules=phenotype_modules,
            model_modules=model_modules,
            credits=credits,
            module_provenance=module_provenance,
            files_mismatch=files_mismatch_warnings(module_provenance),
            texts_moved=texts_of_another_build(module_provenance),
            coverage_notes=coverage_notes,
            opening_summary=opening_summary,
            confirm_first=group_steps([{"label": "", "s": opening_summary}]),
            module_exclusions=module_exclusions,
            sample_ancestry=ancestry_record,
            sample_superpopulation=superpopulation,
            sample_ancestry_words=ancestry_text(superpopulation) if superpopulation else "",
            module_display_names=MODULE_DISPLAY_NAMES,
            # The sample's directory holds `modules/` and the PRS checkpoint side by side.
            # A score standing in a module's section is not shown a second time.
            prs_traits=build_prs_section([] if "prs" in off else [
                r for r in merge_prs_rows(load_prs_results(modules_dir.parent), requested)
                if str(r.get("pgs_id") or "").strip().upper() not in placed_scores]),
            # Empty for a human sample; else the species in words and what the report leaves out for it.
            other_species=other_species,
            # Empty unless the sample's file is a genotyping-chip export: then nothing is inferred, and the
            # report says what a chip reads and what it does not.
            chip_file=chip_file_notes(modules_dir.parent),
            # An imputed file and a gVCF: what each holds beside measured differences.
            file_origin=origin,
            # Some row says what GTEx measured: its terms ask for a notice, in *How to read this report*.
            expression_shown=expression_rows > 0,
            # The run's species as its manifest states it (None when unstated), for a comparison's ancestry view.
            run_species=manifest.species if manifest else None,
            # The ancestry models' stored answers, as the new UI's Ancestry tab shows them (Anton, 2026-12-24).
            ancestry_models=[] if "ancestry" in off else ancestry_models_view(
                [(sample_name or "This sample", modules_dir.parent, manifest.species if manifest else None)]),
        )
        if other_species:
            _ask_about_animal(context, AnimalGenome(
                label=other_species["label"], common_name=other_species["common_name"],
                reference_genome=(manifest.reference_genome if manifest else None) or ""))

        return {
            "context": context,
            "module_provenance": module_provenance,
            "registry_ids": {name: _registry_id(name, module_infos.get(name)) for name in reported_modules},
            "module_infos": {name: module_infos[name] for name in reported_modules if name in module_infos},
            "sections": ([longevity_data] if longevity_data else []) + other_modules_data + pgx_modules_data,
            "model_sections": model_modules,
            "ancestry_record": ancestry_record,
            "confirm_first": step_records(context["confirm_first"]),
            "other_species": other_species,
            "reference_genome": manifest.reference_genome if manifest else None,
        }


_FEWER_MEANING = re.compile(r"^A higher score (?:means|went with) (?:an? )?(?:less|lower|fewer|reduced|smaller)\b", re.IGNORECASE)


def score_summaries(scores_each: list[list[dict]], labels: list[str]) -> list[dict]:
    """For each trait with two or more scores, one line per person across them: the lowest and highest percentile,
    and each score's place on the 0 to 100 line. No middle figure: beside weak scores it read as the answer, and the
    block as a ranking by intelligence (the review of cognitive_intelligence 3.0.2, 2026-12-25). ``strong`` counts the
    scores just-prs rates High in someone's file, so the block can say that the others are weak evidence.

    Anton opened the first of five intelligence charts and took it for the answer ("I am confused why figures change
    so much from previous results where Livia was the smartest", 2026-12-25). Only scores whose direction is curated
    are read together, those where a higher score means less of the trait apart from the rest; the others are counted
    in ``left_out``. People keep the page's order: this ranks nobody."""
    traits: dict[tuple[str, bool], dict] = {}
    left_out: dict[str, set[str]] = {}
    for slot, rows in enumerate(scores_each):
        for row in rows:
            title = str(row.get("section_title") or row.get("trait") or "").strip()
            if not title:
                continue
            if not row.get("curated"):
                left_out.setdefault(title.casefold(), set()).add(row["pgs_id"])
                continue
            fewer = bool(_FEWER_MEANING.match(str(row.get("higher_means") or "")))
            trait = traits.setdefault((title.casefold(), fewer), {"title": title, "fewer": fewer, "ids": [], "strong": set(),
                                                                "each": [[] for _ in labels]})
            if row["pgs_id"] not in trait["ids"]:
                trait["ids"].append(row["pgs_id"])
            if str((row.get("scored") or {}).get("quality_label") or "").strip().casefold() == "high":
                trait["strong"].add(row["pgs_id"])
            percentile = (row.get("scored") or {}).get("percentile")
            if row.get("status") == "assessed" and percentile not in (None, ""):
                trait["each"][slot].append({"pgs_id": row["pgs_id"], "percentile": float(percentile)})
    summaries = []
    for (key, _), trait in traits.items():
        if max(len(points) for points in trait["each"]) < 2:
            continue
        people = []
        for label, points in zip(labels, trait["each"]):
            values = sorted(p["percentile"] for p in points)
            people.append({"label": label, "points": sorted(points, key=lambda p: p["percentile"]), "count": len(values),
                           "low": round(values[0]) if values else None, "high": round(values[-1]) if values else None})
        summaries.append({"title": trait["title"], "fewer": trait["fewer"], "count": len(trait["ids"]), "people": people,
                          "strong": len(trait["strong"]),
                          "left_out": len(left_out.get(key, ()))})
    return summaries


def draw_score_charts(sections: list[dict]) -> bool:
    """Give each assessed score of one person's module sections its distribution chart, in place (``chart``); whether any
    was drawn. A comparison draws its own, everyone in one chart (`compare_report.merge_module`)."""
    shown = [s for section in sections for s in section.get("pgs_scores") or []
             if s.get("status") == "assessed" and s.get("scored")]
    charts = score_charts({"You": [s["scored"] for s in shown]}) if shown else {}
    for score in shown:
        score["chart"] = charts.get(score["pgs_id"])
    return bool(charts)


def generate_longevity_report(
    modules_dir: Path,
    output_path: Path,
    module_names: Optional[list[str]] = None,
    user_name: str = "",
    sample_name: str = "",
    pgs_ids: Optional[list[str]] = None,
    birth_date: str = "",
    sex: str = "",
) -> Path:
    """Generate a sample's HTML report from its annotated parquet files (`build_report_context`), with its run
    manifest beside it. ``birth_date`` (ISO, "" when not given) draws the person's age in *Ages and risks*, where
    ``sex`` ("male", "female", "" unknown) leaves out what is counted in the other sex alone, and settles the rows a
    module marks for one sex (`apply_sample_sex`). Returns the report's path."""
    with start_action(action_type="generate_longevity_report", modules_dir=str(modules_dir)):
        built = build_report_context(modules_dir, module_names, user_name, sample_name, pgs_ids, sex)
        environment = report_environment(human_links=not built["other_species"])
        built["context"]["has_score_charts"] = draw_score_charts(built["sections"])
        for section in built["sections"]:
            section["score_summaries"] = score_summaries([section.get("pgs_scores") or []], ["You"])
        if not built["other_species"]:
            built["context"]["ages"] = ages_view([(sample_name, built["context"]["other_modules"], birth_date)], date.today(), sexes=[sex])
        html = environment.get_template("longevity_report.html.j2").render(**built["context"])
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(strip_indentation(html), encoding="utf-8")
        write_run_manifest(
            build_run_manifest(
                report_path=output_path,
                sample_name=sample_name,
                module_provenance=built["module_provenance"],
                registry_ids=built["registry_ids"],
                sections=built["sections"],
                sample_ancestry=built["ancestry_record"],
                confirm_first=built["confirm_first"],
                model_sections=built["model_sections"],
                other_species=built["other_species"],
                reference_genome=built["reference_genome"],
            ),
            output_path,
        )
        return output_path
