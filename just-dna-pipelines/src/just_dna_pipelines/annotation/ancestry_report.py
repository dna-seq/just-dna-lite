"""The ancestry models' stored answers as a report shows them (Anton, 2026-12-24: "Do you also add ancestry to the
report html?").

Read from each sample's ``ancestry.json`` through `ancestry.results.sample_state`, the reader the HTTP API serves:
nothing is computed here. **In sight is one small card per person** (`ancestry_cards`): the name, the closest group with
its bars, the ancient shares, and "Uncertain" where the placement is weak. Everything else, every model's text and every
number, is in one closed fold after the cards, said once for everyone and never per person (Anton, 2026-12-28, of a tab
that repeated its explanations under each of seven people: "Just give ancestry results and all small stuff will be hidden").
Each answer names its model ("if we have several models of ancestry we have to specify from which model each data comes
from"), and the fold's words are `ancestry_words`: counts in tables, plain sentences beside them.
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Optional

from just_dna_pipelines.ancestry.models import (
    ANCIENT_MIXTURE,
    EUROPEAN_POPULATION,
    GNOMAD_MIXTURE,
    MODELS,
    SUPERPOPULATION,
    AncestryModel,
)
from just_dna_pipelines.ancestry.results import ModelState, sample_state
from just_dna_pipelines.annotation.ancestry_words import PLACED, PLAIN, TESTED

#: The UI's colours (`AncestryTab.tsx`, `PALETTE`), in the same order, so a page and the tab colour alike.
PALETTE: tuple[str, ...] = ("#2e9e44", "#e8572a", "#3a78c9", "#d0598f", "#c9a227", "#7b4fc4", "#1aa3a3", "#b8473e",
                            "#5b6abf", "#8c5a3c", "#4f9a7f", "#e08a1e")
NO_SHARE_COLOUR = "#d4d8dd"
#: A population model lists at most this many, as the tab does.
TOP_POPULATIONS = 5
#: A group under this share is left out of a card's bars; the fold's table has every one.
MIN_CARD_SHARE = 0.05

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


def model_colours(states: list[Optional[ModelState]], palette: tuple[str, ...] = PALETTE) -> dict[str, str]:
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
            colours.setdefault(group, palette[len(colours) % len(palette)])
    for group in sorted(sums, key=lambda g: (-sums[g], g)):
        colours.setdefault(group, palette[len(colours) % len(palette)])
    return colours


#: What a genome outside the panel is told in place of a population.
NOT_CLOSE_NOTE = ("Most of the world's peoples are not in the panel. This genome lies too far from every population that "
                  "is, so naming the nearest one would point to the wrong people.")


def _population_answer(result: dict[str, Any], model: AncestryModel, colours: dict[str, str]) -> dict[str, Any]:
    """The groups, most likely first, with the words and numbers the fold's table shows for them.

    A model finer than continents (`fine`) is never a card's answer: the panel lacks most peoples, so a Ukrainian read
    "North-western European 92 %" and a Romanian "Tuscan 89 %" (Anton, 2026-12-25: "going to granular shows users some
    shit"). The European model's labels were measured for it (`AncestryModel.show_populations`).
    """
    not_close = result.get("close_to_panel") is False
    unsure = result.get("close_to_panel") is None and result.get("confident") is False
    distance, threshold = result.get("distance"), result.get("distance_threshold")
    return {
        "kind": "population",
        "uncertain": not_close or unsure or result.get("confidence_words") == "weak",
        "reading": result.get("reading") or "",
        "note": NOT_CLOSE_NOTE if not_close else (result.get("note") or ""),
        "broad": result.get("broad_group_name") or result.get("broad_group") or "",
        "distance": f"{distance:.1f} of {threshold:.1f}: {distance_words(distance, threshold)}" if distance is not None and threshold else "",
        "rows": [{"label": r["label"], "name": r["name"], "short": short_name(model, r["label"], r["name"]),
                  "share": r["probability"], "words": percent_words(r["probability"]), "colour": colours[r["label"]],
                  "interval": "", "part": False} for r in result.get("ranked", [])[:TOP_POPULATIONS]],
        "positions": result.get("sites"),
    }


def _mixture_answer(result: dict[str, Any], model: AncestryModel, colours: dict[str, str]) -> dict[str, Any]:
    """Every share in the model's one order (`model_colours`), gnomAD's European groups as one with its parts under it
    (`merged_shares`)."""
    shares, parts = merged_shares(result.get("shares") or [], result.get("coarse_shares"))

    def view(row: dict[str, Any], colour_of: str, part: bool = False) -> dict[str, Any]:
        return {"name": row["name"], "short": row.get("short") or short_name(model, row["group"], row["name"]),
                "label": row["group"], "share": row["share"], "part": part,
                "colour": colours.get(colour_of, NO_SHARE_COLOUR) if row["share"] > 0 else NO_SHARE_COLOUR,
                "words": percent_words(row["share"]),
                "interval": (f"{percent_words(row['low'])} to {percent_words(row['high'])}"
                             if row.get("low") is not None and row.get("high") is not None else "")}

    order = list(colours)
    rows: list[dict[str, Any]] = []
    for row in sorted(shares, key=lambda r: order.index(r["group"]) if r["group"] in colours else len(order)):
        rows.append(view(row, row["group"]))
        if parts and row["group"] == EUROPEAN:
            rows.extend(view(p, EUROPEAN, part=True) for p in parts)
    return {
        "kind": "mixture",
        "uncertain": result.get("converged") is False,
        "reading": result.get("reading") or "",
        "note": " ".join(t for t in ("The fit did not settle: read these shares as rough." if result.get("converged") is False
                                     else "", result.get("note") or "") if t),
        "rows": rows,
        "positions": result.get("markers"),
    }


def tenths_words(x: float) -> str:
    """A small share to one decimal, as the tab's `tenths` rounds it: "1.8"."""
    return f"{math.floor(x * 1000 + 0.5) / 10:.1f}"


def _share_answer(result: dict[str, Any], model: AncestryModel, colours: dict[str, str]) -> dict[str, Any]:
    """One number with its range."""
    return {
        "kind": "share", "uncertain": False,
        "rows": [{"label": "share", "name": model.title, "short": model.title, "share": result["share"], "part": False,
                  "words": f"{tenths_words(result['share'])} %", "colour": PALETTE[0],
                  "interval": f"{tenths_words(result['low'])} to {tenths_words(result['high'])} %"}],
        "comparison": [{"name": g["name"], "people": g["people"], "words": f"{tenths_words(g['share'])} %"}
                       for g in sorted(result["comparison"], key=lambda g: -g["share"])],
        "positions": result["markers"],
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
    view = []
    for model in MODELS.values():
        per_person = [s.get(model.id) for s in states]
        # The ancient shares stand under the closest group on one card, so they take other colours.
        colours = model_colours(per_person, PALETTE[5:] if model.id == ANCIENT_MIXTURE.id else PALETTE)
        rows = [{"label": label, **_person_answer(state, model, colours)}
                for (label, _, _), state in zip(people, per_person)]
        answers = [p["answer"] for p in rows if p.get("answer")]
        # What a result itself had to say (a fit that did not settle, a genome far from the panel), once for everyone.
        said = list(dict.fromkeys(a["note"] for a in answers if a["note"]))
        first = dict.fromkeys((a["rows"][0]["label"], a["rows"][0]["short"]) for a in answers if a["rows"])
        view.append({
            "id": model.id, "title": model.title, "kind": model.kind, "plain": PLAIN[model.id], "said": said,
            "tested": TESTED[model.id], "reference": model.reference.model_dump(),
            "placed": [{"group": short, "rows": PLACED[label]} for label, short in first
                       if model.id == EUROPEAN_POPULATION.id and label in PLACED],
            "comparison": next((a["comparison"] for a in answers if a["kind"] == "share"), []),
            "default_people": [label for (label, _, _), sample in zip(people, stored)
                               if sample.default_population_model == model.id],
            "people": rows, "table": _table(rows),
        })
    return view


def _table(people: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The fold's rows for one model: a group per row with each person's number, in the order the people's answers name
    them, then what was read. A group outside someone's five nearest has no number there."""
    answers = [p.get("answer") for p in people]
    groups: dict[tuple[str, bool], dict[str, Any]] = {}
    for answer in answers:
        for row in (answer or {}).get("rows", []):
            groups.setdefault((row["label"], row["part"]), {"head": row["name"], "part": row["part"], "cells": []})
    for (label, part), line in groups.items():
        for answer in answers:
            row = next((r for r in (answer or {}).get("rows", []) if (r["label"], r["part"]) == (label, part)), None)
            line["cells"].append("" if row is None else row["words"] + (f" ({row['interval']})" if row["interval"] else ""))
    lines = list(groups.values())

    def add(head: str, cell: Any) -> None:
        cells = [cell(a) if a else "" for a in answers]
        if any(cells):
            lines.append({"head": head, "part": False, "cells": cells})

    add("Distance to the panel", lambda a: a.get("distance", ""))
    add("Positions used", lambda a: "{:,} of {:,}".format(
        a["positions"]["used"], a["positions"].get("panel") or a["positions"]["in_table"]) if a.get("positions") else "")
    add("Read from the file", lambda a: "{:,}".format(
        a["positions"].get("observed") or a["positions"].get("called") or 0) if a.get("positions") else "")
    if lines:
        lines.append({"head": "Computed", "part": False, "cells": [p.get("computed_at", "") if p.get("answer") else "" for p in people]})
    return lines


def ancestry_cards(models: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """What stands in sight: per person the closest group with its bars, and the ancient shares.

    The closest group is the European model's where that is the person's default and has an answer, else the continental
    group; never the finer reading, whose panel lacks most peoples. ``stale`` is said in two words beside the name.
    """
    by_id = {m["id"]: m for m in models}
    european, continental = by_id[EUROPEAN_POPULATION.id], by_id[SUPERPOPULATION.id]
    cards = []
    for i, person in enumerate(continental["people"]):
        finer = european["people"][i] if person["label"] in european["default_people"] else {}
        model, shown = (european, finer) if finer.get("answer") else (continental, person)
        ancient = by_id[ANCIENT_MIXTURE.id]["people"][i]
        answer, sources = shown.get("answer"), ancient.get("answer")
        rows = (answer or {}).get("rows", [])
        cards.append({
            "label": person["label"], "answer": rows[0] if rows else None,
            "model": model["title"], "ancient_model": by_id[ANCIENT_MIXTURE.id]["title"],
            "uncertain": bool(answer and answer["uncertain"]),
            "stale": bool(rows and shown.get("stale")) or bool(sources and ancient.get("stale")),
            "rows": [r for r in rows if r["share"] >= MIN_CARD_SHARE] or rows[:1],
            "ancient": [r for r in (sources or {}).get("rows", []) if r["share"] > 0],
            "ancient_uncertain": bool(sources and sources["uncertain"]),
        })
    return cards
