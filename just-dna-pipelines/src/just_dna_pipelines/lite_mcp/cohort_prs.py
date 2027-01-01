"""A cohort's polygenic scores, side by side (RM20 part d; Anton, 2026-12-21: a cohort has the same parts as a sample,
its polygenic scores among them).

Scores come from two places beside each person's sample folder: the ones a PRS job scored for a cohort
(``module_prs.score_ids_cached``, one file per score id under ``prs_scores/``, each against the person's own
inferred superpopulation) and, for an id none of those holds, the row the previous interface saved
(``prs_results.json``). Each cell says which, so a reader never mixes a cohort scoring with an older one unawares.
Reading scores nothing: a missing cell stays empty until a job scores it.

Anton, 2026-12-22: "The prs must render with proper distribution charts like it did with just prs ui and vega, with by
trait distribution by default". So each cell carries what just-prs's chart draws (score, z-score, quality), the answer groups its scores by trait (``traits``: the curated concept, else the reported
trait), and `prs_chart` returns just-prs's own Vega-Lite spec for some of them (`just_prs.viz.plot_trait_scores`, the
PRS tab's chart), one series per person.
"""

from __future__ import annotations

import functools
import json
from collections import Counter
from pathlib import Path
from typing import Any, Literal, Mapping, Optional

import polars as pl
from just_prs.enrich import SUPERPOPULATION_LABELS
from just_prs.trait_summary import axis_aligned_rows, curated_group_axis, summarize_trait_rows
from just_prs.viz import build_prs_ai_prompt, plot_trait_scores
from pydantic import BaseModel, Field

from just_dna_pipelines.annotation.score_chart import none_below_zero, people_labels_in_rows
from just_dna_pipelines.annotation.age_risk import known_sexes
from just_dna_pipelines.lite_mcp import samples as sample_details
from just_dna_pipelines.lite_mcp.catalog import write_json
from just_dna_pipelines.lite_mcp.prs_catalog import curated_directions, distributions, heritability_rows, with_absolute_risk
from just_dna_pipelines.lite_mcp.prs_catalog import ABSOLUTE_RISK_BASIS

from just_dna_pipelines.annotation.module_prs import (
    NORMALIZED_PARQUET_NAME,
    SUPERPOPULATIONS,
    cached_score,
    score_trait_ids,
)
from just_dna_pipelines.ancestry.results import NOT_PREPARED
from just_dna_pipelines.annotation.resources import get_user_input_dir, get_user_output_dir
from just_dna_pipelines.input_formats import sample_file_for
from just_dna_pipelines.prs_files import DEFAULT_BASIS, PGS_ID_PATTERN, PRS_CHECKPOINT_FILENAME, PRS_SCORES_DIRNAME, ScoreBasis, readable_rows


#: The question's length limit, under the local model route's own (`just_dna_lite.local_llm.MAX_PROMPT_CHARS`, 16,000).
QUESTION_MAX_CHARS: int = 12_000


class PrsCell(BaseModel):
    """One person's result for one score."""

    percentile: Optional[float] = Field(None, description="Within the reference group; None when not computed")
    reliable: Optional[bool] = None
    caveat: str = ""
    match_rate: Optional[float] = Field(None, description="Share of the score's variants found in the file")
    ancestry: str = Field("", description="The reference group it was read against")
    source: Literal["cohort", "prs_tab", "not_for_species"] = Field(
        description="A cohort PRS job, or the old UI's PRS tab; `not_for_species` for a member whose species has no "
                    "polygenic scores: no number, `reason` says why")
    reason: str = Field("", description="Why this member has no score here; set when `source` is `not_for_species`")
    score: Optional[float] = Field(None, description="The raw polygenic score; None from a scoring before it was kept")
    z_score: Optional[float] = Field(None, description="Standard deviations from the reference group's mean")
    quality_label: str = Field("", description="just-prs's model quality for this person's file")
    axis_percentile: Optional[float] = Field(
        None, description="The percentile on the trait's own axis: turned round (100 - p) for a model that points the "
                          "other way, None for one the trait's middle percentile does not count")
    not_counted: str = Field("", description="Why the trait's middle percentile leaves this result out; empty when counted")


