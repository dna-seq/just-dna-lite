"""Running the ancestry models on one sample (`run_models`) and keeping what they said beside it.

Every model reads the sample's ``user_vcf_normalized.parquet``, never the raw VCF. A model's answer is one of
two things: ``computed``, with its result, or ``not_assessed``, with the reason; never silence. A computed
answer is kept in ``ancestry.json`` and reused while the normalized file and the model's version stay the same.
"""

import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional, Sequence

import numpy as np
from eliot import start_action

from just_dna_pipelines.ancestry import ancient, european, fine, mixture, neanderthal
from just_dna_pipelines.ancestry.artefacts import (
    ArtefactMismatch,
    FetchFailed,
    NotInstalled,
    fetch,
    is_downloadable,
    is_installed,
    not_installed_reason,
    verified_path,
    with_required_models,
)
from just_dna_pipelines.ancestry.models import (
    ANCIENT_EDGE_NOTE,
    ANCIENT_MIXTURE,
    ANCIENT_OUTSIDE_REASON,
    ANCIENT_READING,
    BROAD_GROUPS,
    EUROPEAN_CLASS_LABELS,
    EUROPEAN_POPULATION,
    GNOMAD_REGIONS,
    FINE_POPULATION,
    GNOMAD_MIXTURE,
    MIXTURE_READING,
    MODELS,
    NEANDERTHAL_COMPARISON,
    NEANDERTHAL_READING,
    NEANDERTHAL_SHARE,
    NOT_CLOSE_READING,
    SUPERPOPULATION,
    AncestryModel,
    european_confidence_reading,
    european_confidence_words,
    european_reading,
    get_model,
    group_name,
    group_short_name,
)
from just_dna_pipelines.ancestry.results import (
    ModelRecord,
    RecordStatus,
    continental_call,
    inputs_current,
    is_current,
    record_digest,
    normalized_key,
    read_records,
    write_record,
)
from just_dna_pipelines.annotation.builds import build_refusal, read_parquet_build
from just_dna_pipelines.sample_ancestry import MIN_ANCESTRY_CONFIDENCE, NORMALIZED_PARQUET_NAME, sample_ancestry
from just_dna_pipelines.species import capability_refusal

#: Bootstrap draws behind the gnomAD mixture's intervals (5 Mb blocks; 8 to 17 minutes a genome).
BOOTSTRAP_REPLICATES = 100
#: Below this many markers read, no mixture is given. Chosen, not measured: the simulations and both real
#: genomes read 120,000 markers or more, and nothing is known of the estimate's error on a few thousand.
MIN_MIXTURE_MARKERS = 5_000
#: The ancient mixture's European gate (docs/ANCESTRY.md, "The European gate"; measured with
#: `scripts/ancestry/european_gate_measure.py` on 254 present-day Europeans read from whole genomes and on
#: simulated children, grandchildren and great-grandchildren of a European and a person of 29 other groups).
#: gnomAD's groups that are not European or next to Europe: the sample's shares of these may sum to at most
#: `MAX_OUTSIDE_EUROPE_SHARE`. The largest sum among the Europeans was 0.123 (a Russian; gnomAD has no eastern
#: European group and reads Russians as 3 to 12 % East Asian-like), the smallest among children of a European
#: and an African, East Asian, South Asian, Oceanian or Indigenous American person 0.35, among their
#: grandchildren 0.16.
OUTSIDE_EUROPE_GROUPS: tuple[str, ...] = ("afr", "amr", "eas", "sas")
MAX_OUTSIDE_EUROPE_SHARE: float = 0.13
#: gnomAD's Middle Eastern group is next to Europe: southern Europeans carry up to 0.27 of it (Sardinians,
#: Tuscans), children of a European and a Druze or Bedouin person 0.33 or more. Above this, no answer.
NEAR_EUROPE_GROUP: str = "mid"
MAX_NEAR_EUROPE_SHARE: float = 0.30
#: Below this many sites read, no ancient mixture is given. Chosen, not measured: the fewest sites the model
#: was measured on is about 92,000 (array-genotyped people), and its distance check is not known on fewer.
MIN_ANCIENT_SITES = 50_000
#: Below this many sites read, no Neanderthal share is given. Chosen, not measured: at half the panel the error of
#: one genome is already about 0.5 percentage points, a quarter of the number itself.
MIN_NEANDERTHAL_SITES = 90_000


@dataclass(frozen=True)
class Outcome:
    """What one model said: a result, or why there is none."""

    status: RecordStatus
    reason: str = ""
    result: Optional[dict[str, Any]] = None


Runner = Callable[[Path, bool], Outcome]


def _has_intervals(result: Optional[dict[str, Any]]) -> bool:
    return bool(result and result.get("intervals"))


