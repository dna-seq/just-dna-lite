"""Polygenic scores a module declares in its own `pgs.parquet`, scored for the sample and shown in its section (RM16).

Anton, 2026-12-16: "do we already have support to show PRS results in the modules together with SNP-s?" A module
declares PGS Catalog ids (`just_dna_format.pgs.PgsRow`: `pgs_id`, `trait_efo_id`, `training_ancestry`,
`match_rate_floor`, `research_tier`); the report scores them with just-prs, as the web UI's PRS tab does, and shows
them in the module's own section as a table of their own, never mixed into the per-variant rows.

Three things the module states are applied here, never re-derived: a score whose share of variants found in the
file is under the module's `match_rate_floor` is not assessed; a score trained in populations that do not include
the reader's inferred ancestry says so; `research_tier` says whether the percentile is a research comparison or
calibrated. What a higher score means is just-prs's curation, shown only when resolved (as `build_prs_section`).

Scoring takes seconds to minutes per score, so the scored rows are cached beside the sample
(`module_prs/<module>.json`), keyed on the normalized file and the declared ids.
"""

import functools
import importlib.metadata
import json
import os
import re
import time
from pathlib import Path
from typing import Callable, Optional

import polars as pl
from pydantic import BaseModel, Field
from eliot import log_message, start_action
from just_prs import resolve_cache_dir
from just_prs.enrich import enrich_prs_result
from just_prs.hf import ensure_panel_rows
from just_prs.models import COVERAGE_TIERS, PercentileResult, PRSResult
from just_prs.prs import ReferenceUniverse, prepare_reference_universe
from just_prs.prs_catalog import PRSCatalog

from just_dna_pipelines.annotation.configs import HfModuleAnnotationConfig
from just_dna_pipelines.annotation.resources import get_cache_dir
from just_dna_pipelines.annotation.restoration import (
    FILTERED_OUT_CALLS_NAME,
    VCF_FACET_NAME,
    CallsetScope,
    chip_refusal,
    detect_callset_scope,
)
from just_dna_pipelines.prs_files import (
    DEFAULT_BASIS,
    SUPERPOPULATIONS,
    ScoreBasis,
    normalize_pgs_ids,
    prs_chunk_size,
    shared_catalog,
)
from just_dna_pipelines.sample_ancestry import ancestry_text

MODULE_PRS_DIRNAME = "module_prs"
#: 3 keeps what a distribution chart draws (score, z-score, quality, each population's percentile, the concept):
#: Anton, 2026-12-22, "The prs must render with proper distribution charts like it did with just prs ui and vega".
#: 4: an exome or a panel is scored like a chip, without reading its missing positions as the reference
#: (`partial_file`); every older cache is scored again.
#: 5: a score whose file carries allele frequencies is placed among the 1000 Genomes people too (`placed_among_people`),
#: passed calls the quality filter set aside are scored as written (`set_aside_calls`), and a score runs over the
#: places the comparison group has.
#: 6: just-prs 0.12.15 places a reader by the rows the comparison group's curve counted (`PRSResult.panel_score`).
MODULE_PRS_VERSION = 6
#: just-prs's reference distributions under its cache; a change to them (a score quarantined, a panel redone)
#: changes every percentile without a just-prs release, so the cache key reads the file too.
REFERENCE_DISTRIBUTIONS = Path("percentiles") / "1000g_distributions.parquet"
#: Which rows of a score the curves counted, where the place alone does not say (`rows_the_curve_counted`). Its
#: arrival on the machine scores a sample again.
PANEL_ROWS = Path("reference") / "panel_rows.parquet"
#: just-prs's one best published test per score, with what else that test used (`covariates`).
BEST_PERFORMANCE = Path("metadata") / "best_performance.parquet"
NORMALIZED_PARQUET_NAME = "user_vcf_normalized.parquet"
#: Scores a run asked for by id (`annotate --pgs`, the MCP's `start_annotation`), cached beside the sample.
REQUESTED_PRS_FILENAME = "requested_prs.json"

#: A scorer takes the normalized parquet, the PGS ids and the reference ancestry, and returns one row per id it
#: scored: `pgs_id`, `percentile` (float or None), `percentile_reliable`, `percentile_caveat`, `match_rate`,
#: `variants_matched`, `variants_total`, `reference_panel_ancestry`, `trait_reported`, `curation_status`,
#: `higher_percentile_means`. An id it could not score is left out.
Scorer = Callable[[Path, list[str], str], list[dict]]
#: Told how many of the ids asked are settled (cached, scored or found unscorable) and how many were asked.
ProgressCallback = Callable[[int, int], None]
#: A scorer's row for an id it could not score carries only ``pgs_id`` and this key, the reason in just-prs's words
#: (its batch outcome's error), so a job can say why instead of "not scored" (report-ui-builder, 2026-12-22:
#: PGS000027 left a cohort job "succeeded" with no trace but the id's absence).
UNSCORED_KEY = "unscored_reason"


def scored_only(rows: list[dict]) -> list[dict]:
    """The rows a scorer scored, its unscored ids' rows left out."""
    return [r for r in rows if UNSCORED_KEY not in r]

_RESEARCH_TIER_TEXT = {
    "research_only": "A research comparison within the reference group, not a calibrated risk.",
    "calibrated": "Calibrated by the module's authors for absolute comparison.",
}
_CURATION_TEXT = {
    "in_review": "Direction in review: read the percentile at face value",
    "": "Not curated: read the percentile at face value",
}
_SEP = ("|", ";", ",")
#: just-prs's quality label (`just_prs.quality.classify_model_quality`: how much of the score's weight the file
#: covers, and how well a published test shows it separates people) in words a reader can weigh.
_QUALITY_TEXT = {
    "high": "High: enough of the score was found in the file, and a published test shows it separates people well.",
    # Three ways to a Moderate, and just-prs does not say which: PGS000115 (LDL), fully read and tested, was told it
    # lacked one of the two (the module seat, 2026-12-25).
    "moderate": "Moderate: a middle rating. Either our records hold no published test of how well the score tells "
                "people with the trait from people without it (a measured value such as cholesterol usually has none), "
                "or that test gave a modest result, or part of the score was not found in the file. Read the "
                "percentile as a rough guide.",
    "low": "Low: carried over from an older version of the genome, without a strong published test. Give it little weight.",
    "very low": "Very low: too little of the score was found in the file to rely on the percentile.",
}