class CohortPrsScore(BaseModel):
    """One PGS Catalog score across the cohort's people."""

    pgs_id: str
    trait: str = ""
    concept: str = Field("", description="just-prs's curated concept label; empty when not curated")
    higher_percentile_means: str = Field("", description="just-prs's curated reading; empty unless resolved")
    curation_status: str = ""
    results: dict[str, Optional[PrsCell]] = Field(description="Per member sample id; None when not scored")


class CohortPrsTrait(BaseModel):
    """The scores of one trait, what one chart shows (the PRS tab's By trait view)."""

    label: str = Field(description="The curated concept, else the reported trait")
    pgs_ids: list[str]
    axis: str = Field("", description="What a higher percentile of the trait means (`more of a morning person`), which "
                                      "every counted model is turned towards; empty when no model's direction is reviewed")


class CohortPrs(BaseModel):
    members: list[str]
    not_ready: dict[str, str] = Field(default_factory=dict, description="Member → why it cannot be scored yet")
    not_for_species: dict[str, str] = Field(
        default_factory=dict, description="Member → why polygenic scores do not exist for its species; its cells "
                                          "carry the same reason and nothing saved for it is shown")
    scores: list[CohortPrsScore]
    traits: list[CohortPrsTrait] = Field(default_factory=list, description="The scores grouped by trait, by label")


def sample_dir(sample_id: str) -> Path:
    user, sample = sample_id.split("/", 1)
    return get_user_output_dir() / user / sample


def not_ready_reason(sample_id: str) -> Optional[str]:
    """Why the member has no result to show yet, or None when its file has been read (normalized)."""
    return None if (sample_dir(sample_id) / NORMALIZED_PARQUET_NAME).exists() else NOT_PREPARED


def cannot_run_reason(sample_id: str) -> Optional[str]:
    """Why no analysis can be started for the member, or None. A file on this machine that nothing has read yet is no
    reason: the job reads it first (`dagster_run.read_file_first`)."""
    user, _, sample = sample_id.partition("/")
    if not_ready_reason(sample_id) is None or sample_file_for(get_user_input_dir() / user, sample) is not None:
        return None
    return "its file is not on this machine: download it first"


def _checkpoint_rows(folder: Path) -> dict[str, dict]:
    path = folder / PRS_CHECKPOINT_FILENAME
    if not path.is_file():
        return {}
    rows = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(rows, list):
        return {}
    shown = readable_rows([r for r in rows if isinstance(r, dict)])
    return {str(r.get("pgs_id") or "").strip().upper(): r for r in shown}


def _number(value: object) -> Optional[float]:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _percentile(row: dict) -> Optional[float]:
    """A row's percentile. The PRS tab saves it as text ("43.2", empty for none), a cohort job as a number."""
    value = row.get("percentile")
    if isinstance(value, str):
        text = value.strip()
        return float(text) if text.replace(".", "", 1).isdigit() else None
    return _number(value)


def _match_share(row: dict, source: Literal["cohort", "prs_tab"]) -> Optional[float]:
    """The share (0 to 1) of the score's variants found. The PRS tab saves a percentage, a cohort job a share."""
    value = _number(row.get("match_rate"))
    return value / 100 if value is not None and source == "prs_tab" else value


#: just-prs writes a row's panel either as a superpopulation code or by its name ("European"); the reference
#: distributions are keyed by code, so a name looked up as written found nothing (just-dna-curation, 2026-12-23).
_CODE_OF_LABEL: dict[str, str] = {label.lower(): code for code, label in SUPERPOPULATION_LABELS.items()}


def _ancestry(row: dict) -> str:
    """A row's reference superpopulation as its code (`EUR`), whichever way the row wrote it."""
    value = str(row.get("ancestry") or row.get("reference_panel_ancestry") or "").strip()
    return _CODE_OF_LABEL.get(value.lower(), value.upper() if value.upper() in SUPERPOPULATION_LABELS else value)


def _cell(row: dict, source: Literal["cohort", "prs_tab"]) -> PrsCell:
    reliable = row.get("percentile_reliable")
    return PrsCell(percentile=_percentile(row), reliable=reliable if isinstance(reliable, bool) else None,
                   caveat=str(row.get("percentile_caveat") or ""), match_rate=_match_share(row, source),
                   ancestry=_ancestry(row), source=source, score=_number(row.get("score")),
                   z_score=_number(row.get("z_score")), quality_label=str(row.get("quality_label") or ""))


