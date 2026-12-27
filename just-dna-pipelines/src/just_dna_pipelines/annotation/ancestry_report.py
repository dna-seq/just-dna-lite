"""The ancestry models' stored answers as a report shows them (Anton, 2026-12-24: "Do you also add ancestry to the
report html?").

Read from each sample's ``ancestry.json`` through `ancestry.results.sample_state`, the reader the HTTP API serves:
nothing is computed here. A report shows the same as the new UI's Ancestry tab (`ui/src/components/AncestryTab.tsx`):
per model its description, caveats and reference, then each person's answer, a population model's nearest
populations under their region, a mixture's shares as a ring with its list, each group in one colour and one place
for every person of the model, and a single share (the Neanderthal one) with its range, everyone on one scale. A model not computed for someone says so.
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Optional

from just_dna_pipelines.ancestry.models import GNOMAD_MIXTURE, MODELS, AncestryModel
from just_dna_pipelines.ancestry.results import ModelState, sample_state

#: A leading group's long name heads an answer when it is at most this long; a longer one gives way to the short name.
MAX_LEAD_NAME_CHARS = 40

#: The UI's colours (`AncestryTab.tsx`, `PALETTE`), in the same order, so a page and the tab colour alike.
PALETTE: tuple[str, ...] = ("#2e9e44", "#e8572a", "#3a78c9", "#d0598f", "#c9a227", "#7b4fc4", "#1aa3a3", "#b8473e",
                            "#5b6abf", "#8c5a3c", "#4f9a7f", "#e08a1e")
NO_SHARE_COLOUR = "#d4d8dd"
#: A population model lists at most this many, as the tab does.
TOP_POPULATIONS = 5
#: A mixture's share under this is left out of its ring (it would be a hairline).
MIN_RING_SHARE = 0.005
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
    """The groups of a population model's answer, most likely first."""
    return [row["label"] for row in (state.result or {}).get("ranked") or []]


def model_colours(states: list[Optional[ModelState]]) -> dict[str, str]:
    """A colour per group of one model, in the one order every person's answer is drawn in: a population model's groups
    as the answers rank them, the first person's first; a mixture's by what they add up to over everyone (Anton,
    2026-12-25: "why red is first in livia and second in anton")."""
    colours: dict[str, str] = {}
    sums: dict[str, float] = {}
    for state in states:
        if state is None or state.status != "computed":
            continue
        if "ranked" not in (state.result or {}):
            result = state.result or {}
            for row in merged_shares(result.get("shares") or [], result.get("coarse_shares"))[0]:
                if row["share"] > 0:
                    sums[row["group"]] = sums.get(row["group"], 0.0) + row["share"]
            continue
        for group in _ranked_groups(state):
            colours.setdefault(group, PALETTE[len(colours) % len(PALETTE)])
    for group in sorted(sums, key=lambda g: (-sums[g], g)):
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
    A model whose labels were measured for that (`AncestryModel.show_populations`, the European model) leads with
    its group instead, the list open, and its `reading` beside the lead: the sentence that says who else gets a
    leading Eastern European answer is never folded.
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
    fine = any(g.region and g.region != g.id for g in model.groups) and not model.show_populations
    full = top[0]["name"] if top else ""
    lead = ("not_close" if not_close else "unsure" if unsure else "closest")
    return {
        "kind": "population", "fine": fine,
        "panel_size": len(model.groups), "lead": lead, "muted": not_close or unsure,
        "closest": short_name(model, top[0]["label"], top[0]["name"]) if top else "",
        "closest_full": full,
        # The label a reader is to see: the group's own name where it is short enough to head a line.
        "lead_name": (full if len(full) <= MAX_LEAD_NAME_CHARS else short_name(model, top[0]["label"], full)) if top else "",
        "names_group": model.show_populations,
        "reading": result.get("reading") or "",
        "confidence_words": result.get("confidence_words") or "",
        "gauge": distance_gauge(result.get("distance"), result.get("distance_threshold")), "closest_words": percent_words(top[0]["probability"]) if top else "",
        "note": NOT_CLOSE_NOTE if not_close else (result.get("note") or ""),
        "broad": result.get("broad_group_name") or result.get("broad_group") or "",
        "show_list": fine or len(result.get("ranked", [])) > 1 or unsure,
        "show_regions": any(g["region"] for g in grouped) and len(result.get("ranked", [])) > 1,
        "regions": grouped,
        "sites": result.get("sites"),
    }