#: just-prs's "Moderate" by the reason for it (`quality_text`).
_MODERATE_TEXT = {
    "no figure": "Not rated: enough of the score was found in the file, but its published record lacks the measure our "
                 "rating uses, which is how well a score tells people with a trait from people without it. Scores for a "
                 "measured value, such as cholesterol or a test result, usually lack it. That is no sign that the score is "
                 "good: how strong it is stands in the module's own words, where it gives them.",
    "weak": "Weak: in a published test the score told people apart little better than chance. Give it little weight.",
    "modest": "Moderate: enough of the score was found in the file, and in a published test it told people apart "
              "modestly well. Read the percentile as a rough guide.",
    "lowered": "Moderate: a published test told people apart well, but part of the score was not found in the file, or "
               "it was carried over from an older version of the genome. Read the percentile as a rough guide.",
}


_MEANS = re.compile(r"^higher score = (more|less) (.+)$", re.DOTALL)
_PLAIN_CHOLESTEROL = (("non-HDL cholesterol", "non-HDL cholesterol (every kind but the \"good\" one)"),
                      ("LDL cholesterol", "LDL (\"bad\") cholesterol"), ("HDL cholesterol", "HDL (\"good\") cholesterol"))


#: Trait names that say more than the test behind them. UK Biobank's "fluid intelligence score" counts right answers to 13
#: short reasoning questions (the module seat's review of cognitive_intelligence 3.0.2, 2026-12-25).
_PLAIN_TRAITS = {"fluid intelligence score": "Reasoning test score (\"fluid intelligence\")"}


def plain_trait(name: str) -> str:
    """A score's trait as a heading: what was measured, in plain words, where the catalog's name promises more."""
    return _PLAIN_TRAITS.get(name.strip().casefold(), name)


def score_meaning(text: str) -> str:
    """just-prs's curated reading as a sentence: "higher score = more LDL cholesterol level" is "A higher score means a
    higher LDL (\"bad\") cholesterol level". Only the words change, never the direction; another shape stays as written."""
    found = _MEANS.match(text.strip())
    if not found:
        return text
    amount, what = found.group(1), found.group(2)
    height = "a higher" if amount == "more" else "a lower"
    for term, plain in _PLAIN_CHOLESTEROL:
        if what.startswith(term):
            what = plain + what.removeprefix(term)
            break
    test = re.fullmatch(r"(.*\bscore)(\s*\(.*\))?", what, re.DOTALL)
    if test:
        # The score follows a test result loosely: "means more fluid intelligence score" was no sentence, and said more.
        named = plain_trait(test.group(1))
        named = named.split(" (")[0] if test.group(2) else named          # one bracket, the catalog's own
        return f"A higher score went with {height} {named[:1].lower() + named[1:]}{test.group(2) or ''} in the people studied"
    if re.search(r"\blevel\b", what) or what.startswith("risk of "):
        said = f"{height} {what}"
    elif what.startswith("likelihood of "):
        said = f"{height} chance of {what.removeprefix('likelihood of ')}"
    else:
        said = f"{amount} {what}"
    return f"A higher score means {said}"


_AGE = re.compile(r"\bage|birth", re.IGNORECASE)
_SEX = re.compile(r"\bsex|gender", re.IGNORECASE)


def quality_text(label: object, test: Optional[dict] = None) -> str:
    """A just-prs quality label as a sentence; an unknown label as written, "" for none. *test* is the score's record in
    `published_tests` (``covariates``, ``auroc``), {} for a score the table does not hold, None where there is no table.

    "Moderate" is what just-prs gives any well-found score whose record has no AUROC, so it says which of its reasons
    holds: five intelligence scores read as fairly good beside a grade of Low (just-dna-curation, 2026-12-25).

    "High" rests on a published test that most often also used each person's age and sex (*covariates*, the PGS
    Catalog's text), so it says nothing certain of the score alone: glaucoma's 0.70 is 0.60 without them (the module
    seat's review of eyes_ears 0.3.3, 2026-12-25). just-prs keeps no figure without them, so the sentence says that."""
    text = str(label or "").strip()
    if text.lower() == "moderate" and test is not None:
        auroc = test.get("auroc")
        return _MODERATE_TEXT["no figure" if auroc is None else "weak" if auroc < 0.6 else "modest" if auroc < 0.7
                              else "lowered"]
    if text.lower() != "high":
        return _QUALITY_TEXT.get(text.lower(), text)
    used = str((test or {}).get("covariates") or "").strip()
    if not any(c.isalpha() for c in used):
        return (f"{_QUALITY_TEXT['high']} The test's record does not say whether it also used facts such as age and sex, "
                "which can account for part of that.")
    facts = " and ".join(word for word, found in (("age", _AGE.search(used)), ("sex", _SEX.search(used))) if found)
    return ("Not known for the score alone: enough of the score was found in the file, and a published test separated "
            f"people well, but that test also used {"each person's " + facts if facts else "other facts about each person"}. "
            "The score by itself may do less well.")


def published_tests() -> Optional[dict[str, dict]]:
    """The published test behind each score's rating, by score id: what else it used (``covariates``) and its result
    (``auroc``), from just-prs's table on this machine; None where it is not there. Read when a report is written, so
    no cached score is computed again."""
    path = Path(resolve_cache_dir()) / BEST_PERFORMANCE
    if not path.exists():
        return None
    table = pl.scan_parquet(path).select("pgs_id", "covariates", auroc=pl.col("auroc_estimate")).collect()
    return {row.pop("pgs_id"): row for row in table.iter_rows(named=True)}


def ancestry_people(codes: object) -> str:
    """One code or several as the people meant: "people of European ancestry", "people of European, African and East
    Asian ancestry", "people of several ancestries" for the format's ``multi``."""
    words = [ancestry_text(c) for c in ([codes] if isinstance(codes, str) else codes or [])]
    if any(w.lower() == "multi" for w in words):
        return "people of several ancestries"
    if not words:
        return ""
    return f"people of {words[0] if len(words) == 1 else ', '.join(words[:-1]) + ' and ' + words[-1]} ancestry"


def _split_codes(value: object) -> list[str]:
    """A multi-valued cell (`training_ancestry`): a list, or text joined by one of the format's separators."""
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return [str(v).strip() for v in value if str(v).strip()]
    text = str(value)
    for sep in _SEP:
        text = text.replace(sep, " ")
    return [part for part in text.split() if part]


def declared_scores(pgs: pl.DataFrame) -> list[dict]:
    """The module's declared scores, one per `pgs_id` (a pleiotropic score's traits joined), in file order."""
    if pgs.is_empty() or "pgs_id" not in pgs.columns:
        return []
    out: dict[str, dict] = {}
    for row in pgs.iter_rows(named=True):
        pgs_id = str(row.get("pgs_id") or "").strip().upper()
        if not pgs_id:
            continue
        entry = out.setdefault(pgs_id, {
            "pgs_id": pgs_id, "trait_efo_ids": [],
            "training_ancestry": _split_codes(row.get("training_ancestry")),
            "training_cohort": str(row.get("training_cohort") or "").strip(),
            "match_rate_floor": row.get("match_rate_floor"),
            "research_tier": str(row.get("research_tier") or "").strip(),
            "note": str(row.get("note") or "").strip(),
        })
        for efo in _split_codes(row.get("trait_efo_id")):
            if efo not in entry["trait_efo_ids"]:
                entry["trait_efo_ids"].append(efo)
    return list(out.values())


