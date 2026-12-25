"""The ancestry models' stored answers as a report shows them (Anton, 2026-12-24: "Do you also add ancestry to the
report html?").

Read from each sample's ``ancestry.json`` through `ancestry.results.sample_state`, the reader the HTTP API serves:
nothing is computed here. A report shows the same as the new UI's Ancestry tab (`ui/src/components/AncestryTab.tsx`):
per model its description, caveats and reference, then each person's answer, a population model's nearest
populations under their region and a mixture's shares as one stacked bar, each group in one colour for every person
of the model, assigned in the order the answers rank them. A model not computed for someone says so.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

from just_dna_pipelines.ancestry.models import GNOMAD_MIXTURE, MODELS, AncestryModel
from just_dna_pipelines.ancestry.results import ModelState, sample_state

#: The UI's colours (`AncestryTab.tsx`, `PALETTE`), in the same order, so a page and the tab colour alike.
PALETTE: tuple[str, ...] = ("#2e9e44", "#e8572a", "#3a78c9", "#d0598f", "#c9a227", "#7b4fc4", "#1aa3a3", "#b8473e",
                            "#5b6abf", "#8c5a3c", "#4f9a7f", "#e08a1e")
NO_SHARE_COLOUR = "#d4d8dd"
#: A population model lists at most this many, as the tab does.
TOP_POPULATIONS = 5
#: A mixture's share under this is left out of its stacked bar (it would be a hairline).
MIN_STACK_SHARE = 0.005
#: A mixture's share under this sits behind "and N groups under 1 %", as in the tab (the lead's 654778202).
MIN_LISTED_SHARE = 0.01

REGION_WORDS: dict[str, str] = {
    "AFR": "African", "AMR": "American", "CSA": "Central and South Asian", "SAS": "South Asian", "EAS": "East Asian",
    "EUR": "European", "MID": "Middle Eastern and North African", "OCE": "Oceanian",
}


def percent_words(x: float) -> str:
    """A share as the tab says it: never "0 %" for something there, never "100 %"."""
    p = x * 100
    if p >= 99.5:
        return "over 99 %"
    if 0 < p < 1:
        return "under 1 %"
    return f"{round(p)} %"


def short_name(model: AncestryModel, group_id: str, name: str) -> str:
    """The name a list shows, as the tab's `shortName`: the model's `short_name` for the group where it states one,
    else the name before its first bracket; the whole name goes on hover."""
    group = next((g for g in model.groups if g.id == group_id), None)
    stated = getattr(group, "short_name", None) if group is not None else None
    if stated:
        return stated
    cut = name.find(" (")
    return name[:cut] if cut > 0 else name


def headline(model: AncestryModel) -> str:
    """The sentence that stays visible when the model's text folds: its `headline`, else its first caveat."""
    return getattr(model, "headline", None) or (model.caveats[0] if model.caveats else "")


def distance_words(distance: float, threshold: float) -> str:
    """The distance against the limit in words a near case reads as near, as the tab's `distanceWords`."""
    r = distance / threshold
    if r <= 0.9:
        return "within the panel's range"
    if r <= 1:
        return "just within the panel's range"
    if r <= 1.1:
        return "just beyond the panel's range"
    return "beyond the panel's range"


def distance_gauge(distance: Optional[float], threshold: Optional[float]) -> Optional[dict[str, Any]]:
    """The gauge's positions in percent of 0 to one and a half times the limit (the dot clamped at the end), and its
    words; None where the model measures no distance."""
    if distance is None or not threshold:
        return None
    end = threshold * 1.5
    return {"distance": distance, "threshold": threshold, "beyond": distance > threshold,
            "limit_at": round(min(100.0, threshold / end * 100), 1), "dot_at": round(min(100.0, distance / end * 100), 1),
            "words": distance_words(distance, threshold)}


#: gnomAD's three European groups, shown as one share with the three folded: the fit read a Ukrainian as 17 % "Finnish"
#: and a Romanian as 24 % "Ashkenazi Jewish" (Anton, 2026-12-25: no fine group in the open). The new UI does the same.
#: Which groups those are is the registry's (`Group.region`), as it is for the backend's `coarse_shares`.
EUROPEAN_GROUPS = tuple(g.id for g in GNOMAD_MIXTURE.groups if g.region == "EUR")
EUROPEAN = "eur"
EUROPEAN_NAME = "like gnomAD's European groups together"


