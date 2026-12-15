"""V6, direction against PGS Catalog weights: does a module's effect allele push its trait the way the Catalog's
scores for the same trait weight it? (RM17)

For the paper's validation of published modules (just-dna-curation `docs/VALIDATION.md`, V6). The scores come from
our processed copy of the PGS Catalog (just-prs's HuggingFace mirror, `data/scores/<PGS>_hmPOS_GRCh38.parquet`), never
from a fresh EBI download. A score is often built from the same GWAS a module cites, so agreement checks transcription
(allele and sign copied right), not biology; the paper says so.

Unit of comparison: one module effect (a placed variant, its effect allele, its trait's EFO id, its sign) against one
score listing that variant. A score is taken for an effect when its `trait_efo_id` list holds the effect's id exactly
(no ontology descendants). Signs: the module's from its `effect_size` against the measure's no-effect value
(`EFFECT_MEASURE_NULLS`: a ratio above 1 is positive, a beta above 0); the score's from `effect_weight`, read as a ratio
when the score's `weight_type` says odds or hazard ratio without a log, and flipped when the score's effect allele is the
module's other allele. Nothing is ever counted as agreeing that was not compared: an effect whose trait has no score,
a variant no score lists, alleles that do not line up, a zero weight, are each `not_assessed` with the reason.

A score's own coding is read from just-prs's published curation, never assumed from its trait name (the model reviewer,
2026-12-15: three wellbeing scores are coded `less_happy`, two tanning scores count one answer of several, a lifestyle
score shares the wellbeing EFO id). Only a score whose curation is `resolved` with a direction is counted, oriented by
it (`decreases`: a higher score means less of the phenotype); any other is `not_assessed`, its comparison still listed
with its raw sign. Every comparison is kept in the result with its coding source, so a reviewer can check the endpoint.
The module's own coding (what its effect is an effect on) is taken as its EFO trait; a module that states an effect on
the trait's opposite (odds of a low response) shows as a disagreement for its curator to read, never silently flipped.
"""

import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

import polars as pl
from eliot import log_message, start_action
from just_dna_format.vocab import EFFECT_MEASURE_NULLS
from just_dna_format.vrs import normalize_chrom
from just_prs import resolve_cache_dir
from just_prs.hf import pull_scoring_parquet
from just_prs.prs_catalog import PRSCatalog

from just_dna_pipelines.annotation.resources import get_cache_dir
from just_dna_pipelines.validation.result import CheckResult

CHECK = "V6 direction against PGS Catalog weights"
SCORES_SUBDIR = "pgs_catalog_scores"
_RATIO_WORDS = re.compile(r"odds ratio|hazard ratio|risk ratio|^(or|hr|rr)$", re.IGNORECASE)
_LOG_WORDS = re.compile(r"log|ln\b|ln\(|beta", re.IGNORECASE)

ScoreFetcher = Callable[[str], Optional[Path]]
# A score with at most this many variants is read as a clumped one, whose weights are the GWAS's marginal effects; a
# larger one is genome-wide (LDpred, PRS-CS, lassosum), whose per-variant weights are conditional on their neighbours
# in LD and can carry the other sign at a real locus. Results are reported for both groups apart.
CLUMPED_MAX_VARIANTS = 10_000


@dataclass(frozen=True)
class ModuleEffect:
    chrom: Optional[str]
    start: Optional[int]
    rsid: Optional[str]
    alleles: tuple[str, ...]
    effect_allele: str
    efo: str
    sign: int


def _sign(x: float) -> int:
    return (x > 0) - (x < 0)


def weight_is_ratio(weight_type: Optional[str]) -> bool:
    """A score whose weights are ratios (no effect at 1), not log-scale or beta (no effect at 0)."""
    text = (weight_type or "").strip()
    return bool(_RATIO_WORDS.search(text)) and not _LOG_WORDS.search(text)