def _source_key(normalized: Path) -> dict:
    stat = normalized.stat()
    return {"size": stat.st_size, "mtime_ns": stat.st_mtime_ns}


def reference_key() -> dict:
    """What our cached percentiles depend on beyond the sample: just-prs's version and its reference
    distributions file as on disk (absent before the first scoring, so a first run is keyed apart).

    On 2026-12-16 just-prs withdrew PGS000018's distribution between two runs of the same release, and a
    cached 43rd percentile would have outlived it."""
    def on_disk(name: Path) -> Optional[dict[str, int]]:
        path = Path(resolve_cache_dir()) / name
        stat = path.stat() if path.exists() else None
        return {"size": stat.st_size, "mtime_ns": stat.st_mtime_ns} if stat else None

    return {"just_prs": importlib.metadata.version("just-prs"),
            "distributions": on_disk(REFERENCE_DISTRIBUTIONS), "panel_rows": on_disk(PANEL_ROWS)}


#: The columns just-prs scores from.
SCORED_COLUMNS: tuple[str, ...] = ("chrom", "pos", "ref", "alt", "GT")
#: What a caller writes in FILTER on a reading it stands behind.
CALLER_PASS: tuple[str, ...] = ("PASS", ".")


def set_aside_calls(normalized: Path) -> Optional[pl.LazyFrame]:
    """The calls the caller had passed and our quality filter set aside, as the caller wrote them; None where the
    file has no record of them.

    Left out of a score, each would be read as two copies of the usual letter, which is nearly always wrong. On the
    public genome of Zenodo 18370498, set against a neighbour inherited with it (r2 0.98 among the 633 Europeans of
    1000 Genomes), 772 of 783 are as the caller wrote them, whatever their depth or quality; of the calls we keep,
    889 of 892 are. A place the caller itself could not read, or rejected, stays absent and is read as the reference:
    just-prs would count it as no copy of either letter, which is further off."""
    path = normalized.with_name(FILTERED_OUT_CALLS_NAME)
    if not path.exists():
        return None
    lf = pl.scan_parquet(path)
    if not {"chrom", "start", "ref", "alt", "filter", "GT"} <= set(lf.collect_schema().names()):
        return None
    return (lf.rename({"start": "pos"}).filter(pl.col("filter").is_in(CALLER_PASS), pl.col("GT").is_not_null())
            .select(SCORED_COLUMNS))


#: The places the 1000 Genomes panel has, cut from just-prs's reference table and kept under our own cache.
PANEL_PLACES_DIR = "prs_panel_places"


def panel_places(catalog: PRSCatalog) -> Optional[ReferenceUniverse]:
    """just-prs's table of reference letters, cut to the places the 1000 Genomes panel has; None without the table.

    A percentile compares two sums, so both must run over the same places. The curve holds only the panel's: a place
    the panel lacks adds nothing to anyone there, while just-prs counts it for the reader (PGS000081 on the public
    genome of Zenodo 18370498: two such places of 14 moved the 62nd percentile to the 99th). Against PLINK2 on 41
    scores whose rows the panel spells one way, 38 percentiles are within one point so, and 35 otherwise."""
    whole = catalog.prepare_reference_universe("GRCh38")
    if whole is None or whole.source_path is None:
        return None
    stat = whole.source_path.stat()
    folder = get_cache_dir() / PANEL_PLACES_DIR
    cut = folder / f"panel_{stat.st_size}_{stat.st_mtime_ns}.parquet"
    if not cut.exists():
        folder.mkdir(parents=True, exist_ok=True)
        part = cut.with_name(f"{cut.stem}.{os.getpid()}.tmp")
        pl.scan_parquet(whole.source_path).filter(pl.col("ref_source") == "panel").sink_parquet(part)
        part.replace(cut)
    return prepare_reference_universe(cut, genome_build="GRCh38")


def _off_panel(catalog: PRSCatalog) -> Optional[pl.LazyFrame]:
    """The (chrom, pos) of every scored place the panel lacks; None without just-prs's table."""
    whole = catalog.prepare_reference_universe("GRCh38")
    if whole is None or whole.source_path is None:
        return None
    return pl.scan_parquet(whole.source_path).filter(pl.col("ref_source") != "panel").select("chrom", "pos")


def rows_the_curve_counted(catalog: PRSCatalog, restores: bool) -> tuple[Optional[ReferenceUniverse], Optional[pl.LazyFrame]]:
    """What makes a reader's sum count what the comparison group's curve counted: just-prs's table to score with, and
    the places whose calls are left out of the reader's file.

    With `PANEL_ROWS` on the machine just-prs itself keeps the sum over the counted rows (`PRSResult.panel_score`), so
    it gets its whole table and every call. Without it, and for a file scored without reference restoration (just-prs
    gives those no `panel_score`), the places the panel lacks are taken out on both sides (`panel_places`)."""
    whole = catalog.prepare_reference_universe("GRCh38") if restores else None
    if whole is not None and whole.panel_rows_path is not None:
        return whole, None
    return panel_places(catalog) if restores else None, _off_panel(catalog)


#: How long a process waits before it asks again for a table that was not there.
PANEL_ROWS_ASK_EVERY_S = 3600.0
_panel_rows_asked: dict[Path, float] = {}


def fetch_panel_rows() -> None:
    """Bring `PANEL_ROWS` in, or up to date, before saved scores are read: scoring fetches it, so a sample whose scores
    are all saved would never get it and keep the percentiles from before it. No network, or not published yet: one
    try an hour per process, and the scores are read as they are."""
    folder = Path(resolve_cache_dir()) / PANEL_ROWS.parent
    asked = _panel_rows_asked.get(folder)
    if asked is not None and time.monotonic() - asked < PANEL_ROWS_ASK_EVERY_S:
        return
    _panel_rows_asked[folder] = time.monotonic()
    folder.mkdir(parents=True, exist_ok=True)
    ensure_panel_rows(folder, "GRCh38")