def _member_rows(members: list[str], basis: ScoreBasis = DEFAULT_BASIS) -> dict[str, dict[str, tuple[dict, Literal["cohort", "prs_tab"]]]]:
    """Per member, each score id's row and where it came from: a cohort job's first, else the PRS tab's
    (which holds results of the default reading only). For another *basis*, the results scored that way."""
    found: dict[str, dict[str, tuple[dict, Literal["cohort", "prs_tab"]]]] = {}
    for member in members:
        folder = sample_dir(member)
        rows: dict[str, tuple[dict, Literal["cohort", "prs_tab"]]] = {
            i: (r, "prs_tab") for i, r in (_checkpoint_rows(folder) if basis.is_default else {}).items()
            if PGS_ID_PATTERN.match(i)}
        folders = {basis.folder(folder), ScoreBasis(as_read=basis.as_read).folder(folder)}
        scored_ids = {p.stem for f in folders for p in f.glob("PGS*.json") if PGS_ID_PATTERN.match(p.stem)}
        rows.update({i: (r, "cohort") for i in sorted(scored_ids) if (r := cached_score(folder, i, basis)) is not None})
        found[member] = rows
    # The curation of today, not of the day of scoring: saved rows hold neither the axis nor which way a model points,
    # and without the two just-prs takes a trait's median over models that point opposite ways (2026-12-30).
    curated = curated_directions({i for rows in found.values() for i in rows})
    return {member: {i: ({**row, **curated.get(i, {})}, source) for i, (row, source) in rows.items()}
            for member, rows in found.items()}


def _on_axis(scores: list[CohortPrsScore], rows: dict[str, dict[str, tuple[dict, Literal["cohort", "prs_tab"]]]]) -> str:
    """Set each cell's place on the axis these scores of one trait share, by just-prs's own rule, and return what a
    higher percentile there means. One axis for everyone, whichever of the scores each person has."""
    cells = [(cell, {**rows[member][score.pgs_id][0], "percentile": cell.percentile}) for score in scores
             for member, cell in score.results.items() if cell is not None and cell.source != "not_for_species"]
    known = [row for _, row in cells]
    axis = curated_group_axis(known)
    for (cell, _), aligned in zip(cells, axis_aligned_rows(known)):
        cell.not_counted = str(aligned.get("axis_not_counted") or "")
        cell.axis_percentile = None if cell.not_counted else aligned["percentile"]
    return (axis["axis"] or axis["concept_label"]) if axis else ""


def cohort_prs(members: list[str], not_for_species: Optional[Mapping[str, str]] = None,
               basis: ScoreBasis = DEFAULT_BASIS) -> CohortPrs:
    """Every score any member has, each member's cell from a cohort job first, else from the PRS tab. A member in
    *not_for_species* (member to reason: its species has no polygenic scores) is not read at all, so a score saved
    for it while it was taken for human is not shown; each of its cells says the reason instead."""
    excluded = dict(not_for_species or {})
    scored = [m for m in members if m not in excluded]
    rows = _member_rows(scored, basis)
    # A score nobody has in the chosen reading is listed still, its cells empty, so it can be scored that way.
    listed = rows if basis.is_default else _member_rows(scored)
    ids = sorted({i for known in (rows, listed) for member_rows in known.values() for i in member_rows})
    scores = []
    for pgs_id in ids:
        known = [r[pgs_id] for r in (*rows.values(), *listed.values()) if pgs_id in r]
        described = next((row for row, source in known if source == "cohort"), known[0][0])
        concept = next((str(row.get("concept_label")) for row, _ in known if row.get("concept_label")), "")
        status = str(described.get("curation_status") or "")
        scores.append(CohortPrsScore(
            pgs_id=pgs_id,
            trait=str(described.get("trait_reported") or described.get("trait") or ""),
            concept=concept,
            higher_percentile_means=str(described.get("higher_percentile_means") or "") if status == "resolved" else "",
            curation_status=status,
            results={m: PrsCell(source="not_for_species", reason=excluded[m]) if m in excluded
                     else _cell(*rows[m][pgs_id]) if pgs_id in rows[m] else None for m in members},
        ))
    groups: dict[str, list[CohortPrsScore]] = {}
    for score in scores:
        groups.setdefault(score.concept or score.trait or score.pgs_id, []).append(score)
    traits = [CohortPrsTrait(label=label, pgs_ids=[s.pgs_id for s in group], axis=_on_axis(group, rows))
              for label, group in sorted(groups.items(), key=lambda kv: kv[0].lower())]
    not_ready = {m: r for m in scored if (r := not_ready_reason(m)) is not None}
    return CohortPrs(members=members, not_ready=not_ready, not_for_species=excluded, scores=scores, traits=traits)