def module_effects(lead: pl.DataFrame) -> tuple[list[ModuleEffect], dict[str, int]]:
    """One effect per (variant, effect allele, trait), with its sign; rows that cannot give one, counted by reason.

    A module writes one row per genotype, each repeating its variant's effect, so the effects are deduplicated. Two
    rows of one key with opposite signs are not compared ("contested within the module").
    """
    skipped: dict[str, int] = defaultdict(int)
    signs: dict[tuple, set[int]] = defaultdict(set)
    meta: dict[tuple, ModuleEffect] = {}
    for row in lead.iter_rows(named=True):
        efo = (row.get("trait_efo_id") or "").strip()
        allele = (row.get("effect_allele") or "").strip() if isinstance(row.get("effect_allele"), str) else ""
        size = row.get("effect_size")
        null = EFFECT_MEASURE_NULLS.get((row.get("effect_measure") or "").strip())
        if not efo:
            skipped["no trait EFO id"] += 1
        elif not allele:
            skipped["no effect allele"] += 1
        elif not isinstance(size, (int, float)) or isinstance(size, bool):
            skipped["no effect size"] += 1
        elif null is None:
            skipped["effect measure not usable for a sign"] += 1
        elif _sign(size - null) == 0:
            skipped["effect size at no effect"] += 1
        elif row.get("start") is None and not row.get("rsid"):
            skipped["no coordinates and no rsID"] += 1
        else:
            chrom = normalize_chrom(str(row["chrom"])) if row.get("chrom") is not None else None
            start = int(row["start"]) if row.get("start") is not None else None
            key = (chrom, start, row.get("rsid"), allele, efo)
            signs[key].add(_sign(size - null))
            alleles = tuple(a for a in [row.get("ref"), *(row.get("alts") or [])] if a)
            meta[key] = ModuleEffect(chrom, start, row.get("rsid"), alleles, allele, efo, 0)
    effects = []
    for key, s in signs.items():
        if len(s) > 1:
            skipped["contested within the module"] += 1
        else:
            m = meta[key]
            effects.append(ModuleEffect(m.chrom, m.start, m.rsid, m.alleles, m.effect_allele, m.efo, s.pop()))
    return effects, dict(skipped)


def score_sign(effect: ModuleEffect, score_effect: str, score_other: Optional[str], weight: float,
               ratio: bool) -> tuple[Optional[int], str]:
    """The score's sign for the module's effect allele, or None with the reason."""
    w = _sign(weight - 1 if ratio else weight)
    if w == 0:
        return None, "zero weight"
    if not score_other and len(effect.alleles) > 2:
        # Which allele the weight is against is not known at a multi-allelic site (the model reviewer, rs238150 C/None).
        return None, "score names no other allele at a multi-allelic site"
    if score_effect == effect.effect_allele:
        return w, ""
    if score_other and score_other == effect.effect_allele:
        return -w, ""
    if not score_other and len(effect.alleles) == 2 and score_effect in effect.alleles:
        return -w, ""
    return None, "score alleles do not match the module's"


CURATED_ORIENTATION = {"increases": 1, "decreases": -1}
# A score for one answer of a categorical question (UK Biobank via the Global Biobank Engine: "get very tanned" against
# every other answer) tests another contrast than a module's study pooling answers (the model reviewer, 2026-12-15,
# Visconti 2018 pools "never" and "mild" against "moderate" and "very"). Its comparison is kept as `related`, with its
# signs, and never enters the agreement count; nothing flips one category into its pooled counterpart.
_SINGLE_ANSWER_NAME = re.compile(r"^GBE_BIN_FC\d", re.IGNORECASE)
_SINGLE_ANSWER_WORDING = re.compile(r'answering\s+"', re.IGNORECASE)


def single_answer_category(score: dict) -> bool:
    """A score built on one answer of a categorical question, by its name or its curated wording."""
    return bool(_SINGLE_ANSWER_NAME.search(score.get("name") or "")
                or _SINGLE_ANSWER_WORDING.search(score.get("higher_percentile_means") or ""))


def score_orientation(score: dict) -> tuple[Optional[int], str]:
    """+1 or -1 from a score's resolved curated direction, else None with the reason."""
    status = score.get("curation_status")
    if status != "resolved":
        return None, f"score direction not resolved in just-prs curation ({status or 'not curated'})"
    orientation = CURATED_ORIENTATION.get(score.get("direction") or "")
    return (orientation, "") if orientation else (None, "score direction not resolved in just-prs curation (no direction)")


def score_table(catalog: Optional[PRSCatalog] = None) -> pl.DataFrame:
    """Our processed catalog's scores, one row per (score, EFO id), flagged scores left out, with just-prs's curated
    direction (`curation_status`, `direction`, `higher_percentile_means`) where it has one."""
    catalog = catalog or PRSCatalog(cache_dir=resolve_cache_dir())
    curated = catalog.score_directions().select("pgs_id", "curation_status", "direction", "higher_percentile_means")
    return (catalog.scores(include_excluded=False)
            .select("pgs_id", "name", "trait_efo_id", "trait_reported", "weight_type", "n_variants")
            .collect()
            .join(curated, on="pgs_id", how="left")
            .with_columns(pl.col("trait_efo_id").fill_null("").str.replace_all(r"[|;\s]+", ",").str.split(","))
            .explode("trait_efo_id", empty_as_null=False)
            .filter(pl.col("trait_efo_id") != "")
            .sort("pgs_id", "trait_efo_id"))