#: The ring's radius in its 100 by 100 box (`ancestry_section.html.j2`), and so its length around.
RING_RADIUS = 40
RING_AROUND = 2 * math.pi * RING_RADIUS


def ring_arcs(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Each share's arc of the ring, clockwise from the top: ``start`` and ``length`` along it, a hairline left free
    between two shares. The shown shares fill the ring, so a hairline left out leaves no gap."""
    total = sum(r["share"] for r in rows) or 1.0
    arcs, at = [], 0.0
    for row in rows:
        part = row["share"] / total
        arcs.append({**row, "start": at * RING_AROUND, "length": max(0.4, part * RING_AROUND - (1 if part < 1 else 0))})
        at += part
    return arcs


def _mixture_answer(result: dict[str, Any], model: AncestryModel, colours: dict[str, str]) -> dict[str, Any]:
    """The reading sentence, always (it says what a share is not, and why, and must stand beside the shares), the
    ring and every share in the model's one order (`model_colours`), the European groups as one with its parts folded
    (`merged_shares`)."""
    shares, parts = merged_shares(result.get("shares") or [], result.get("coarse_shares"))

    def view(row: dict[str, Any], colour_of: str) -> dict[str, Any]:
        return {"name": row["name"], "short": row.get("short") or short_name(model, row["group"], row["name"]),
                "label": row["group"], "share": row["share"],
                "colour": colours.get(colour_of, NO_SHARE_COLOUR) if row["share"] > 0 else NO_SHARE_COLOUR,
                "words": percent_words(row["share"]), "width": row["share"] * 100,
                "interval": (f"{percent_words(row['low'])} to {percent_words(row['high'])}"
                             if row.get("low") is not None and row.get("high") is not None else "")}

    order = list(colours)
    rows = [view(row, row["group"]) for row in
            sorted(shares, key=lambda r: order.index(r["group"]) if r["group"] in colours else len(order))]
    reading = result.get("reading") or ""
    return {
        "kind": "mixture", "muted": False,
        "reading": reading,
        "unsettled": result.get("converged") is False,
        "note": result.get("note") or "",
        "rows": [r for r in rows if r["share"] >= MIN_LISTED_SHARE],
        "small": [r for r in rows if r["share"] < MIN_LISTED_SHARE],
        "ring": ring_arcs([r for r in rows if r["share"] >= MIN_RING_SHARE]),
        "parts": [view(row, EUROPEAN) for row in parts],
        "markers": result.get("markers"),
    }


def tenths_words(x: float) -> str:
    """A small share to one decimal, as the tab's `tenths` rounds it: "1.8"."""
    return f"{math.floor(x * 1000 + 0.5) / 10:.1f}"


def share_scale(people: list[dict[str, Any]]) -> Optional[dict[str, Any]]:
    """The one scale a share model's answers are drawn on, or None where nobody has one; each answer gets its place on it.

    People stay in the page's own order, never ranked: one genome's error is larger than the differences between people
    (the lead's 655436319), so their ranges are drawn above one another, where they are seen to overlap. The scale ends at
    4 %, or at the next whole percent above the highest range.
    """
    answers = [p["answer"] for p in people if p.get("answer")]
    if not answers:
        return None
    groups = sorted(answers[0]["comparison"], key=lambda g: -g["share"])
    end = max(4, *(math.ceil(x * 100 - 1e-9) for x in [a["high"] for a in answers] + [g["share"] for g in groups]))

    def at(x: float) -> float:
        return round(min(100.0, x * 100 / end * 100), 2)

    for a in answers:
        a.update(at=at(a["share"]), low_at=at(a["low"]), width=round(at(a["high"]) - at(a["low"]), 2))
    return {
        "reading": answers[0]["reading"],
        "ticks": [{"at": at(t / 100), "words": f"{t} %"} for t in range(0, end + 1, math.ceil(end / 6))],
        "groups": [{**g, "at": at(g["share"]), "words": f"{tenths_words(g['share'])} %", "colour": PALETTE[i % len(PALETTE)]}
                   for i, g in enumerate(groups)],
        "overlap": len(answers) > 1 and max(a["low"] for a in answers) <= min(a["high"] for a in answers),
    }


def _share_answer(result: dict[str, Any], model: AncestryModel, colours: dict[str, str]) -> dict[str, Any]:
    """One number with its range; `share_scale` places it beside everyone else's."""
    return {
        "kind": "share", "share": result["share"], "low": result["low"], "high": result["high"],
        "words": f"{tenths_words(result['share'])} %",
        "range": f"{tenths_words(result['low'])} to {tenths_words(result['high'])} %",
        "comparison": result["comparison"], "markers": result["markers"],
        "reading": result.get("reading") or "", "note": result.get("note") or "",
    }


ANSWERS = {"population": _population_answer, "mixture": _mixture_answer, "share": _share_answer}


def _person_answer(state: Optional[ModelState], model: AncestryModel, colours: dict[str, str]) -> dict[str, Any]:
    """One person's cell: an answer, or why there is none."""
    if state is None:
        return {"status": "not_computed", "reason": ""}
    entry: dict[str, Any] = {"status": state.status, "reason": state.reason, "stale": state.stale,
                             "stale_reason": state.stale_reason,
                             "computed_at": (state.computed_at or "")[:10]}
    if state.status == "computed" and state.result:
        entry["answer"] = ANSWERS[model.kind](state.result, model, colours)
    return entry


def ancestry_models_view(people: list[tuple[str, Path, Optional[str]]]) -> list[dict[str, Any]]:
    """Every registered model with each person's stored answer: ``people`` is (label, sample folder, species text).

    Empty when no person has any model computed: a report then says nothing about these models (its rows still name
    the continental group the evidence is matched against).
    """
    # A sample of a species ancestry is not offered for comes back with every model `not_assessed` and the reason.
    stored = [sample_state(folder, species) for _, folder, species in people]
    states = [{m.id: m for m in sample.models} for sample in stored]
    if not any(m.status == "computed" for s in states for m in s.values()):
        return []
    # A person's default population model leads the section where it has an answer for them (D14); the other
    # models follow in the registry's order.
    leading = {model_id: [label for (label, _, _), sample, state in zip(people, stored, states)
                          if sample.default_population_model == model_id
                          and model_id in state and state[model_id].status == "computed"]
               for model_id in MODELS}
    order = sorted(MODELS.values(), key=lambda m: not leading[m.id])
    view = []
    for model in order:
        per_person = [s.get(model.id) for s in states]
        colours = model_colours(per_person)
        view.append({
            "id": model.id, "title": model.title, "description": model.description, "kind": model.kind,
            "caveats": list(model.caveats), "headline": headline(model),
            "reference": model.reference.model_dump(),
            "details": model.details.model_dump(),
            "default_people": leading[model.id],
            "people": [{"label": label, **_person_answer(state, model, colours)}
                       for (label, _, _), state in zip(people, per_person)],
        })
        view[-1]["share_scale"] = share_scale(view[-1]["people"]) if model.kind == "share" else None
        # A mixture's reading stands in sight beside each person's shares; the fold does not say it again.
        shown = {(p.get("answer") or {}).get("reading") for p in view[-1]["people"]} | {headline(model)}
        view[-1]["other_caveats"] = [c for c in model.caveats if c not in shown]
    return view