def _genotypes(normalized: Path, off_panel: Optional[pl.LazyFrame] = None) -> pl.LazyFrame:
    """The normalized parquet as just-prs reads genotypes (polars-bio `start` as `pos`, no `end`), with the passed
    calls the quality filter set aside (`set_aside_calls`), and without the places in *off_panel*."""
    lf = pl.scan_parquet(normalized)
    names = lf.collect_schema().names()
    if "pos" not in names and "start" in names:
        lf = lf.rename({"start": "pos"})
    if "end" in lf.collect_schema().names():
        lf = lf.drop("end")
    schema = lf.collect_schema()
    if not set(SCORED_COLUMNS) <= set(schema.names()):
        return lf
    aside = set_aside_calls(normalized)
    if aside is not None:
        kept = lf.select(SCORED_COLUMNS)
        aside = aside.with_columns(pl.col(c).cast(schema[c]) for c in SCORED_COLUMNS)
        lf = pl.concat([kept, aside.join(kept.select("chrom", "pos").unique(), on=["chrom", "pos"], how="anti")])
    if off_panel is not None:
        lf = lf.join(off_panel.with_columns(pl.col(c).cast(schema[c]) for c in ("chrom", "pos")),
                     on=["chrom", "pos"], how="anti")
    return lf


def callset_scope(normalized: Path) -> tuple[CallsetScope, str]:
    """Whether the normalized file is a whole genome, by the gate reference-genotype restoration itself uses
    (`restoration.detect_callset_scope`), and why."""
    sites = pl.scan_parquet(normalized).select("chrom", "start").unique().collect()
    flank = HfModuleAnnotationConfig.model_fields["restoration_max_flank_bp"].default
    return detect_callset_scope(sites, flank)


#: What `partial_file` answers, and how a caveat names each kind of file (`chip_percentile`).
PARTIAL_FILE_WORDS: dict[str, str] = {
    "chip": "is from a genotyping chip, which tested",
    "targeted": "is not a whole genome (an exome or a panel), and holds",
}


def partial_file(normalized: Path) -> str:
    """**The one verdict on a sample for scoring**: ``""`` for a whole genome, whose missing positions just-prs
    may read as the reference, else the kind of file that holds only part of a genome, a key of
    `PARTIAL_FILE_WORDS`.

    ``chip``: a genotyping-chip export (`restoration.chip_refusal`, from the record beside the parquet), asked
    first, since a chip's record says what it is. ``targeted``: any other file that is not a whole genome by
    restoration's own measurement (`callset_scope`): an exome, a panel. Nine public exomes scored with
    restoration read 99.9 % of PGS000018 "matched" and got confident percentiles for sums that were mostly the
    reference genome's (docs/EXOMES.md). Both kinds are scored on what they hold and judged by one rule,
    `chip_percentile`.

    The measurement reads the parquet's distinct positions, so it is kept per file as on disk
    (`_measured_partial_file`): the chunked scoring path asks once per chunk and pays once per sample.
    """
    if chip_refusal(normalized.with_name(VCF_FACET_NAME)):
        return "chip"
    if not normalized.exists():       # nothing to measure, and nothing to score either
        return ""
    stat = normalized.stat()
    return _measured_partial_file(str(normalized), stat.st_size, stat.st_mtime_ns)


@functools.lru_cache(maxsize=64)
def _measured_partial_file(normalized: str, size: int, mtime_ns: int) -> str:
    """`partial_file`'s measurement, made once per file as it is on disk (*size* and *mtime_ns* are the key): it
    reads every distinct position of the parquet, and scoring asks once per chunk of ids, a report once per
    section."""
    return "" if callset_scope(Path(normalized))[0] == CallsetScope.WGS else "targeted"


def lifted_from(normalized: Path) -> str:
    """The assembly the sample's file was lifted from (the facet record beside the parquet), or ``""``."""
    facet = normalized.with_name(VCF_FACET_NAME)
    if not facet.exists():
        return ""
    return str(json.loads(facet.read_text(encoding="utf-8")).get("lifted_from") or "")


#: What a lifted genome's percentile says of itself; `lifted_percentile` puts the source assembly in.
LIFTED_CAVEAT = ("Approximate: this file was converted from the older reference genome ({source}); a position the "
                 "conversion could not carry over is read as the reference, which it may not be.")
_LIFTED_MARK = "converted from the older reference genome"


def lifted_percentile(row: dict, source: str) -> dict:
    """A whole genome's scored row when the file was lifted (`lifted_from`): its percentile kept, marked
    approximate.

    Such a file is a whole genome by `partial_file`, so just-prs reads a score's missing variant as the
    reference; but a row the lift could not carry is absent without being reference, and the app's own
    restoration refuses a lifted file for that reason (`restoration.absence_refusal`). It is marked, not
    withheld: scored without restoration a variant-only genome matches only the variants it carries, and every
    GRCh37 file would lose every percentile. Measured on one person (Genome in a Bottle HG002's GRCh37 file
    lifted here, against his GRCh38 file, docs/VALIDATION.md): of 12 scores with a percentile in both, a median
    move of 5.6 points, 3 over 10, the largest 15.7, part of it the two benchmark sets differing. A row with
    no percentile says nothing about one and is returned as it is; a row already marked is not marked twice.
    A g.VCF is not judged here: it was not measured.
    """
    if not source or row.get("percentile") in (None, "") or _LIFTED_MARK in str(row.get("percentile_caveat") or ""):
        return row
    said = str(row.get("percentile_caveat") or "").strip()
    return {**row, "percentile_reliable": False,
            "percentile_caveat": " ".join(t for t in (LIFTED_CAVEAT.format(source=source), said) if t)}


#: A percentile no reference group stands behind says so.
OWN_FREQUENCIES_CAVEAT = ("This percentile comes from the allele frequencies written in the score's own file. "
                          "The score has no comparison curve among the 1000 Genomes people.")


def from_own_frequencies(result: PRSResult) -> bool:
    """Whether just-prs answered *result*'s percentile from the allele frequencies in its scoring file."""
    return getattr(result, "percentile", None) is not None and (result.percentile_method or "theoretical") == "theoretical"


def placed_among_people(catalog: PRSCatalog, result: PRSResult, ancestry: str) -> Optional[PercentileResult]:
    """*result* placed among the reference panel's people of *ancestry*, where just-prs would answer otherwise.

    just-prs puts first the percentile it can work out from the allele frequencies some scoring files carry
    (`theoretical`): the frequencies of that study's people, with every variant taken as independent. This app says
    its percentile is among the 1000 Genomes people, so a score with a curve there is read from the curve
    (PGS000056 on Anton's genome: 49th from the file's frequencies, 92nd among the Europeans, PLINK2's answer too).
    None leaves just-prs's own answer, for a score without a curve."""
    if not from_own_frequencies(result):
        return None
    placed = catalog.percentile_full(
        result.score, result.pgs_id, ancestry=ancestry, karyotype=result.karyotype,
        weight_mass_coverage=result.weight_mass_coverage, x_coding=result.x_coding, panel_score=result.panel_score)
    return placed if placed.percentile is not None else None


def restores_reference(normalized: Path) -> bool:
    """Whether just-prs may read a score's variant absent from this sample as the reference genotype: only for
    a whole genome (`partial_file`), never for a genotyping-chip export, an exome or a panel."""
    return not partial_file(normalized)