class NotScored(ValueError):
    """The person has no saved result for the score asked about."""


def has_result(member: str, pgs_id: str, basis: ScoreBasis = DEFAULT_BASIS) -> bool:
    """Whether a result of this score is saved for the member in this reading."""
    return pgs_id in _member_rows([member], basis)[member]


def score_question(member: str, pgs_id: str, basis: ScoreBasis = DEFAULT_BASIS) -> str:
    """just-prs's own question about one person's saved result, the one the PRS tab asks an assistant, for the local
    model. The row is put into the units and names that question prints (a percentage, `trait`, `ancestry`): written
    as saved, 298 of 313 markers read "0.95%" and the trait "unknown". It names neither the person nor their file."""
    found = _member_rows([member], basis)[member].get(pgs_id)
    if found is None:
        raise NotScored(f"{member} has no result for {pgs_id}: score it first")
    row, source = found
    percentile, share, ancestry = _percentile(row), _match_share(row, source), _ancestry(row)
    score = _number(row.get("score"))
    group = SUPERPOPULATION_LABELS.get(ancestry, ancestry)
    asked = {k: v for k, v in row.items() if k not in ("genome_file", "vcf_name")} | {
        "trait": str(row.get("trait_reported") or row.get("trait") or row.get("concept_label") or pgs_id),
        "percentile": "" if percentile is None else f"{percentile:.1f}",
        "percentile_method": str(row.get("percentile_method") or "reference panel"),
        "match_rate": "" if share is None else f"{share * 100:.1f}",
        "score": "" if score is None else f"{score:.4g}",
        "ancestry": group,
    }
    lines = [build_prs_ai_prompt("score", row=asked, limit=QUESTION_MAX_CHARS)]
    if percentile is None:
        lines.append("There is no population percentile for this result. Say so, and do not estimate one.")
    elif group:
        lines.append(f"The percentile is a place among people of the {group} reference group, not a chance of anything.")
    if row.get("percentile_reliable") is False or row.get("percentile_caveat"):
        lines.append(f"This percentile is less reliable: {row.get('percentile_caveat') or 'no reason was recorded'}. "
                     "Say this in the verdict.")
    return "\n\n".join(lines)


class NothingToChart(ValueError):
    """No member has a score among the ids asked, or none of those ids has a reference distribution."""


def member_labels(members: list[str]) -> dict[str, str]:
    """Each member's name in a chart: its sample name, or its whole id where two members share one."""
    names = Counter(m.split("/", 1)[-1] for m in members)
    return {m: m.split("/", 1)[-1] if names[m.split("/", 1)[-1]] == 1 else m for m in members}


def _container_width(spec: dict[str, Any]) -> dict[str, Any]:
    """Let the chart take its container's width."""
    spec["width"] = "container"
    for key in ("vconcat", "hconcat"):
        for sub in spec.get(key, []):
            sub["width"] = "container"
    return spec