# --- the three models --------------------------------------------------------------------------


def run_superpopulation(sample_dir: Path, intervals: bool) -> Outcome:
    """Today's continental call: `sample_ancestry` itself (cached in ``sample_ancestry.json``), reshaped."""
    record = sample_ancestry(sample_dir)
    code = ((record or {}).get("superpopulation") or "").strip().upper()
    if not code or code == "UNKNOWN":
        return Outcome("not_assessed", "No continental group could be called for this file. It covers too little of "
                                       "the genome, or it leaves out the places where the person matches the "
                                       "reference, or the reference panels could not be read.")
    confidence = float((record or {}).get("confidence") or 0.0)
    return Outcome("computed", result={
        "ranked": [{"label": code, "name": group_name(SUPERPOPULATION, code),
                    "short_name": group_short_name(SUPERPOPULATION, code), "probability": round(confidence, 4)}],
        "broad_group": code,
        "broad_group_name": group_name(SUPERPOPULATION, code),
        # This model measures no distance to the panel; it does not say whether the genome is close to it.
        "distance": None,
        "close_to_panel": None,
        "confident": confidence >= MIN_ANCESTRY_CONFIDENCE,
        "note": "" if confidence >= MIN_ANCESTRY_CONFIDENCE else (
            f"The call's confidence ({confidence:.2f}) is under {MIN_ANCESTRY_CONFIDENCE}, so the reports do not use it."),
    })


def fine_result(prediction: fine.FinePrediction, dosage: fine.PanelDosage, threshold: float) -> dict[str, Any]:
    """A placement as the result a reader is served."""
    ranked = [
        {"label": label, "name": group_name(FINE_POPULATION, label),
         "short_name": group_short_name(FINE_POPULATION, label), "probability": round(probability, 4)}
        for label, probability in prediction.ranked[: fine.MAX_REPORTED_LABELS]
        if probability >= fine.MIN_REPORTED_PROBABILITY
    ]
    broad_names = {group.id: group.name for group in BROAD_GROUPS}
    broad = sorted(prediction.broad.items(), key=lambda item: (-item[1], item[0]))
    return {
        "ranked": ranked,
        "broad_group": broad[0][0],
        "broad_group_name": broad_names.get(broad[0][0], broad[0][0]),
        "broad_groups": [
            {"group": group, "name": broad_names.get(group, group), "probability": round(probability, 4)}
            for group, probability in broad if probability >= fine.MIN_REPORTED_PROBABILITY
        ],
        "distance": round(prediction.distance, 2),
        "distance_threshold": threshold,
        "close_to_panel": prediction.close_to_panel,
        "note": "" if prediction.close_to_panel else NOT_CLOSE_READING,
        "sites": {
            "panel": dosage.n_panel, "used": dosage.n_used, "observed": dosage.n_observed,
            "absent_read_as_reference": dosage.n_absent_as_reference, "unusable": dosage.n_unusable,
        },
    }


def run_fine_population(sample_dir: Path, intervals: bool) -> Outcome:
    panel = fine.load_panel()
    model = fine.load_fine_model(verified_path(FINE_POPULATION, FINE_POPULATION.artefacts[0]))
    fine.check_model_fits_panel(model, panel)
    dosage = fine.read_panel_dosage(sample_dir / NORMALIZED_PARQUET_NAME, panel)
    coverage = dosage.n_used / dosage.n_panel
    if coverage < fine.MIN_SITE_COVERAGE:
        why = "" if dosage.whole_genome else (
            " The file lists too few of them to be a whole genome, so a position it does not list was not "
            "read as matching the reference.")
        return Outcome("not_assessed", (
            f"Only {dosage.n_used:,} of the panel's {dosage.n_panel:,} sites ({coverage:.0%}) could be read from "
            f"this file; the placement needs {fine.MIN_SITE_COVERAGE:.0%}.{why}"))
    if dosage.reference_share < fine.MIN_REFERENCE_SHARE:
        return Outcome("not_assessed", (
            f"Almost every one of the {dosage.n_used:,} sites this file shows is one where the person differs from the "
            f"reference genome, and the file does not say what the sites it leaves out are. Those sites alone would "
            f"point to a wrong population, so no placement is made."))
    prediction = fine.classify(model, fine.project_dosage(panel.pca, dosage.dosage, model.dim))
    return Outcome("computed", result=fine_result(prediction, dosage, model.distance_threshold))