def just_prs_scorer(normalized: Path, pgs_ids: list[str], ancestry: str, restore: bool = True) -> list[dict]:
    """just-prs's batch scoring and enrichment, the PRS tab's path (on GRCh38, reference alleles restored as the
    tab does for a whole genome), plus each score's curated direction.

    **A genotyping-chip export is scored without restoration** (`restores_reference`): a score's variant the
    chip does not list was not tested, and restored as the reference it would read as a genotype the person
    has, with a match rate near 100 % over a score the chip covers a fraction of. *restore* False leaves a whole
    genome's missing positions out of the sum too (`ScoreBasis.as_read`)."""
    catalog = shared_catalog(PRSCatalog, resolve_cache_dir())
    partial = partial_file(normalized)
    # Read once: left lazy, the joins would run again for every score (a whole genome is about 50 MB).
    restores = restore and not partial
    universe, off_panel = rows_the_curve_counted(catalog, restores)
    genotypes = _genotypes(normalized, off_panel).collect().lazy()
    batch = catalog.compute_prs_batch(
        normalized, pgs_ids, genome_build="GRCh38", genotypes_lf=genotypes,
        reference_universe=universe, reference_restoration=restores, sample_build="GRCh38",
        # Its published-result lookup hashes the parquet as read from disk, where polars-bio names the
        # position `start`, and fails ("missing columns for identity hash: ['pos']"): compute instead.
        precomputed_policy="off",
    )
    best = catalog.best_performance().collect()
    rows: list[dict] = []
    failed = {o.pgs_id: o.error or o.status for o in batch.outcomes if o.status == "failed"}
    returned = {r.pgs_id for r in batch.results}
    for pgs_id in pgs_ids:
        if pgs_id not in returned:
            rows.append({"pgs_id": pgs_id, UNSCORED_KEY: failed.get(pgs_id, "just-prs returned no result for it")})
    for result in batch.results:
        enriched = enrich_prs_result(result, catalog, best, genome_build="GRCh38", selected_ancestry=ancestry)
        placed = placed_among_people(catalog, result, ancestry)
        alone = placed is None and from_own_frequencies(result)
        caveat = placed.caveat if placed else enriched.percentile_caveat
        direction = catalog.score_direction(result.pgs_id) or {}
        rows.append({
            "pgs_id": result.pgs_id,
            "percentile": placed.percentile if placed else enriched.percentile,
            "percentile_reliable": placed.reliable if placed else enriched.percentile_reliable,
            "percentile_caveat": " ".join(s for s in (OWN_FREQUENCIES_CAVEAT if alone else "", caveat) if s),
            "match_rate": result.match_rate,
            "variants_matched": result.variants_matched,
            "variants_total": result.variants_total,
            "reference_panel_ancestry": "" if alone else enriched.reference_panel_ancestry or ancestry,
            "trait_reported": enriched.trait_reported or enriched.trait or "",
            "curation_status": str(direction.get("curation_status") or ""),
            "higher_percentile_means": str(direction.get("higher_percentile_means") or ""),
            "score": result.score,
            "z_score": placed.z_score if placed else enriched.z_score,
            "quality_label": enriched.quality_label or "",
            "synthetic_quality": enriched.synthetic_quality,
            "weight_mass_coverage": enriched.weight_mass_coverage,
            "concept_label": enriched.concept_label or "",
            "trait_efo": enriched.trait_efo or "",
            **{f"pct_{code}": getattr(enriched, f"pct_{code}") for code in SUPERPOPULATIONS},
        })
    if partial:
        return [chip_percentile(row, partial) for row in rows]
    source = lifted_from(normalized)
    return [lifted_percentile(row, source) for row in rows] if source else rows


#: The share of a score's variants a chip must have tested for its percentile to be given: just-prs's own bound
#: for a coverage it calls reliable in array scoring (`just_prs.models.COVERAGE_TIERS`).
CHIP_PERCENTILE_MIN_MATCH: float = COVERAGE_TIERS["reliable"]

#: Where a chip row's raw sum is kept once `score` is withheld (`chip_percentile`).
PARTIAL_SCORE_KEY = "partial_score"


def variants_share(row: dict) -> Optional[float]:
    """The share (0 to 1) of a score's variants found in the file, from a scored row of either writer: the
    counts where the row has them, else its `match_rate`, which this module writes as a share and the web UI's
    PRS tab as a percentage (a row the previous interface saved, `prs_results.json`)."""
    matched, total = row.get("variants_matched"), row.get("variants_total")
    if isinstance(matched, int) and isinstance(total, int) and not isinstance(matched, bool) and total > 0:
        return matched / total
    rate = row.get("match_rate")
    if not isinstance(rate, (int, float)) or isinstance(rate, bool):
        return None
    return rate / 100 if rate > 1 else float(rate)


def chip_rows(sample_dir: Path, rows: list[dict]) -> list[dict]:
    """*rows* as a report or the PRS tab may show them for this sample: each through `chip_percentile` when the
    sample's file is a genotyping chip, an exome or a panel (`partial_file`), through `lifted_percentile` when
    it is a whole genome lifted from another assembly, unchanged otherwise. Applied where rows are read,
    so rows the PRS tab saved before the rule existed are covered too."""
    partial = partial_file(sample_dir / NORMALIZED_PARQUET_NAME)
    if partial:
        return [chip_percentile(row, partial) for row in rows]
    source = lifted_from(sample_dir / NORMALIZED_PARQUET_NAME)
    return [lifted_percentile(row, source) for row in rows] if source else rows


def chip_percentile(row: dict, partial: str = "chip") -> dict:
    """A scored row of a genotyping-chip export, with no percentile where the chip tested too little of the score.
    The same rule judges an exome or a panel (``partial`` is `partial_file`'s answer and words the caveat): on
    nine public exomes every one of 33 scores held under 23 % of its variants (docs/EXOMES.md).

    A chip is scored on the variants it tested and nothing is assumed for the rest (`restores_reference`), so
    its sum is of part of the score, while the reference distribution a percentile is read against sums all of
    it. Under `CHIP_PERCENTILE_MIN_MATCH` the row keeps its match rate and loses its percentile, z-score and
    each population's percentile; its raw sum moves to `PARTIAL_SCORE_KEY`, so no chart places it on the
    reference curve; the caveat says why. At or over the bound with variants still missing, the percentile stays
    and is marked approximate. Measured on one person's 23andMe and AncestryDNA exports against their whole
    genome, 20 scores (docs/CHIP_FILES.md): under the bound a chip's percentile was as far as 79 points from
    the genome's; just-prs marked such a percentile reliable from 32 % of a score's variants up.
    """
    match = None if UNSCORED_KEY in row else variants_share(row)
    if match is None or match >= 1:
        return row
    if match >= CHIP_PERCENTILE_MIN_MATCH:
        if row.get("percentile") in (None, ""):
            return row
        return {**row, "percentile_reliable": False, "percentile_caveat": (
            f"Approximate: this file {PARTIAL_FILE_WORDS[partial]} {match:.0%} of this score's variants; "
            f"the others are left out of the sum."
        )}
    withheld = {key: None for key in row if key.startswith("pct_")}
    if "all_population_percentiles" in row:
        withheld["all_population_percentiles"] = None
    return {
        **row, **withheld, "percentile": None, "z_score": None, "score": None, PARTIAL_SCORE_KEY: row.get("score"),
        "percentile_reliable": False,
        "percentile_caveat": (
            f"This file {PARTIAL_FILE_WORDS[partial]} {match:.0%} of this score's variants. The others are "
            f"left out of the sum and nothing is assumed for them, so it cannot be placed among people scored on "
            f"every variant: no percentile is given under {CHIP_PERCENTILE_MIN_MATCH:.0%}."
        ),
    }