def default_fetcher(scores_dir: Optional[Path] = None) -> ScoreFetcher:
    # Resolved: the cache root is often a symlink to another file system, and the mirror's pull renames its
    # download into place, which failed across it (EBUSY on the cluster).
    directory = (scores_dir or get_cache_dir() / SCORES_SUBDIR).resolve()

    def fetch(pgs_id: str) -> Optional[Path]:
        local = directory / f"{pgs_id}_hmPOS_GRCh38.parquet"
        return local if local.exists() else pull_scoring_parquet(pgs_id, directory)
    return fetch


def _score_rows(path: Path, effects: list[ModuleEffect]) -> pl.DataFrame:
    """The score's rows at the effects' positions, or naming their rsIDs; the columns this check reads."""
    schema = pl.read_parquet_schema(path)
    positions = sorted({e.start for e in effects if e.start is not None})
    rsids = sorted({e.rsid for e in effects if e.rsid})
    hits = []
    if "hm_pos" in schema and positions:
        hits.append(pl.col("hm_pos").is_in(positions))
    for col in ("hm_rsID", "rsID"):
        if col in schema and rsids:
            hits.append(pl.col(col).is_in(rsids))
    if not hits or "effect_weight" not in schema:
        return pl.DataFrame()
    keep = [c for c in ("hm_chr", "hm_pos", "hm_rsID", "rsID", "effect_allele", "other_allele", "effect_weight")
            if c in schema]
    return pl.scan_parquet(path).filter(pl.any_horizontal(hits)).select(keep).collect()


def _rows_for(effect: ModuleEffect, rows: list[dict]) -> list[dict]:
    """A score row is the effect's when its GRCh38 position and contig match, else (no position on either side) its rsID."""
    found = [r for r in rows if effect.start is not None and r.get("hm_pos") == effect.start
             and r.get("hm_chr") is not None and normalize_chrom(str(r["hm_chr"])) == effect.chrom]
    if found or effect.start is not None and any(r.get("hm_pos") is not None for r in rows):
        return found
    return [r for r in rows if effect.rsid and effect.rsid in (r.get("hm_rsID"), r.get("rsID"))]