def coarse_shares(model: AncestryModel, estimate: mixture.Estimate) -> list[dict[str, Any]]:
    """The mixture's continental view, largest first: the groups that share a `region` in the registry added
    into one entry, every group without a region an entry of its own.

    A summed entry's interval is the 2.5th and 97.5th percentile of the bootstrap draws summed per draw. Adding
    the groups' own interval ends would be too wide: within one continent a draw that gives one group more
    gives another less, and the sum moves far less than its parts.
    """
    region_of = {group.id: group.region for group in model.groups}
    named = {group.id: group for group in (*GNOMAD_REGIONS, *model.groups)}
    members: dict[str, list[int]] = {}
    for index, group in enumerate(estimate.groups):
        members.setdefault(region_of.get(group) or group, []).append(index)
    draws = estimate.bootstrap_draws
    entries = []
    for key, indexes in members.items():
        low = high = None
        if draws is not None:
            summed = draws[:, indexes].sum(axis=1)
            low, high = round(float(np.quantile(summed, 0.025)), 4), round(float(np.quantile(summed, 0.975)), 4)
        entries.append({
            "id": key, "name": named[key].name if key in named else key,
            "short_name": named[key].short_name if key in named else key,
            "share": round(sum(estimate.proportions[i] for i in indexes), 4), "low": low, "high": high,
            "members": [estimate.groups[i] for i in indexes],
        })
    return sorted(entries, key=lambda row: (-row["share"], row["id"]))


def mixture_result(found: mixture.SampleEstimate) -> dict[str, Any]:
    """A mixture as the result a reader is served, largest share first."""
    estimate = found.estimate
    shares = sorted(
        (
            {"group": group, "name": group_name(GNOMAD_MIXTURE, group),
             "short_name": group_short_name(GNOMAD_MIXTURE, group), "share": round(share, 4),
             "low": None if low is None else round(low, 4), "high": None if high is None else round(high, 4)}
            for group, share, low, high in zip(estimate.groups, estimate.proportions, estimate.bootstrap_low,
                                               estimate.bootstrap_high, strict=True)
        ),
        key=lambda row: (-row["share"], row["group"]),
    )
    status = found.marker_status
    return {
        "shares": shares,
        "coarse_shares": coarse_shares(GNOMAD_MIXTURE, estimate),
        "markers": {
            "in_table": found.markers_in_table, "used": estimate.markers_used, "called": status.get("called", 0),
            "restored": status.get("restored", 0), "absent": status.get("absent", 0),
            "unreadable": status.get("unreadable", 0),
            # Whether restoration ran with the hard-region mask (None: nothing was restored, so none applies),
            # and the markers the file calls inside it, left out as the absent ones there are.
            "hard_region_mask": found.hard_region_mask,
            "left_out_in_hard_regions": found.left_out_in_hard_regions,
        },
        "absent_read_as": estimate.mode,
        "intervals": estimate.bootstrap_low[0] is not None,
        "converged": estimate.converged,
        "note": found.note,
        "reading": MIXTURE_READING,
    }


def run_gnomad_mixture(sample_dir: Path, intervals: bool) -> Outcome:
    markers = verified_path(GNOMAD_MIXTURE, GNOMAD_MIXTURE.artefacts[0])
    groups = tuple(group.id for group in GNOMAD_MIXTURE.groups)
    try:
        found = mixture.estimate_sample(markers, sample_dir / NORMALIZED_PARQUET_NAME, groups,
                                        bootstrap=BOOTSTRAP_REPLICATES if intervals else 0)
    except mixture.TooFewMarkers as exc:  # the file's own limit, an answer and not a failure
        return Outcome("not_assessed", f"This file shows too few of the markers: {exc}.")
    if found.estimate.markers_used < MIN_MIXTURE_MARKERS:
        return Outcome("not_assessed", (
            f"Only {found.estimate.markers_used:,} of the {found.markers_in_table:,} markers could be read from "
            f"this file; no mixture is given under {MIN_MIXTURE_MARKERS:,}."))
    return Outcome("computed", result=mixture_result(found))


def ancient_markers(found: ancient.SampleEstimate) -> dict[str, Any]:
    status = found.marker_status
    return {
        "in_table": found.sites_in_panel, "used": 0 if found.fit is None else found.fit.sites,
        "called": status.get("called", 0), "restored": status.get("restored", 0), "absent": status.get("absent", 0),
        "unreadable": status.get("unreadable", 0),
        "hard_region_mask": found.hard_region_mask if found.restoration_enabled else None,
        "left_out_in_hard_regions": found.left_out_in_hard_regions,
    }


