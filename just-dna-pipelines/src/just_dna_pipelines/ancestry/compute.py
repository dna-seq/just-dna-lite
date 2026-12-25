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

from eliot import start_action

from just_dna_pipelines.ancestry import ancient, fine, mixture
from just_dna_pipelines.ancestry.artefacts import (
    ArtefactMismatch,
    FetchFailed,
    NotInstalled,
    fetch,
    is_downloadable,
    is_installed,
    not_installed_reason,
    verified_path,
)
from just_dna_pipelines.ancestry.models import (
    ANCIENT_EDGE_NOTE,
    ANCIENT_MIXTURE,
    ANCIENT_OUTSIDE_REASON,
    ANCIENT_READING,
    BROAD_GROUPS,
    FINE_POPULATION,
    GNOMAD_MIXTURE,
    MIXTURE_READING,
    MODELS,
    NOT_CLOSE_READING,
    SUPERPOPULATION,
    AncestryModel,
    get_model,
    group_name,
    group_short_name,
)
from just_dna_pipelines.ancestry.results import ModelRecord, RecordStatus, is_current, normalized_key, read_records, write_record
from just_dna_pipelines.annotation.builds import build_refusal, read_parquet_build
from just_dna_pipelines.sample_ancestry import MIN_ANCESTRY_CONFIDENCE, NORMALIZED_PARQUET_NAME, sample_ancestry
from just_dna_pipelines.species import capability_refusal

#: Bootstrap draws behind the gnomAD mixture's intervals (5 Mb blocks; 8 to 17 minutes a genome).
BOOTSTRAP_REPLICATES = 100
#: Below this many markers read, no mixture is given. Chosen, not measured: the simulations and both real
#: genomes read 120,000 markers or more, and nothing is known of the estimate's error on a few thousand.
MIN_MIXTURE_MARKERS = 5_000
#: Below this many sites read, no ancient mixture is given. Chosen, not measured: the fewest sites the model
#: was measured on is about 92,000 (array-genotyped people), and its distance check is not known on fewer.
MIN_ANCIENT_SITES = 50_000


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
        return Outcome("not_assessed", "No continental group could be called for this file: it does not cover "
                                       "enough of the genome, or the reference panels could not be read.")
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
    prediction = fine.classify(model, fine.project_dosage(panel.pca, dosage.dosage, model.dim))
    return Outcome("computed", result=fine_result(prediction, dosage, model.distance_threshold))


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
        "note": " ".join(notes),
        "reading": ANCIENT_READING,
    }


def run_ancient_mixture(sample_dir: Path, intervals: bool) -> Outcome:
    """The three ancient sources. Its intervals are cheap and always computed, whatever `intervals` asks.

    No answer where the file's absent positions cannot be read as reference (only a biased estimate could be
    made and the check that the model applies could not run), where too few sites are read, and where the
    genome lies ``outside`` the model: the shares are then not served, only the fit and its distance.
    """
    panel = verified_path(ANCIENT_MIXTURE, ANCIENT_MIXTURE.artefacts[0])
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
             "markers": ancient_markers(found)},
        )
    return Outcome("computed", result=ancient_result(found))


RUNNERS: dict[str, Runner] = {
    SUPERPOPULATION.id: run_superpopulation,
    FINE_POPULATION.id: run_fine_population,
    GNOMAD_MIXTURE.id: run_gnomad_mixture,
    ANCIENT_MIXTURE.id: run_ancient_mixture,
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
    """Each named model's record for the sample in `sample_dir` (every registered model when none is named).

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
    models = [get_model(model_id) for model_id in (model_ids or list(MODELS))]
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
    records: list[ModelRecord] = []
    for model in models:
        kept = stored.get(model.id)
        if (not force and kept is not None and kept.status == "computed" and is_current(kept, model, key)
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
                outcome = runners[model.id](sample_dir, intervals)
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
        )
        write_record(sample_dir, record)
        records.append(record)
    return records
