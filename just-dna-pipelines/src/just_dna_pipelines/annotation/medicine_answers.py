"""One answer per medicine and gene, for a module that reads single places of a gene and words each result shortly.

Medicines 0.3.5 reads three places of DPYD, each with a row for capecitabine and one for fluorouracil. The table gave
three rows per medicine, each opening on the same sentence about the medicine, so a person with two changed copies
read what a person with none read (the lead, 2026-12-30). Here every place of a gene and medicine is brought into one
answer in the module's own short words (``conclusion_concise``): what was found, how many places show no change, and
which could not be decided, with why.

Only rows with that short text are joined: without it a table would have to word the result itself, and places another
source grades one by one (ClinPGx's annotations) are no single answer.
"""

from __future__ import annotations

import re
from typing import Callable, Iterable, Optional

Site = tuple[str, int]
FOUND, NO_CHANGE, UNREAD = "found", "no_change", "unread"
#: How a module's short line says that nothing was found at a place.
_NO_CHANGE = re.compile(r"^no change\b", re.IGNORECASE)


def short_result(line: object, drug: str) -> str:
    """The module's short line without the medicine's name, which stands beside it: "Reduced breakdown expected"."""
    text = re.sub(rf"^{re.escape(drug)}\s*:?\s+", "", str(line or "").strip().rstrip("."), flags=re.IGNORECASE)
    return text[:1].upper() + text[1:]


def answer_key(row: dict) -> tuple[str, str, str, str]:
    """What one answer is about: medicine, gene, kind of effect and evidence level."""
    return (str(row.get("drug") or ""), str(row.get("gene") or ""), str(row.get("phenotype_category") or "").strip(),
            str(row.get("evidence_level") or "").upper())


def _place(place: dict, row: Optional[dict], drug: str, why: str) -> dict:
    if row is None:
        return {**place, "status": UNREAD, "genotype_str": "", "restored": False, "imputed": False, "result": "", "why": why, "conclusion": ""}
    line = short_result(row.get("conclusion_concise"), drug)
    return {**place, "status": NO_CHANGE if _NO_CHANGE.match(line) else FOUND, "genotype_str": row.get("genotype_str") or "",
            "restored": bool(row.get("restored")), "imputed": bool(row.get("imputed")), "result": line, "why": "", "conclusion": row.get("conclusion") or ""}


def _no_change(read: int, places: int) -> str:
    """What the places without a finding say. "No change" is said of the places the file has a reading at, never of one
    where only the usual letters are assumed (just-dna-curation's model reviewer, 2026-12-30: three places nobody read
    said "No change at any of the 3 places")."""
    if not read:
        return "No direct reading at this place" if places == 1 else f"No direct reading at any of the {places} places"
    if read < places:
        return f"No change at the {'one place' if read == 1 else f'{read} places'} read"
    return "No change at the one place read" if places == 1 else f"No change at any of the {places} places"


def _headline(places: list[dict]) -> str:
    found = list(dict.fromkeys(p["result"] for p in places if p["status"] == FOUND))
    if found:
        changed = sum(p["status"] == FOUND for p in places)
        # Two changes said in one line read as one: someone with a second change is told so.
        return f"{found[0]}, at each of {changed} places" if changed > 1 and len(found) == 1 else "; ".join(found)
    if any(p["status"] == UNREAD for p in places):
        return "Not decided"
    return _no_change(sum(not p["restored"] for p in places), len(places))


def medicine_answers(places: Iterable[dict], rows: list[dict], why: Callable[[Site], str], site_of: Callable[[dict], Site]) -> list[dict]:
    """One person's answers. ``places`` are the module's own (`answer_key`'s fields, ``rsid``, ``chrom``, ``start``),
    so a place their file gives no result at is in the answer too, with ``why(site)`` in words; ``rows`` their rows."""
    of_place = {(answer_key(r), site_of(r)): r for r in rows if r.get("conclusion_concise")}
    grouped: dict[tuple, list[dict]] = {}
    for p in places:
        found = of_place.get((answer_key(p), site_of(p)))
        grouped.setdefault(answer_key(p), []).append(
            _place({"rsid": p.get("rsid") or "", "site": site_of(p)}, found, str(p.get("drug") or ""), "" if found else why(site_of(p))))
    answers = []
    for (drug, gene, kind, level), read in grouped.items():
        quiet = [p for p in read if p["status"] == NO_CHANGE]
        found = [p for p in read if p["status"] == FOUND]
        unread = [p for p in read if p["status"] == UNREAD]
        assumed = [p for p in quiet if p["restored"]]
        seen = len(quiet) - len(assumed)
        answers.append({
            "drug": drug, "gene": gene, "kind": kind, "level": level, "places": read, "headline": _headline(read),
            "status": FOUND if found else UNREAD if unread else NO_CHANGE, "found": found, "unread": unread,
            # Said beside a finding or an undecided place; alone it is the headline. The assumed places are named apart.
            "rest": f"No change at the other {'place' if seen == 1 else f'{seen} places'} read" if seen and (found or unread) else "",
            "assumed_places": assumed, "assumed": len(assumed), "quiet": len(quiet),
            "read_any": any(not p["restored"] for p in found + quiet),
        })
    return answers


def glance_words(answers: list[dict]) -> Optional[dict]:
    """A medicine's answers in a table cell's few words: ``main``, ``sub``, ``status``; None without any."""
    if not answers:
        return None
    status = next(s for s in (FOUND, UNREAD, NO_CHANGE) if any(a["status"] == s for a in answers))
    shown = [a for a in answers if a["status"] == status]
    main = list(dict.fromkeys({FOUND: a["headline"], UNREAD: "Not decided", NO_CHANGE: "No change found" if a["read_any"] else "Not read directly"}[status]
                              for a in shown))
    places, assumed = sum(len(a["places"]) for a in answers), sum(a["assumed"] for a in answers)
    count = sum(len(a["found"] if status == FOUND else a["unread"]) for a in shown)
    sub = {FOUND: f"{count} of {places} places changed", UNREAD: f"{count} of {places} places without a result",
           NO_CHANGE: (f"{places - assumed} of {places} places read" if 0 < assumed < places else "usual letters assumed" if assumed
                       else f"{places} place{'' if places == 1 else 's'}")}[status]
    return {"main": "; ".join(main), "sub": sub, "status": status}


def merge_answers(each: list[list[dict]], module_slug: str) -> list[dict]:
    """The people's answers side by side: a record per medicine and gene with a cell per person and an id to link to."""
    rows: dict[tuple, dict] = {}
    for slot, answers in enumerate(each):
        for a in answers:
            key = (a["drug"], a["gene"], a["kind"], a["level"])
            row = rows.setdefault(key, {"drug": a["drug"], "gene": a["gene"], "kind": a["kind"], "level": a["level"],
                                        "places": len(a["places"]), "cells": [None] * len(each)})
            row["cells"][slot] = a
    return [{**row, "row_target": f"answer-{module_slug}-{n}"} for n, row in enumerate(rows.values(), 1)]