def ancient_result(found: ancient.SampleEstimate) -> dict[str, Any]:
    """An ancient mixture as the result a reader is served, largest share first. Call it for a fit that is not
    ``outside``: for that one no shares are served (`run_ancient_mixture`)."""
    fit = found.fit
    shares = sorted(
        (
            {"group": source, "name": group_name(ANCIENT_MIXTURE, source),
             "short_name": group_short_name(ANCIENT_MIXTURE, source), "share": round(float(share), 4),
             "low": round(float(low), 4), "high": round(float(high), 4)}
            for source, share, low, high in zip(found.sources, fit.q, fit.low, fit.high, strict=True)
        ),
        key=lambda row: (-row["share"], row["group"]),
    )
    notes = [ANCIENT_EDGE_NOTE] if found.verdict == "edge" else []
    if not found.hard_region_mask:
        notes.append(mixture.no_mask_note(found.hard_regions_reason)
                     + " The check that this model applies is sensitive to such readings.")
    return {
        "shares": shares,
        "markers": ancient_markers(found),
        "absent_read_as": "restore",
        "intervals": True,
        "fit": found.verdict,
        "distance": round(fit.distance, 4),
        "distance_limit": ancient.DISTANCE_LIMIT,
        "heterozygosity_excess": round(fit.het_excess, 4),
        "note": " ".join(notes),
        "reading": ANCIENT_READING,
    }


@dataclass(frozen=True)
class EuropeanGate:
    """Whether the ancient mixture may answer for a sample, by the gnomAD mixture's stored answer for it."""

    passed: bool
    reason: str = ""
    result: Optional[dict[str, Any]] = None


#: Why the ancient mixture refuses a genome the gnomAD mixture does not read as European.
ANCIENT_GATE_WHY = ("its three sources cannot describe that part, and its own check does not notice a person whose "
                    "parents have different ancestries.")
#: Why the European population model refuses one.
EUROPEAN_GATE_WHY = ("every group it knows is European, so it would name one of them, with a probability, for a "
                     "person from anywhere.")


def outside_europe_shares(shares: dict[str, float]) -> tuple[float, float]:
    """From a gnomAD mixture's shares by group: the sum over the groups from outside Europe and its
    neighbourhood, and the Middle Eastern share."""
    return sum(shares.get(group, 0.0) for group in OUTSIDE_EUROPE_GROUPS), shares.get(NEAR_EUROPE_GROUP, 0.0)


def reads_as_european(shares: dict[str, float]) -> bool:
    """The European gate's rule on a gnomAD mixture's shares (`european_gate` applies it to a sample's stored
    answer; the measurements apply it to reference people's fits)."""
    outside, near = outside_europe_shares(shares)
    return outside <= MAX_OUTSIDE_EUROPE_SHARE and near <= MAX_NEAR_EUROPE_SHARE


def european_gate(sample_dir: Path, why: str = ANCIENT_GATE_WHY) -> EuropeanGate:
    """The gate of every model that describes European ancestry only (the ancient mixture and the European
    population model; one gate, `why` being each model's own reason): the sample's current `gnomad_mixture`
    answer must read it as European.

    The model's own distance cannot see a person whose parents come from two populations
    (`ancient.distance_from_model`), so a child of a European and an East Asian parent passed it and was served
    three shares. The gnomAD mixture reads such a person as half of each, whoever their parents are. The gate
    passes when the shares of gnomAD's groups from outside Europe and its neighbourhood (`OUTSIDE_EUROPE_GROUPS`)
    sum to at most `MAX_OUTSIDE_EUROPE_SHARE` and its Middle Eastern share is at most `MAX_NEAR_EUROPE_SHARE`.
    Without a current gnomAD answer read with absent positions restored, nothing is known and nothing is
    given: the reason names the model to run first. **It is not complete**: it cannot refuse a grandchild of a
    Middle Eastern or Caucasian person without refusing Sardinians, nor one of a Puerto Rican without refusing
    Russians; the model's caveats say so.
    """
    gnomad = get_model(GNOMAD_MIXTURE.id)
    record = read_records(sample_dir).get(gnomad.id)
    key = normalized_key(sample_dir)
    if record is None or not is_current(record, gnomad, key) or record.status != "computed" or not record.result:
        why = "has no answer for this file yet" if record is None or not is_current(record, gnomad, key) else (
            f"gave no answer for this file ({record.reason})")
        return EuropeanGate(False, (
            f"This model answers only for a genome that \"{gnomad.title}\" (`{gnomad.id}`) reads as European, "
            f"and that model {why}. Run `{gnomad.id}` first."))
    shares = {row["group"]: float(row["share"]) for row in record.result.get("shares", [])}
    outside = {group: shares.get(group, 0.0) for group in OUTSIDE_EUROPE_GROUPS}
    total, near = outside_europe_shares(shares)
    result = {"model": gnomad.id, "model_version": record.model_version, "outside_europe_share": round(total, 4),
              "limit": MAX_OUTSIDE_EUROPE_SHARE, "groups": list(OUTSIDE_EUROPE_GROUPS),
              "near_europe_share": round(near, 4), "near_europe_limit": MAX_NEAR_EUROPE_SHARE,
              "near_europe_group": NEAR_EUROPE_GROUP}
    if record.result.get("absent_read_as") != "restore":
        return EuropeanGate(False, (
            f"This model answers only for a genome that \"{gnomad.title}\" reads as European, and for this file "
            "that model could read only the positions the file lists, which is not enough to say so."), result)
    if total > MAX_OUTSIDE_EUROPE_SHARE:
        named = ", ".join(f"{group_short_name(gnomad, g)} {s:.0%}" for g, s in sorted(outside.items(), key=lambda i: -i[1])
                          if s >= 0.005)
        return EuropeanGate(False, (
            f"This model describes European ancestry only. \"{gnomad.title}\" reads {total:.0%} of this genome "
            f"as like groups from outside Europe ({named}), and this model answers up to "
            f"{MAX_OUTSIDE_EUROPE_SHARE:.0%}: {why}"), result)
    if near > MAX_NEAR_EUROPE_SHARE:
        return EuropeanGate(False, (
            f"This model describes European ancestry only. \"{gnomad.title}\" reads {near:.0%} of this genome "
            f"as like its {group_short_name(gnomad, NEAR_EUROPE_GROUP)} group, and this model answers up to "
            f"{MAX_NEAR_EUROPE_SHARE:.0%} (southern Europeans reach 27 %): {why}"), result)
    if not reads_as_european(shares):  # the two limits above are the rule; this cannot differ from them
        raise AssertionError("the European gate's rule and its reasons disagree")
    return EuropeanGate(True, result=result)