def scored_rows(sample_dir: Path, module: str, declared: list[dict], ancestry: str,
                scorer: Optional[Scorer] = None) -> Optional[list[dict]]:
    """The declared scores scored for this sample, from the cache when the file and ids are unchanged.

    None when the sample has no normalized parquet (nothing to score). The cache is written whole (temp file,
    then replace); a cache from another file, other ids, another ancestry or another version is scored again.
    """
    scored = _scored_rows_at(sample_dir, sample_dir / MODULE_PRS_DIRNAME / f"{module}.json", declared, ancestry,
                             scorer, label=module)
    return scored[0] if scored is not None else None


def _scored_rows_at(sample_dir: Path, cache: Path, declared: list[dict], ancestry: str,
                    scorer: Optional[Scorer], label: str) -> Optional[tuple[list[dict], dict[str, str]]]:
    """The scored rows, and the ids lost to a failure of the scoring itself with the error (`ScoredIds.failed`):
    those are not the sample's doing and say so wherever they are shown. None without a normalized parquet."""
    normalized = sample_dir / NORMALIZED_PARQUET_NAME
    if not declared or not normalized.exists():
        return None
    ids = sorted(d["pgs_id"] for d in declared)
    fetch_panel_rows()
    key = {"version": MODULE_PRS_VERSION, "source": _source_key(normalized), "pgs_ids": ids, "ancestry": ancestry,
           "reference": reference_key()}
    if cache.exists():
        record = json.loads(cache.read_text(encoding="utf-8"))
        if record.get("key") == key:
            return record["rows"], {}
    # Scored in bounded chunks, each id cached on its own as it is scored (`score_ids_cached`), so a run that
    # stops halfway keeps what it had and the next one scores only the rest.
    with start_action(action_type="module_prs:score", module=label, pgs_ids=ids, ancestry=ancestry):
        scored = score_ids_cached(sample_dir, ids, ancestry, scorer)
    rows = [{k: v for k, v in scored.rows[i].items() if k != "ancestry"} for i in ids if i in scored.rows]
    if scored.failed:
        # Some ids were lost to an error, not to the scorer's own answer: show what was scored, and leave this
        # file unwritten so the next report scores the lost ids (the others are cached one by one).
        return rows, scored.failed
    # Scoring may have pulled newer distributions: store the key as they now are on disk.
    key = {**key, "reference": reference_key()}
    cache.parent.mkdir(parents=True, exist_ok=True)
    tmp = cache.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps({"key": key, "rows": rows}, indent=1), encoding="utf-8")
    tmp.replace(cache)
    return rows, {}


def _percentile_text(value: object) -> str:
    return f"{float(value):.0f}" if isinstance(value, (int, float)) and not isinstance(value, bool) else ""


def module_prs_view(declared: list[dict], scored: Optional[list[dict]],
                    superpopulation: Optional[str], failure: str = "",
                    tests: Optional[dict[str, dict]] = None,
                    failed: Optional[dict[str, str]] = None) -> list[dict]:
    """One table row per declared score: the percentile, or why it is not assessed, with the module's caveats.

    A row scored with no percentile says the scorer's own caveat as the reason where it gave one (a chip
    export under coverage, `chip_percentile`), else that the score has no reference distribution.

    `superpopulation` is the reader's inferred superpopulation when confident (`usable_superpopulation`), else
    None. A score scored but under the module's `match_rate_floor` is not assessed; an id the scorer returned
    nothing for is "not scored"; no normalized file at all is "not scored" too. ``failure`` is the reason the
    scoring itself failed, said on every row in place of "not scored". ``tests`` is `published_tests`.
    ``failed`` names the ids lost to a failure partway (one chunk's download, say): those rows say scoring failed,
    never "not scored for this file", which reads as the sample's doing; the rows around them are shown.
    """
    by_id = {r["pgs_id"]: r for r in (scored or [])}
    rows = []
    for d in declared:
        r = by_id.get(d["pgs_id"])
        floor = d.get("match_rate_floor")
        match = r.get("match_rate") if r else None
        status, reason = "assessed", ""
        if r is None:
            lost = failure or (SCORING_FAILED_TEXT if d["pgs_id"] in (failed or {}) else "")
            status, reason = "not_assessed", f"scoring failed: {lost}" if lost else "not scored for this file"
        elif isinstance(floor, (int, float)) and isinstance(match, (int, float)) and match < floor:
            status = "not_assessed"
            reason = (f"{match:.0%} of the score's variants were found in your file, under the module's floor of "
                      f"{floor:.0%}")
        elif not _percentile_text(r.get("percentile")):
            status = "not_assessed"
            reason = str(r.get("percentile_caveat") or "").strip() or "no reference distribution for a percentile"
        training = d.get("training_ancestry") or []
        if not training or not superpopulation:
            ancestry_note = ""
        elif superpopulation in training or "multi" in training:
            ancestry_note = f"trained in populations including yours ({ancestry_text(superpopulation)})"
        else:
            ancestry_note = (f"trained in {ancestry_people(training)}, not in your ancestry ({ancestry_text(superpopulation)}): the "
                             "percentile may be miscalibrated for you")
        curation = str((r or {}).get("curation_status") or "")
        means = str((r or {}).get("higher_percentile_means") or "").strip()
        rows.append({
            "pgs_id": d["pgs_id"],
            "trait": plain_trait(str((r or {}).get("trait_reported") or "").strip()) or ", ".join(d["trait_efo_ids"]) or "Unnamed trait",
            "status": status,
            "reason": reason,
            "percentile": _percentile_text(r.get("percentile")) if status == "assessed" else "",
            "reliable": (r or {}).get("percentile_reliable"),
            "caveat": str((r or {}).get("percentile_caveat") or ""),
            "panel": str((r or {}).get("reference_panel_ancestry") or ""),
            "matched": (f"{r['variants_matched']:,} of {r['variants_total']:,}"
                        if r and isinstance(r.get("variants_matched"), int) and isinstance(r.get("variants_total"), int)
                        else ""),
            "higher_means": score_meaning(means) if curation == "resolved" and means else _CURATION_TEXT.get(
                curation if curation in _CURATION_TEXT else "", _CURATION_TEXT[""]),
            "curated": curation == "resolved" and bool(means),
            "training_ancestry": training,
            "ancestry_note": ancestry_note,
            "ancestry_mismatch": bool(training and superpopulation and superpopulation not in training
                                      and "multi" not in training),
            "trait_efo_ids": list(d.get("trait_efo_ids") or []),
            # Who the score was tested in and how large it is, in the module's own words (`PgsRow.note`).
            "note": d.get("note") or "",
            "quality_text": quality_text((r or {}).get("quality_label"), None if tests is None else tests.get(d["pgs_id"], {})) if status == "assessed" else "",
            "tier_text": _RESEARCH_TIER_TEXT.get(d.get("research_tier") or "", ""),
            # Raw values for the run manifest; the template shows the worded ones above.
            "match_rate": match if isinstance(match, (int, float)) else None,
            "match_rate_floor": floor if isinstance(floor, (int, float)) else None,
            "research_tier": d.get("research_tier") or None,
            "curation_status": curation or None,
            # The scored row itself, for the distribution chart (`score_chart`); None when it was not scored.
            "scored": r,
        })
    return rows