def prs_chart(members: list[str], pgs_ids: list[str], names: Optional[list[str]] = None,
              basis: ScoreBasis = DEFAULT_BASIS) -> dict[str, Any]:
    """just-prs's distribution chart of *pgs_ids* with each member's scores as their own series: the reference
    population's curves, then every scored person's position on each model. The superpopulation most members were
    read against is the one drawn first. Each series is named by *names* (one per member, in order: the names the
    UI shows), else by `member_labels`. NothingToChart when there is nothing to draw."""
    rows = _member_rows(members, basis)
    labels = dict(zip(members, names)) if names is not None else member_labels(members)
    wanted = set(pgs_ids)
    per_person = {labels[m]: [{**row, "pgs_id": i, "trait_reported": row.get("trait_reported") or row.get("trait") or ""}
                              for i, (row, _) in sorted(rows[m].items())
                              if i in wanted and _number(row.get("score")) is not None]
                  for m in members}
    per_person = {name: scored for name, scored in per_person.items() if scored}
    dist = distributions()
    if not per_person:
        raise NothingToChart(f"nothing to draw for {', '.join(sorted(wanted))}: no member has a score")
    ancestries = Counter(_ancestry(r) for scored in per_person.values() for r in scored if _ancestry(r))
    primary = ancestries.most_common(1)[0][0] if ancestries else "EUR"
    # just-prs draws the curves of the primary ancestry only, and raises for the whole chart when any requested id
    # has none there; a score the audit withheld (PGS002847) has none. Chart the ids that have one; none at all is
    # NothingToChart (Anton's machine, 2026-12-22: a 500 for a trait of 115 scores).
    drawn = set(dist.filter(pl.col("pgs_id").is_in(list(wanted)) & (pl.col("superpopulation") == primary))["pgs_id"])
    if not drawn:
        raise NothingToChart(f"nothing to draw for {', '.join(sorted(wanted))}: no reference distribution for "
                             f"{primary}")
    per_person = {name: [r for r in scored if r.get("pgs_id") in drawn] for name, scored in per_person.items()}
    per_person = {name: scored for name, scored in per_person.items() if scored}
    if not per_person:
        raise NothingToChart(f"nothing to draw for {', '.join(sorted(wanted))}: no member has a score with a "
                             f"reference distribution for {primary}")
    wanted = drawn
    first = next(iter(per_person))
    chart = plot_trait_scores(
        "", dist, user_results=per_person[first], ancestry=primary, ancestries=list(SUPERPOPULATIONS),
        default_visible_ancestries=sorted(set(ancestries) or {primary}), width=560, height=300, show_table=False,
        max_scores=max(25, len(wanted)), model_scope="usable", multi_user_results=per_person if len(per_person) > 1
        else None, sample_name=first, pgs_ids=sorted(wanted),
    )
    spec = chart.to_dict()
    people_labels_in_rows(spec)
    none_below_zero(spec)
    return _container_width(spec)


class Heritability(BaseModel):
    """How much of the differences between people of one group comes from common DNA variants, for a trait."""

    low: float = Field(description="The smallest estimate, a share from 0 to 1")
    high: float = Field(description="The largest; the same as `low` where there is one estimate")
    group: str = Field(description="The people studied, in words (European)")
    trait: str = Field("", description="The trait as the source names it")
    sources: list[str] = Field(default_factory=list)
    uncertain: bool = Field(False, description="The source marks every estimate here as of low confidence")


class PersonTraitSummary(BaseModel):
    """One person's summary cards for one trait's scores, as the PRS tab's trait report shows them
    (`just_prs.trait_summary.summarize_trait_rows` over the High and Moderate models)."""
    member: str
    label: str
    ancestry: str
    n_models: int = Field(description="Models of the trait this person has a score for")
    n_counted: int = Field(description="Models the median is over: of the chosen quality, and where the "
                                       "trait's direction is reviewed, only the reviewed ones")
    median_percentile: Optional[float]
    spread: Optional[float] = Field(description="Standard deviation of the counted percentiles, in percentile points")
    most_reliable: Optional[str] = Field(description="The PGS id ranked first by quality")
    most_reliable_percentile: Optional[float]
    absolute_risk: str
    absolute_risk_basis: str = Field("", description="What the absolute risk counts, of whom and where, or why "
                                     "none is shown; empty when nothing is known")
    signal: str
    consistency: str
    not_counted: list[dict[str, str]] = Field(default_factory=list, description="Models listed but not counted, with why")
    axis: str = Field("", description="What a higher median means; empty when no model's direction is reviewed")
    turned: list[str] = Field(default_factory=list, description="Counted models that point the other way, turned round")
    heritability: Optional[Heritability] = Field(None, description="For the person's reference group; None when no "
                                                 "estimate is known for it")


class TraitSummary(BaseModel):
    pgs_ids: list[str]
    people: list[PersonTraitSummary]
    not_for_species: dict[str, str] = Field(
        default_factory=dict, description="Member → why it has no summary: polygenic scores do not exist for its species")


#: Which score models the summary counts, as the PRS tab offers: rated High only, High or Moderate (its default), every
#: one that read at least half of its variants, or all.
ModelScope = Literal["high_quality", "high_moderate", "usable", "all"]