def run_ancient_mixture(sample_dir: Path, intervals: bool) -> Outcome:
    """The three ancient sources. Its intervals are cheap and always computed, whatever `intervals` asks.

    No answer where the file's absent positions cannot be read as reference (only a biased estimate could be
    made and the check that the model applies could not run), where too few sites are read, and where the
    genome lies ``outside`` the model: the shares are then not served, only the fit and its distance.
    """
    panel = verified_path(ANCIENT_MIXTURE, ANCIENT_MIXTURE.artefacts[0])
    gate = european_gate(sample_dir)
    if not gate.passed:
        return Outcome("not_assessed", gate.reason, None if gate.result is None else {"gate": gate.result})
    found = ancient.estimate_sample(panel, sample_dir / NORMALIZED_PARQUET_NAME, min_sites=MIN_ANCIENT_SITES)
    if not found.restoration_enabled:
        return Outcome("not_assessed", (
            "This model needs to know at every site whether the genome matches the reference, and a position "
            f"this file does not list cannot be read that way ({found.restoration}). From the listed positions "
            "alone only a biased estimate could be made, and the check that the model applies could not run."))
    if found.fit is None:
        return Outcome("not_assessed", (
            f"Only {found.sites_read:,} of the panel's {found.sites_in_panel:,} sites could be read from this "
            f"file; no mixture is given under {MIN_ANCIENT_SITES:,}."))
    if found.verdict == "outside":
        return Outcome(
            "not_assessed",
            f"{ANCIENT_OUTSIDE_REASON} (Distance from the model {found.fit.distance:.3f}; shares are given up to "
            f"{ancient.DISTANCE_LIMIT}.)",
            {"fit": "outside", "distance": round(found.fit.distance, 4), "distance_limit": ancient.DISTANCE_LIMIT,
             "heterozygosity_excess": round(found.fit.het_excess, 4), "markers": ancient_markers(found),
             "gate": gate.result},
        )
    return Outcome("computed", result={**ancient_result(found), "gate": gate.result})


def continental_gate(sample_dir: Path) -> EuropeanGate:
    """The European model's first gate: the sample's current `superpopulation` answer must name the European
    group with the confidence the reports require (`MIN_ANCESTRY_CONFIDENCE`, the call's own `confident`).

    The model's classes are all European, so any genome gets one of them; a person from elsewhere would be
    told the nearest European group with a probability. Without a current continental answer nothing is known
    and nothing is given: the reason names the model to run first (a run does that by itself, `requires`).
    """
    continental = get_model(SUPERPOPULATION.id)
    record = read_records(sample_dir).get(continental.id)
    current = record is not None and is_current(record, continental, normalized_key(sample_dir))
    only = "This model tells European reference groups apart and answers only for a genome whose continental group is European"
    if record is None or not current or record.status != "computed" or not record.result:
        why = "has no answer for this file yet" if record is None or not current else (
            f"gave no answer for this file ({record.reason})")
        return EuropeanGate(False, f"{only}, and \"{continental.title}\" (`{continental.id}`) {why}. Run "
                                   f"`{continental.id}` first.")
    group, confident = continental_call(record)
    probability = float((record.result.get("ranked") or [{}])[0].get("probability") or 0.0)
    result = {"model": continental.id, "model_version": record.model_version, "broad_group": group,
              "confidence": probability, "confidence_required": MIN_ANCESTRY_CONFIDENCE}
    if group != "EUR":
        return EuropeanGate(False, (
            f"{only}. The continental group of this genome is {group_name(continental, group)}, so it has no "
            f"answer here; \"{FINE_POPULATION.title}\" is the population model for it."), result)
    if not confident:
        return EuropeanGate(False, (
            f"{only}. This genome's continental call is European with a confidence of {probability:.2f}, under "
            f"the {MIN_ANCESTRY_CONFIDENCE} the app requires before it uses the call, so no answer is given."), result)
    return EuropeanGate(True, result=result)