def module_prs_for_report(sample_dir: Path, module: str, pgs: Optional[pl.DataFrame],
                          superpopulation: Optional[str], scorer: Optional[Scorer] = None) -> list[dict]:
    """The rows a module section shows for its declared scores; [] when it declares none.

    The percentile is placed among the reader's inferred superpopulation when confident, else among Europeans,
    the reference panel just-prs falls back to (and the row then names that panel).
    """
    declared = declared_scores(pgs) if pgs is not None else []
    if not declared:
        return []
    ancestry = superpopulation or "EUR"
    scored, failure, failed = _score_or_failure(
        lambda: _scored_rows_at(sample_dir, sample_dir / MODULE_PRS_DIRNAME / f"{module}.json", declared, ancestry,
                                scorer, label=module), module)
    return module_prs_view(declared, scored, superpopulation, failure, published_tests(), failed)


#: What a reader is told when scoring itself failed; the error as raised is in the log and in a job's entry. A
#: failed reference download once read as "not scored for this file", which sent a reviewer looking at the sample.
SCORING_FAILED_TEXT = "the score files or reference distributions could not be read"


def _score_or_failure(score: Callable[[], Optional[tuple[list[dict], dict[str, str]]]], label: str,
                      ) -> tuple[Optional[list[dict]], str, dict[str, str]]:
    """The scored rows, "" and the ids lost to a failure partway; or None and the reason in plain words when
    nothing could be scored at all."""
    try:
        scored = score()
    except Exception as exc:  # noqa: BLE001 - a scoring failure must not cost the reader the rest of the report
        log_message(message_type="module_prs:scoring_failed", module=label, error=f"{type(exc).__name__}: {exc}")
        return None, SCORING_FAILED_TEXT, {}
    if scored is None:
        return None, "", {}
    return scored[0], "", scored[1]


def requested_prs_rows(sample_dir: Path, pgs_ids: list[str], superpopulation: Optional[str],
                       scorer: Optional[Scorer] = None) -> list[dict]:
    """Scores a run asked for by id, as rows of the report's PRS section (the web UI checkpoint's fields).

    Scored as a module's own scores are, cached in `requested_prs.json` beside the sample. An id that could
    not be scored keeps a row saying why, so the reader sees that it was asked for.
    """
    ids = normalize_pgs_ids(pgs_ids)
    if not ids:
        return []
    ancestry = superpopulation or "EUR"
    declared = [{"pgs_id": i} for i in ids]
    scored, failure, failed = _score_or_failure(
        lambda: _scored_rows_at(sample_dir, sample_dir / REQUESTED_PRS_FILENAME, declared, ancestry, scorer,
                                label="requested"), "requested")
    by_id = {r["pgs_id"]: r for r in (scored or [])}
    rows = []
    for pgs_id in ids:
        r = by_id.get(pgs_id)
        if r is None:
            lost = failure or (SCORING_FAILED_TEXT if pgs_id in failed else "")
            rows.append({"pgs_id": pgs_id, "percentile": "", "percentile_reliable": False,
                         "percentile_caveat": f"scoring failed: {lost}" if lost else "not scored for this file"})
        else:
            rows.append({**r, "percentile": _percentile_text(r.get("percentile"))})
    return rows


def saved_requested_rows(sample_dir: Path, superpopulation: Optional[str] = None,
                         scorer: Optional[Scorer] = None) -> list[dict]:
    """The scores this sample's own run was asked for and that are still saved for it, as `requested_prs_rows` gives
    them, for a comparison.

    Read id by id from the per-score files, so a score the person removed stays out, as does one that never could be
    scored. A saved score that is out of date (the genome was read again, just-prs or its reference distributions
    changed) is scored again, as a module's own are: left out without a word, a whole page lost its scores (2027-01-02).
    """
    record = sample_dir / REQUESTED_PRS_FILENAME
    if not record.is_file() or not (sample_dir / NORMALIZED_PARQUET_NAME).exists():
        return []
    asked = json.loads(record.read_text(encoding="utf-8")).get("key", {}).get("pgs_ids", [])
    kept = [i for i in asked if (DEFAULT_BASIS.folder(sample_dir) / f"{i}.json").is_file()]
    found = {i: row for i in kept if (row := cached_score(sample_dir, i)) is not None}
    outdated = [i for i in kept if i not in found]
    again = score_ids_cached(sample_dir, outdated, superpopulation or "EUR", scorer) if outdated else ScoredIds()
    found.update(again.rows)
    rows = []
    for pgs_id in kept:
        if pgs_id in found:
            rows.append({k: _percentile_text(v) if k == "percentile" else v
                         for k, v in found[pgs_id].items() if k != "ancestry"})
        else:
            rows.append({"pgs_id": pgs_id, "percentile": "", "percentile_reliable": False,
                         "percentile_caveat": f"scoring failed: {SCORING_FAILED_TEXT}" if pgs_id in again.failed
                         else "not scored for this file"})
    return rows