def pgs_direction_check(module_dir: Path, scores: Optional[pl.DataFrame] = None,
                        fetch: Optional[ScoreFetcher] = None, module_name: Optional[str] = None) -> CheckResult:
    """Run V6 on one compiled module directory against the scores (default: our processed catalog)."""
    module_dir = module_dir.resolve()
    result = CheckResult(CHECK, module_name or module_dir.name)
    lead_path = module_dir / "weights.parquet"
    if not lead_path.exists():
        result.skip("not a weights-led module")
        return result
    effects, skipped = module_effects(pl.read_parquet(lead_path))
    for reason, count in skipped.items():
        result.skip(f"row: {reason}", count)
    if not effects:
        return result
    scores = score_table() if scores is None else scores
    fetch = fetch or default_fetcher()
    by_efo: dict[str, list[dict]] = defaultdict(list)
    for s in scores.filter(pl.col("trait_efo_id").is_in(sorted({e.efo for e in effects}))).iter_rows(named=True):
        by_efo[s["trait_efo_id"]].append(s)
    compared_effects: dict[ModuleEffect, list[bool]] = defaultdict(list)
    scores_read: list[str] = []
    comparisons: list[dict] = []
    related = {True: 0, False: 0}
    by_size = {"clumped": [0, 0], "genome-wide": [0, 0]}
    with start_action(action_type="pgs_direction_check", module=result.module, effects=len(effects)):
        for efo in sorted(by_efo):
            mine = [e for e in effects if e.efo == efo]
            for s in by_efo[efo]:
                path = fetch(s["pgs_id"])
                if path is None:
                    log_message(message_type="pgs_direction:score_not_mirrored", pgs_id=s["pgs_id"])
                    result.skip("score: not in our processed catalog")
                    continue
                scores_read.append(s["pgs_id"])
                rows = _score_rows(path, mine).to_dicts()
                ratio = weight_is_ratio(s.get("weight_type"))
                orientation, unoriented = score_orientation(s)
                single_answer = single_answer_category(s)
                size = "clumped" if (s.get("n_variants") or 0) <= CLUMPED_MAX_VARIANTS else "genome-wide"
                for effect in mine:
                    matched = _rows_for(effect, rows)
                    if not matched:
                        continue
                    found = set()
                    reason = ""
                    for r in matched:
                        sign, why = score_sign(effect, r.get("effect_allele") or "", r.get("other_allele"),
                                               r["effect_weight"], ratio) if r.get("effect_weight") is not None \
                            else (None, "zero weight")
                        if sign is None:
                            reason = why
                        else:
                            found.add(sign)
                    record = {"rsid": effect.rsid, "chrom": effect.chrom, "start": effect.start,
                              "effect_allele": effect.effect_allele, "site_alleles": "/".join(effect.alleles),
                              "trait_efo_id": efo, "module_sign": effect.sign, "pgs_id": s["pgs_id"],
                              "pgs_name": s.get("name"), "pgs_trait": s.get("trait_reported"),
                              "coding_source": s.get("higher_percentile_means"),
                              "curation_status": s.get("curation_status"), "weight_type": s.get("weight_type"),
                              "score_variants": s.get("n_variants"), "kind": size,
                              "score_rows": [{"effect_allele": r.get("effect_allele"),
                                              "other_allele": r.get("other_allele"),
                                              "weight": r.get("effect_weight")} for r in matched]}
                    if len(found) != 1:
                        why = reason if not found else "score lists the variant twice, both ways"
                        result.skip("comparison: " + why)
                        comparisons.append({**record, "outcome": "not_assessed", "reason": why})
                        continue
                    raw = found.pop()
                    record["raw_sign"] = raw
                    if orientation is None:
                        result.skip("comparison: " + unoriented)
                        comparisons.append({**record, "outcome": "not_assessed", "reason": unoriented})
                        continue
                    sign = raw * orientation
                    if single_answer:
                        comparisons.append({**record, "oriented_sign": sign, "outcome": "related",
                                            "reason": "single answer category: another contrast than the module's",
                                            "same_side": sign == effect.sign})
                        related[sign == effect.sign] += 1
                        continue
                    comparisons.append({**record, "oriented_sign": sign,
                                        "outcome": "agrees" if sign == effect.sign else "disagrees"})
                    result.n += 1
                    compared_effects[effect].append(sign == effect.sign)
                    by_size[size][0] += sign == effect.sign
                    by_size[size][1] += 1
                    if sign == effect.sign:
                        result.agreeing += 1
                    else:
                        result.disagreeing += 1
                        result.disagreements.append(comparisons[-1])
    no_score = sum(1 for e in effects if e.efo not in by_efo)
    listed = {(c["rsid"], c["chrom"], c["start"], c["effect_allele"], c["trait_efo_id"]) for c in comparisons}
    uncompared = [e for e in effects if e.efo in by_efo and e not in compared_effects]
    unlisted = sum(1 for e in uncompared if (e.rsid, e.chrom, e.start, e.effect_allele, e.efo) not in listed)
    if no_score:
        result.skip("effect: trait has no PGS Catalog score", no_score)
    if unlisted:
        result.skip("effect: variant in none of the trait's scores", unlisted)
    if len(uncompared) > unlisted:
        result.skip("effect: listed, but no score could be compared", len(uncompared) - unlisted)
    result.extra = {
        "effects": len(effects),
        "effects_compared": len(compared_effects),
        "effects_all_agree": sum(1 for v in compared_effects.values() if all(v)),
        "effects_all_disagree": sum(1 for v in compared_effects.values() if not any(v)),
        "effects_mixed": sum(1 for v in compared_effects.values() if any(v) and not all(v)),
        # Single-answer-category comparisons, outside n: how many fall on the module's side and on the other.
        "related": {"same_side": related[True], "other_side": related[False]},
        # Agreeing and compared, per score kind (CLUMPED_MAX_VARIANTS).
        "by_score_size": {k: {"agreeing": a, "n": n} for k, (a, n) in by_size.items()},
        # The effects every score listing them weights the other way: the first rows for a curator to read.
        "effects_against_every_score": sorted(
            ({"rsid": e.rsid, "chrom": e.chrom, "start": e.start, "effect_allele": e.effect_allele,
              "trait_efo_id": e.efo, "module_sign": e.sign, "scores": len(v)}
             for e, v in compared_effects.items() if not any(v)),
            key=lambda x: (-x["scores"], x["rsid"] or "")),
        "scores_read": sorted(set(scores_read)),
        # Every score row met, compared or not: raw sign, curated coding, outcome (for review, not truncated).
        "comparisons": comparisons,
    }
    return result