def european_result(model: european.EuropeanModel, sample: european.SampleCopies, prediction: european.Prediction,
                    gate: EuropeanGate) -> dict[str, Any]:
    """The European model's answer as a reader is served it: the groups from the most probable down, how far
    a lead of that probability was right when measured (`confidence_words`), and the `reading`: who else is
    placed in the leading group, that a lead under 0.7 is weak, and that one group is named, never a mixture."""
    labelled = [(EUROPEAN_CLASS_LABELS.get(name, name), probability) for name, probability in prediction.ranked]
    ranked = [
        {"label": label, "name": group_name(EUROPEAN_POPULATION, label),
         "short_name": group_short_name(EUROPEAN_POPULATION, label), "probability": round(probability, 4)}
        for label, probability in labelled if probability >= european.MIN_REPORTED_PROBABILITY
    ]
    status = sample.marker_status
    notes = []
    share = prediction.sites_read / model.n_sites
    if share < european.FULL_READING_SHARE:
        notes.append(
            f"Only {share:.0%} of the model's positions could be read from this file; a whole genome reads about "
            "95 %. The probabilities are then flatter than a full reading gives: in our test a leading 0.69 read "
            "0.59 to 0.66 with 86 % read and 0.53 to 0.60 with 76 %.")
    return {
        "ranked": ranked,
        "broad_group": "EUR",
        "broad_group_name": group_name(SUPERPOPULATION, "EUR"),
        # This model measures no distance to its reference people; the continental gate stands in front of it.
        "distance": None,
        "close_to_panel": None,
        "confidence_words": european_confidence_words(labelled[0][1]),
        "confidence_reading": european_confidence_reading(labelled[0][1]),
        "reading": european_reading(labelled[0][0], labelled[0][1]),
        "note": " ".join(notes),
        "sites": {
            "panel": model.n_sites, "used": prediction.sites_read, "observed": status.get("called", 0),
            "absent_read_as_reference": status.get("restored", 0),
            "unusable": model.n_sites - prediction.sites_read,
            "hard_region_mask": sample.hard_region_mask,
            "left_out_in_hard_regions": sample.left_out_in_hard_regions,
            "required": european_site_floor(model),
        },
        "absent_read_as": "restore",
        "gate": gate.result,
    }


def european_site_floor(model: european.EuropeanModel) -> int:
    """The fewest sites read at which the European model answers (`european.MIN_SITE_SHARE` of its sites)."""
    return int(np.ceil(european.MIN_SITE_SHARE * model.n_sites))