def merged_shares(
    shares: list[dict[str, Any]], coarse: Optional[list[dict[str, Any]]] = None
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """The shares, largest first, with the European groups as one row, and that row's parts.

    **The sum has one source: the result's own `coarse_shares`** (`ancestry.compute.coarse_shares`), whose entry of
    several members gives the row its share and its range, taken there from the bootstrap draws summed per draw.
    Only a result stored before that field existed (`coarse` is None) is summed here, and that sum carries no
    range: the parts' ranges do not add up.
    """
    by_group = {r["group"]: r for r in shares}
    if coarse is not None:
        merged, parts = [], []
        for entry in coarse:
            members = [by_group[g] for g in entry["members"] if g in by_group]
            if len(entry["members"]) == 1:
                merged.extend(members)
                continue
            parts = sorted(members, key=lambda r: -r["share"])
            merged.append({"group": str(entry["id"]).lower(), "name": EUROPEAN_NAME,
                           "short": entry.get("short_name") or "European", "share": entry["share"],
                           "low": entry.get("low"), "high": entry.get("high")})
        return sorted(merged, key=lambda r: -r["share"]), parts
    parts = sorted((r for r in shares if r["group"] in EUROPEAN_GROUPS), key=lambda r: -r["share"])
    if not parts:
        return sorted(shares, key=lambda r: -r["share"]), []
    whole = {"group": EUROPEAN, "name": EUROPEAN_NAME, "short": "European",
             "share": sum(r["share"] for r in parts), "low": None, "high": None}
    rest = [r for r in shares if r["group"] not in EUROPEAN_GROUPS]
    return sorted([whole, *rest], key=lambda r: -r["share"]), parts


def _ranked_groups(state: ModelState) -> list[str]:
    """The groups of one answer, most likely first."""
    result = state.result or {}
    if "ranked" in result:
        return [row["label"] for row in result["ranked"]]
    shares, _ = merged_shares(result.get("shares") or [], result.get("coarse_shares"))
    return [row["group"] for row in shares if row["share"] > 0]


def model_colours(states: list[Optional[ModelState]]) -> dict[str, str]:
    """A colour per group of one model, over every person's answer in order, the first person's first."""
    colours: dict[str, str] = {}
    for state in states:
        if state is None or state.status != "computed":
            continue
        for group in _ranked_groups(state):
            colours.setdefault(group, PALETTE[len(colours) % len(PALETTE)])
    return colours


#: What a genome outside the panel is told in place of a population; the new UI's Ancestry tab says the same.
NOT_CLOSE_NOTE = ("Most of the world's peoples are not in the panel. This genome lies too far from every population that "
                  "is, so naming the nearest one would point to the wrong people.")


def _population_answer(result: dict[str, Any], model: AncestryModel, colours: dict[str, str]) -> dict[str, Any]:
    """The lead line, the note and the nearest populations under their region.

    A model finer than continents (`fine`) leads with the broad group alone for everyone, its nearest populations
    folded under Technical details: the panel lacks most peoples, so a Ukrainian read "North-western European 92 %" and a
    Romanian "Tuscan 89 %" (Anton, 2026-12-25: "going to granular shows users some shit"; the lead's plan, 654954972).
    """
    not_close = result.get("close_to_panel") is False
    top = result.get("ranked", [])[:TOP_POPULATIONS]
    unsure = result.get("close_to_panel") is None and result.get("confident") is False
    region_of = {g.id: g.region for g in model.groups}
    stated = {g["group"]: g for g in result.get("broad_groups") or []}
    regions: dict[str, list[dict[str, Any]]] = {}
    for row in top:
        regions.setdefault(region_of.get(row["label"]) or "", []).append({
            "name": row["name"], "short": short_name(model, row["label"], row["name"]),
            "label": row["label"], "colour": colours.get(row["label"], NO_SHARE_COLOUR),
            "share": row["probability"], "words": percent_words(row["probability"]),
            "width": max(1.0, row["probability"] * 100),
        })
    grouped = sorted(
        ({"region": region,
          "name": (stated.get(region) or {}).get("name") or REGION_WORDS.get(region, region) or "Other",
          "share": (stated.get(region) or {}).get("probability") or sum(r["share"] for r in rows),
          "rows": rows} for region, rows in regions.items()),
        key=lambda g: -g["share"])
    for g in grouped:
        g["words"] = percent_words(g["share"])
    fine = any(g.region and g.region != g.id for g in model.groups)
    lead = ("not_close" if not_close else "unsure" if unsure else "closest")
    return {
        "kind": "population", "fine": fine,
        "panel_size": len(model.groups), "lead": lead, "muted": not_close or unsure,
        "closest": short_name(model, top[0]["label"], top[0]["name"]) if top else "",
        "closest_full": top[0]["name"] if top else "",
        "gauge": distance_gauge(result.get("distance"), result.get("distance_threshold")), "closest_words": percent_words(top[0]["probability"]) if top else "",
        "note": NOT_CLOSE_NOTE if not_close else (result.get("note") or ""),
        "broad": result.get("broad_group_name") or result.get("broad_group") or "",
        "show_list": fine or len(result.get("ranked", [])) > 1 or unsure,
        "show_regions": any(g["region"] for g in grouped) and len(result.get("ranked", [])) > 1,
        "regions": grouped,
        "sites": result.get("sites"),
    }


def _mixture_answer(result: dict[str, Any], model: AncestryModel, colours: dict[str, str]) -> dict[str, Any]:
    """The reading sentence, always (it says what a share is not, and why, and must stand beside the shares), the
    stacked bar and every share, the European groups as one with its parts folded (`merged_shares`)."""
    shares, parts = merged_shares(result.get("shares") or [], result.get("coarse_shares"))

    def view(row: dict[str, Any], colour_of: str) -> dict[str, Any]:
        return {"name": row["name"], "short": row.get("short") or short_name(model, row["group"], row["name"]),
                "label": row["group"], "share": row["share"],
                "colour": colours.get(colour_of, NO_SHARE_COLOUR) if row["share"] > 0 else NO_SHARE_COLOUR,
                "words": percent_words(row["share"]), "width": row["share"] * 100,
                "interval": (f"{percent_words(row['low'])} to {percent_words(row['high'])}"
                             if row.get("low") is not None and row.get("high") is not None else "")}

    rows = [view(row, row["group"]) for row in shares]
    reading = result.get("reading") or ""
    return {
        "kind": "mixture", "muted": False,
        "reading": reading,
        "unsettled": result.get("converged") is False,
        "note": result.get("note") or "",
        "rows": [r for r in rows if r["share"] >= MIN_LISTED_SHARE],
        "small": [r for r in rows if r["share"] < MIN_LISTED_SHARE],
        "stack": [r for r in rows if r["share"] >= MIN_STACK_SHARE],
        "parts": [view(row, EUROPEAN) for row in parts],
        "markers": result.get("markers"),
    }


def _person_answer(state: Optional[ModelState], model: AncestryModel, colours: dict[str, str]) -> dict[str, Any]:
    """One person's cell: an answer, or why there is none."""
    if state is None:
        return {"status": "not_computed", "reason": ""}
    entry: dict[str, Any] = {"status": state.status, "reason": state.reason, "stale": state.stale,
                             "stale_reason": state.stale_reason,
                             "computed_at": (state.computed_at or "")[:10]}
    if state.status == "computed" and state.result:
        entry["answer"] = (_population_answer if model.kind == "population" else _mixture_answer)(
            state.result, model, colours)
    return entry


def ancestry_models_view(people: list[tuple[str, Path, Optional[str]]]) -> list[dict[str, Any]]:
    """Every registered model with each person's stored answer: ``people`` is (label, sample folder, species text).

    Empty when no person has any model computed: a report then says nothing about these models (its rows still name
    the continental group the evidence is matched against).
    """
    # A sample of a species ancestry is not offered for comes back with every model `not_assessed` and the reason.
    states = [{m.id: m for m in sample_state(folder, species).models} for _, folder, species in people]
    if not any(m.status == "computed" for s in states for m in s.values()):
        return []
    view = []
    for model in MODELS.values():
        per_person = [s.get(model.id) for s in states]
        colours = model_colours(per_person)
        view.append({
            "id": model.id, "title": model.title, "description": model.description, "kind": model.kind,
            "caveats": list(model.caveats), "headline": headline(model),
            "reference": model.reference.model_dump(),
            "people": [{"label": label, **_person_answer(state, model, colours)}
                       for (label, _, _), state in zip(people, per_person)],
        })
        # A mixture's reading stands in sight beside each person's shares; the fold does not say it again.
        shown = {(p.get("answer") or {}).get("reading") for p in view[-1]["people"]} | {headline(model)}
        view[-1]["other_caveats"] = [c for c in model.caveats if c not in shown]
    return view