def score_trait_ids(pgs_ids: list[str]) -> dict[str, list[str]]:
    """The trait ids the PGS Catalog gives each score, from just-prs's metadata; {} when it cannot be read."""
    if not pgs_ids:
        return {}
    try:
        table = (shared_catalog(PRSCatalog, resolve_cache_dir()).scores().lazy().select("pgs_id", "trait_efo_id")
                 .filter(pl.col("pgs_id").is_in(pgs_ids)).collect())
    except Exception as exc:  # noqa: BLE001 - without it the scores keep their own section
        log_message(message_type="module_prs:score_traits_unread", error=f"{type(exc).__name__}: {exc}")
        return {}
    return {i: _split_codes(t) for i, t in table.iter_rows()}


def requested_score_views(rows: list[dict], traits: dict[str, list[str]], superpopulation: Optional[str]) -> list[dict]:
    """Requested scores (`requested_prs_rows`) as a module section's score rows, marked ``requested``."""
    scored = [r for r in rows if "variants_total" in r]
    # The section's own rounding wants the number, which `requested_prs_rows` has already worded.
    numbers = [{**r, "percentile": float(r["percentile"]) if r["percentile"] else None} for r in scored]
    failed = {r["pgs_id"]: r["percentile_caveat"] for r in rows if "variants_total" not in r}
    views = module_prs_view([{"pgs_id": r["pgs_id"], "trait_efo_ids": traits.get(r["pgs_id"], [])} for r in rows],
                            numbers, superpopulation, tests=published_tests())
    return [{**v, "requested": True, "reason": failed.get(v["pgs_id"], v["reason"])} for v in views]


def _score_cache_key(normalized: Path) -> dict:
    return {"version": MODULE_PRS_VERSION, "source": _source_key(normalized), "reference": reference_key()}


def cached_score(sample_dir: Path, pgs_id: str, basis: ScoreBasis = DEFAULT_BASIS) -> Optional[dict]:
    """The score's row cached for this sample by `score_ids_cached`, with the ancestry it was read against under
    ``ancestry``; None when absent, or stale (another file, another just-prs or reference distributions). A group
    chosen that is the person's own finds the default result, which is the same one."""
    normalized = sample_dir / NORMALIZED_PARQUET_NAME
    cache = basis.folder(sample_dir) / f"{pgs_id}.json"
    if not cache.is_file() and basis.against is not None:
        own = cached_score(sample_dir, pgs_id, ScoreBasis(as_read=basis.as_read))
        return own if own is not None and own["ancestry"] == basis.against else None
    if not cache.is_file() or not normalized.exists():
        return None
    record = json.loads(cache.read_text(encoding="utf-8"))
    if record.get("key") != _score_cache_key(normalized):
        return None
    return {**record["row"], "ancestry": record["ancestry"]}


class ScoredIds(BaseModel):
    """What `score_ids_cached` found or scored, and why each other id was not scored."""

    rows: dict[str, dict] = Field(default_factory=dict, description="Id -> its row, the ancestry under `ancestry`")
    unscored: dict[str, str] = Field(default_factory=dict, description="Id -> why the scorer did not score it")
    failed: dict[str, str] = Field(default_factory=dict, description="Id -> the error that cost it: scoring itself "
                                   "failed (a download, say), for now and not for good, and not for the sample")


def score_ids_cached(sample_dir: Path, pgs_ids: list[str], ancestry: str,
                     scorer: Optional[Scorer] = None, on_progress: Optional[ProgressCallback] = None,
                     basis: ScoreBasis = DEFAULT_BASIS) -> ScoredIds:
    """Each id's row for this sample, scoring only the ids not cached for this ancestry, in chunks of
    `prs_chunk_size()` ids, and caching each one in its own file before the next chunk starts. An id the scorer
    could not score is named with its reason, never cached. The one path every scoring takes: a PRS job, a
    module's own scores at report time and the scores a run asks for by id.

    A chunk that raises costs only its own ids, each named in ``failed`` with the error (never in ``unscored``,
    the scorer's own answer): the chunks before it are already on disk and the ones after it still run. When the
    very first chunk scored here raises, nothing in this call has worked, so the chunks after it are not tried
    and their ids are ``failed`` with the same error; ids already cached are returned all the same. Nothing is
    raised for a chunk. *on_progress* is called once the cache is read and after every chunk.
    FileNotFoundError without a normalized parquet (nothing to score)."""
    normalized = sample_dir / NORMALIZED_PARQUET_NAME
    if not normalized.exists():
        raise FileNotFoundError(f"{sample_dir.name} has no normalized parquet: annotate it first")
    ids = normalize_pgs_ids(pgs_ids)
    fetch_panel_rows()
    found = {i: r for i in ids if (r := cached_score(sample_dir, i, basis)) is not None and r["ancestry"] == ancestry}
    missing = [i for i in ids if i not in found]
    unscored: dict[str, str] = {}
    failed: dict[str, str] = {}
    size = prs_chunk_size()
    if on_progress is not None:
        on_progress(len(found), len(ids))
    for number, begin in enumerate(range(0, len(missing), size)):
        chunk = missing[begin:begin + size]
        try:
            with start_action(action_type="module_prs:score_ids", pgs_ids=chunk, ancestry=ancestry,
                              chunk=number + 1, chunks=-(-len(missing) // size)):
                chosen = scorer or (functools.partial(just_prs_scorer, restore=False) if basis.as_read else just_prs_scorer)
                rows = chosen(normalized, chunk, ancestry)
        except Exception as exc:  # noqa: BLE001 - one chunk's failure must not cost the chunks around it
            error = f"{type(exc).__name__}: {exc}"
            lost = missing[begin:] if number == 0 else chunk
            log_message(message_type="module_prs:chunk_failed", pgs_ids=lost, error=error, first_chunk=number == 0)
            failed.update({i: error for i in lost})
            if number == 0:
                if on_progress is not None:
                    on_progress(len(ids), len(ids))
                break
            rows = []
        unscored.update({r["pgs_id"]: str(r[UNSCORED_KEY]) for r in rows if UNSCORED_KEY in r})
        key = _score_cache_key(normalized)
        folder = basis.folder(sample_dir)
        folder.mkdir(parents=True, exist_ok=True)
        for row in scored_only(rows):
            cache = folder / f"{row['pgs_id']}.json"
            tmp = cache.with_suffix(f".{os.getpid()}.tmp")
            tmp.write_text(json.dumps({"key": key, "ancestry": ancestry, "row": row}, indent=1), encoding="utf-8")
            tmp.replace(cache)
            found[row["pgs_id"]] = {**row, "ancestry": ancestry}
        if on_progress is not None:
            on_progress(min(len(ids), len(found) + sum(1 for i in missing[:begin + size] if i not in found)), len(ids))
    returned = {i: found[i] for i in ids if i in found}
    return ScoredIds(rows=returned, failed=failed,
                     unscored={i: unscored.get(i, "the scorer returned no result for it")
                               for i in ids if i not in returned and i not in failed})