def run_european_population(sample_dir: Path, intervals: bool) -> Outcome:
    """The nearest European reference group, behind its gates, each a ``not_assessed`` with its reason: the
    continental call is European and confident (`continental_gate`); the gnomAD mixture reads the genome as
    European (`european_gate`, the ancient mixture's own gate: the continental call has five groups and no
    Middle Eastern one, so a Levantine genome is called European there, and a child of a European and another
    parent can be too); the file's absent positions can be read as reference (restoration's own verdict: a
    chip, an exome, a lifted file, a gVCF and a file of unknown build are refused there, never by a second rule
    here); the map of hard-to-read regions was applied; and enough of the model's sites are read
    (`european.MIN_SITE_SHARE`, measured)."""
    path = verified_path(EUROPEAN_POPULATION, EUROPEAN_POPULATION.artefacts[0])
    continental = continental_gate(sample_dir)
    if not continental.passed:
        return Outcome("not_assessed", continental.reason,
                       None if continental.result is None else {"gate": continental.result})
    mixed = european_gate(sample_dir, EUROPEAN_GATE_WHY)
    gate = EuropeanGate(mixed.passed, mixed.reason, {**(continental.result or {}), "mixture": mixed.result})
    if not gate.passed:
        return Outcome("not_assessed", gate.reason, {"gate": gate.result})
    model = european.load_model(path)
    sample = european.read_sample(model, sample_dir / NORMALIZED_PARQUET_NAME)
    if not sample.restoration_enabled or sample.copies is None:
        return Outcome("not_assessed", (
            "This model needs to know at each of its positions whether the genome matches the reference, and a "
            f"position this file does not list cannot be read that way ({sample.restoration}). The positions a "
            "file lists are the ones where it differs from the reference, so an answer from those alone would "
            "be wrong, and none is given. It needs a whole genome on GRCh38."), {"gate": gate.result})
    if not sample.hard_region_mask:
        return Outcome("not_assessed", (
            f"The map of regions that are hard to read could not be loaded ({sample.hard_regions_reason}). This "
            "model leaves the positions inside such regions out, and what it answers with them left in was not "
            "measured, so no answer is given. Run it again when this machine is online."), {"gate": gate.result})
    floor = european_site_floor(model)
    if sample.sites_read < floor:
        return Outcome("not_assessed", (
            f"Only {sample.sites_read:,} of the model's {model.n_sites:,} positions ({sample.sites_read / model.n_sites:.0%}) "
            f"could be read from this file, and no answer is given under {floor:,} ({european.MIN_SITE_SHARE:.0%}): "
            "with fewer positions the probabilities flatten, and in our test a leading probability over one "
            "half stayed over one half down to that share and not below it."),
            {"gate": gate.result})
    return Outcome("computed", result=european_result(model, sample, european.classify(model, sample.copies), gate))


def neanderthal_result(found: neanderthal.SampleShare) -> dict[str, Any]:
    """A Neanderthal share as a reader is served it: never below 0, which the ratio itself can be."""
    fit, sample = found.fit, found.sample
    share, low, high = (min(max(v, 0.0), 1.0) for v in (fit.share, fit.share - 1.96 * fit.error, fit.share + 1.96 * fit.error))
    return {
        "share": round(share, 4), "low": round(low, 4), "high": round(high, 4), "error": round(fit.error, 4),
        "comparison": [{"name": name, "people": people, "share": mean} for name, people, mean in NEANDERTHAL_COMPARISON],
        "markers": {
            "in_table": found.sites_in_panel, "used": fit.sites, "called": sample.counts.get("called", 0),
            "restored": sample.counts.get("restored", 0), "absent": sample.counts.get("absent", 0),
            "unreadable": sample.counts.get("unreadable", 0), "hard_region_mask": sample.hard_region_mask,
            "left_out_in_hard_regions": sample.called_in_hard_regions,
        },
        "absent_read_as": "restore", "intervals": True, "reading": NEANDERTHAL_READING,
        "note": "" if sample.hard_region_mask else mixture.no_mask_note(sample.hard_regions_reason),
    }


def run_neanderthal_share(sample_dir: Path, intervals: bool) -> Outcome:
    """The Neanderthal share. Its interval is cheap and always computed. No answer where the file's absent
    positions cannot be read as reference: the listed ones alone lean towards alleles the reference lacks."""
    panel = verified_path(NEANDERTHAL_SHARE, NEANDERTHAL_SHARE.artefacts[0])
    found = neanderthal.estimate_sample(panel, sample_dir / NORMALIZED_PARQUET_NAME, min_sites=MIN_NEANDERTHAL_SITES)
    if not found.sample.restoration_enabled:
        return Outcome("not_assessed", (
            "This model needs to know at every site whether the genome matches the reference, and a position "
            f"this file does not list cannot be read that way ({found.sample.restoration_reason})."))
    if found.fit is None:
        return Outcome("not_assessed", (
            f"Only {found.sites_read:,} of the panel's {found.sites_in_panel:,} sites could be read from this "
            f"file; no share is given under {MIN_NEANDERTHAL_SITES:,}."))
    return Outcome("computed", result=neanderthal_result(found))


RUNNERS: dict[str, Runner] = {
    SUPERPOPULATION.id: run_superpopulation,
    EUROPEAN_POPULATION.id: run_european_population,
    FINE_POPULATION.id: run_fine_population,
    GNOMAD_MIXTURE.id: run_gnomad_mixture,
    ANCIENT_MIXTURE.id: run_ancient_mixture,
    NEANDERTHAL_SHARE.id: run_neanderthal_share,
}