def trait_heritability(pgs_ids: list[str], ancestries: set[str]) -> dict[str, Heritability]:
    """The trait's heritability per reference group, for the catalog trait most of these scores name that has an
    estimate. On the liability scale alone, as just-prs shows it: an observed-scale figure of a disease depends on how
    many cases the study took in."""
    named = Counter(t for ids in score_trait_ids(pgs_ids).values() for t in ids)
    for trait_id, _ in named.most_common():
        found: dict[str, list[dict]] = {}
        for row in heritability_rows([trait_id]):
            share = _number(row.get("h2_liability"))
            if share is not None and 0 <= share <= 1 and row.get("ancestry") in ancestries:
                found.setdefault(row["ancestry"], []).append({**row, "share": share})
        if found:
            return {code: Heritability(
                low=min(r["share"] for r in rows), high=max(r["share"] for r in rows),
                group=SUPERPOPULATION_LABELS.get(code, code), trait=str(rows[0].get("trait_label") or ""),
                sources=sorted({str(r.get("source_detail") or r.get("source") or "") for r in rows} - {""}),
                uncertain=all(r.get("confidence") == "low" for r in rows)) for code, rows in found.items()}
    return {}


def remove_scores(folder: Path, pgs_ids: list[str]) -> set[str]:
    """Take these scores' saved results out of a sample's folder, in every way they were read, and return the ids that
    had one. The genome and the reports written with them stay; a score taken out can be computed again."""
    removed: set[str] = set()
    for pgs_id in pgs_ids:
        for saved in (folder / PRS_SCORES_DIRNAME).rglob(f"{pgs_id}.json"):
            saved.unlink(missing_ok=True)
            removed.add(pgs_id)
    path = folder / PRS_CHECKPOINT_FILENAME
    rows = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None
    if isinstance(rows, list):
        gone = [r for r in rows if isinstance(r, dict) and str(r.get("pgs_id") or "").strip().upper() in pgs_ids]
        if gone:
            write_json(path, [r for r in rows if r not in gone])
            removed.update(str(r["pgs_id"]).strip().upper() for r in gone)
    return removed


def trait_summary(members: list[str], pgs_ids: list[str], names: Optional[list[str]] = None,
                  basis: ScoreBasis = DEFAULT_BASIS, models: ModelScope = "high_moderate") -> TraitSummary:
    """Each member's summary of these scores (usually one trait's), from the rows the chart draws."""
    labels = dict(zip(members, names)) if names is not None else member_labels(members)
    rows = _member_rows(members, basis)
    wanted = set(pgs_ids)
    people = []
    sexes = functools.cache(lambda: dict(zip(members, known_sexes([sample_dir(m) for m in members], sample_details))))
    heritable = trait_heritability(sorted(wanted), {a for kept in rows.values() for i, (r, _) in kept.items()
                                                    if i in wanted and (a := _ancestry(r))})
    for member in members:
        scored = [dict(row) for i, (row, _) in sorted(rows[member].items()) if i in wanted]
        ancestry = Counter(a for r in scored if (a := _ancestry(r))).most_common(1)
        primary = ancestry[0][0] if ancestry else "EUR"
        scored = with_absolute_risk(scored, lambda m=member: sexes()[m], primary)
        stats = summarize_trait_rows(scored, model_scope=models, selected_ancestry=primary)
        best = stats.best_row or {}
        people.append(PersonTraitSummary(
            member=member, label=labels[member], ancestry=primary, n_models=len(scored),
            n_counted=stats.n_scoped, median_percentile=stats.median_pct, spread=stats.std_pct,
            most_reliable=best.get("pgs_id"), most_reliable_percentile=stats.best_model_pctl,
            absolute_risk=stats.absolute_risk,
            absolute_risk_basis="; ".join(dict.fromkeys(r[ABSOLUTE_RISK_BASIS] for r in scored if r.get(ABSOLUTE_RISK_BASIS))),
            signal=stats.overall_signal, consistency=stats.consistency,
            not_counted=stats.not_counted, axis=stats.curated_axis or stats.curated_concept, turned=stats.flipped_ids,
            heritability=heritable.get(primary),
        ))
    return TraitSummary(pgs_ids=sorted(wanted), people=people)