# --- one sample --------------------------------------------------------------------------------


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def run_models(
    sample_dir: Path,
    model_ids: Optional[Sequence[str]] = None,
    *,
    species: Optional[str] = None,
    declared_build: Optional[str] = None,
    intervals: bool = False,
    force: bool = False,
    runners: Optional[dict[str, Runner]] = None,
    fetch_missing: bool = False,
) -> list[ModelRecord]:
    """Each named model's record for the sample in `sample_dir` (every registered model when none is named),
    and before each the record of every model it reads the answer of (`with_required_models`): asking for the
    ancient mixture alone also computes, or reuses, the gnomAD mixture.

    `species` is the sample's species as its details give it (None reads as human, as everywhere) and
    `declared_build` the build its form names; a sample of a species ancestry is not offered for, or on a
    build the app does not analyse, gets every model ``not_assessed`` with the reason, and nothing is stored
    for it (both are read again on every call). A model whose files are not on this machine is
    ``not_assessed`` with what to install, also not stored. With `fetch_missing` (the command line's run and
    the worker's; never a caller inside the HTTP API's process) a missing file that is published is
    downloaded first (`artefacts.fetch`); when that fails, offline for one, the model is ``not_assessed``
    with the reason, not stored, and the other models go on.

    A computed record is reused while the normalized file and the model's version are the same, unless
    `force`; `intervals` (the mixture's bootstrap, minutes) recomputes a record that has none. A
    ``not_assessed`` record is stored (a reader is shown the reason) and tried again on the next call.

    Raises `UnknownModel` for an id that is not registered and `FileNotFoundError` when the sample has no
    normalized parquet.
    """
    models = with_required_models([get_model(model_id) for model_id in (model_ids or list(MODELS))], fetch_missing)
    key = normalized_key(sample_dir)
    if key is None:
        raise FileNotFoundError(f"No {NORMALIZED_PARQUET_NAME} in {sample_dir}: normalize the sample first")
    runners = RUNNERS if runners is None else runners

    def unstored(model: AncestryModel, reason: str) -> ModelRecord:
        return ModelRecord(model=model.id, model_version=model.version, status="not_assessed", reason=reason,
                           computed_at=_now(), normalized_file=key)

    refusal = capability_refusal(species, "ancestry") or build_refusal(species, declared_build, read_parquet_build(sample_dir))
    if refusal:
        return [unstored(model, refusal) for model in models]

    stored = read_records(sample_dir)
    latest = dict(stored)  # each model's stored record as this run leaves it
    records: list[ModelRecord] = []
    computed_now: set[str] = set()
    for model in models:
        kept = stored.get(model.id)
        # An answer that read another model's answer is not reused once that other answer has been made anew,
        # in this run (`computed_now`) or in an earlier one (`inputs_current`: what it read is no longer what
        # is stored).
        if (not force and kept is not None and kept.status == "computed" and is_current(kept, model, key)
                and not (set(model.requires) & computed_now) and inputs_current(kept, latest)
                and (not intervals or model.kind != "mixture" or _has_intervals(kept.result))):
            records.append(kept)
            continue
        if not is_installed(model):
            if not (fetch_missing and is_downloadable(model)):
                records.append(unstored(model, not_installed_reason(model)))
                continue
            try:
                fetch(model)
            except (FetchFailed, ArtefactMismatch) as exc:  # this machine's network or the dataset, not the file
                records.append(unstored(model, str(exc)))
                continue
        started = time.monotonic()
        with start_action(action_type="ancestry:run_model", model=model.id, sample_dir=str(sample_dir)) as action:
            try:
                try:
                    outcome = runners[model.id](sample_dir, intervals)
                except ArtefactMismatch:
                    # A file of the right size and the wrong bytes passes the listing's check and fails the
                    # run's. A run that may download replaces it once and reads again.
                    if not (fetch_missing and model.artefacts and all(a.published is not None for a in model.artefacts)):
                        raise
                    fetch(model)
                    outcome = runners[model.id](sample_dir, intervals)
            except FetchFailed as exc:
                action.add_success_fields(status="not_assessed", unavailable=str(exc))
                records.append(unstored(model, str(exc)))
                continue
            except (NotInstalled, ArtefactMismatch, fine.PanelUnavailable, fine.ModelMismatch) as exc:
                # What this machine lacks, not what the file is: said, and not stored.
                action.add_success_fields(status="not_assessed", unavailable=str(exc))
                records.append(unstored(model, str(exc)))
                continue
            action.add_success_fields(status=outcome.status)
        record = ModelRecord(
            model=model.id, model_version=model.version, status=outcome.status, reason=outcome.reason,
            computed_at=_now(), normalized_file=key, seconds=round(time.monotonic() - started, 1),
            result=outcome.result,
            read_from={needed: record_digest(latest[needed]) for needed in model.requires if needed in latest} or None,
        )
        write_record(sample_dir, record)
        latest[model.id] = record
        computed_now.add(model.id)
        records.append(record)
    return records
