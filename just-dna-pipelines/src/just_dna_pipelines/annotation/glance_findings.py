"""A comparison's At a glance, one row per finding over the full width, with the people who have it beside it.

It was one table with a column per person: seven people left each column 129 px, a list of conditions wrapped after
every word, and a variant three people share was written out three times (Anton, 2026-12-27: "columns are super-narrow
to read"). `glance_findings` turns the people's opening summaries (`report_logic.build_opening_summary`, after
`compare_report.link_glance_to_rows`) into one record per finding. Each person keeps their own letters, copies and row
link, and nothing a summary lists is left out.
"""

import re
from typing import Iterable, Optional

#: The first conditions a finding names before the fold.
CONDITIONS_SHOWN = 3
_KIND_ORDER = {"two_variants": 1, "dominant": 2, "x_linked": 3, "mixed": 4, "unknown": 5, "recessive": 6, "susceptibility": 7}
_YOU_CARRY = re.compile(r"\b([Yy])ou (carry|have)\b")


def of_person(text: str) -> str:
    """A module's sentence written to one reader, said of the people named beside it."""
    said = _YOU_CARRY.sub(lambda m: ("This person " if m.group(1) == "Y" else "this person ")
                          + ("carries" if m.group(2) == "carry" else "has"), text or "")
    return re.sub(r"\b([Yy])our\b", lambda m: "Their" if m.group(1) == "Y" else "their", said)


def _entries(summaries: list[dict], kind: str) -> Iterable[tuple[str, dict]]:
    for summary in summaries:
        for entry in (summary.get("s") or {}).get(kind) or []:
            yield summary["label"], entry


def _merge_modules(into: list[dict], modules: list[dict]) -> None:
    into.extend(m for m in modules if m["name"] not in {x["name"] for x in into})


def _holder(label: str, entry: dict, inferred: bool = False) -> dict:
    return {"label": label, "genotype_str": entry["genotype_str"], "row": entry.get("row"), "inferred": inferred,
            "weak": entry.get("weak") or []}


def _variants(summaries: list[dict]) -> list[dict]:
    """Variants listed as disease-causing. People whose copies or inheritance label differ stand in rows of their own,
    since the label is about the copies. Two copies come first, then what one copy can cause, carriers last."""
    found: dict[tuple, dict] = {}
    for label, e in _entries(summaries, "clinvar"):
        inheritance = e.get("inheritance") or {}
        key = (e.get("rsid") or e.get("gene"), e["zygosity"], inheritance.get("label"), e["clin_sig_label"])
        f = found.setdefault(key, {**e, "modules": [], "people": []})
        _merge_modules(f["modules"], e["modules"])
        f["in_clinvar"] = f["in_clinvar"] or e["in_clinvar"]
        if e.get("review") and (f["review"] is None or e["review"]["stars"] > f["review"]["stars"]):
            f["review"] = e["review"]
        f["people"].append(_holder(label, e))
    for f in found.values():
        inheritance = f.get("inheritance") or {}
        mixed = inheritance.get("kind") == "mixed"
        # The conditions one copy can cause are named before the rest: the first few are all a closed row shows.
        conditions = sorted(inheritance.get("per_condition") or [{"name": n, "kind": "unknown", "meaning": ""} for n in f["conditions"]],
                            key=lambda c: (c["kind"] == "unknown", _KIND_ORDER.get(c["kind"], 9)) if mixed else (False, 0))
        named = [c for c in conditions if c["kind"] != "unknown"] if mixed else []
        first = len(named) or CONDITIONS_SHOWN
        if len(conditions) == first + 1:     # a fold that hides one name saves nothing
            first += 1
        f.update(mixed=mixed, first_conditions=conditions[:first], more_conditions=conditions[first:],
                 hint=of_person(inheritance.get("hint") or ""))
    return sorted(found.values(), key=lambda f: (f["zygosity"] != "hom",
                                                 _KIND_ORDER.get((f.get("inheritance") or {}).get("kind"), 9),
                                                 -len(f["people"])))


def _strong(summaries: list[dict]) -> list[dict]:
    """Top-tier results, one per variant, with an outcome for each genotype found among the people."""
    found: dict[str, dict] = {}
    for kind in ("strong", "inferred_strong"):
        for label, e in _entries(summaries, kind):
            f = found.setdefault(str(e.get("rsid") or e.get("gene")), {**e, "modules": [], "outcomes": {}})
            _merge_modules(f["modules"], e["modules"])
            key = (e["genotype_str"], e["direction"], e["sentence"])
            outcome = f["outcomes"].setdefault(key, {"direction": e["direction"], "text": of_person(e["sentence"]), "people": []})
            outcome["people"].append(_holder(label, e, kind == "inferred_strong"))
    return [{**f, "outcomes": list(f["outcomes"].values())} for f in found.values()]


def _undecided_words(e: dict) -> str:
    if e["status"] == "unknown":
        n = e["positions"]
        return f"Function unknown: the file lists none of the {n} position{'' if n == 1 else 's'} this result reads"
    if e["status"] == "ambiguous":
        return "Not decided: more than one result fits the file"
    return "Not decided: the file gives no clear reading at a position this result depends on"


def _genes(summaries: list[dict]) -> list[dict]:
    """Results that read several positions of one gene together: a gene's every outcome in one place, the undecided
    ones too, so each person stands under exactly one of them per module."""
    found: dict[tuple[str, str], dict] = {}

    def outcome(e: dict, key: tuple, **words) -> list[dict]:
        gene = found.setdefault((e["gene"], e["display_name"]),
                                {"gene": e["gene"], "display_name": e["display_name"], "outcomes": {}})
        return gene["outcomes"].setdefault(key, {**words, "people": []})["people"]

    for kind in ("phenotype_calls", "inferred_calls"):
        for label, e in _entries(summaries, kind):
            people = outcome(e, ("called", e["headline"], e["sentence"]), decided=True, headline=e["headline"],
                             text=of_person(e["sentence"]))
            people.append({"label": label, "anchor": e["anchor"], "inferred": bool(e.get("all_assumed")),
                           "assumed": e.get("assumed") or 0, "positions": e.get("positions") or 0,
                           "from_chip": bool(e.get("from_chip"))})
    for label, e in _entries(summaries, "phenotype_undecided"):
        # What every pair that fits has in common is known, though the pair is not: people who differ in it stand apart.
        words, common = _undecided_words(e), e.get("in_common") or ""
        outcome(e, ("undecided", words, common), decided=False, headline=words, text=common).append({"label": label, "anchor": e["anchor"]})
    for label, e in _entries(summaries, "phenotype_unapplied"):
        words = "Not decided: the module's own definition of this gene could not be applied, whatever the file shows"
        outcome(e, ("unapplied", words), decided=False, headline=words, text="").append({"label": label, "anchor": e["anchor"]})
    genes = [{**g, "outcomes": sorted(g["outcomes"].values(), key=lambda o: not o["decided"])} for g in found.values()]
    return sorted(genes, key=lambda g: not any(o["decided"] for o in g["outcomes"]))


def _medicines(summaries: list[dict]) -> dict:
    """Medicines with a prescribing guideline as a table of short marks, a column per person: ``read`` where a
    genotype was read in that person's file, ``inferred`` where the usual letters are assumed, each with the module's
    short answer where it words one (`medicine_answers.glance_words`). The medicines read in
    someone's file stand apart from those no file lists."""
    found: dict[str, dict] = {}
    for kind, mark in (("drugs", "read"), ("inferred_drugs", "inferred")):
        for label, e in _entries(summaries, kind):
            d = found.setdefault(e["drug"].lower(), {"drug": e["drug"], "gene_links": [], "marks": {}})
            d["gene_links"].extend(g for g in e["gene_links"] if g not in d["gene_links"])
            target: Optional[str] = e.get("drug_row") or e.get("drug_anchor") or e["anchor"]
            made = {"mark": mark, "target": target, "is_row": bool(e.get("drug_row")), "answer": e.get("answer")}
            # A module that words its result says more than one that only lists the medicine.
            if label not in d["marks"] or (made["answer"] and not d["marks"][label]["answer"]):
                d["marks"][label] = made
    rows = sorted(found.values(), key=lambda d: d["drug"].lower())
    for d in rows:
        d["gene_links"].sort(key=lambda g: g["gene"])
        d["cells"] = [d["marks"].get(s["label"]) for s in summaries]
        d["link"] = next(m for m in d["cells"] if m)
    return {"read": [d for d in rows if any(m and m["mark"] == "read" for m in d["cells"])],
            "inferred": [d for d in rows if not any(m and m["mark"] == "read" for m in d["cells"])]}


def glance_findings(summaries: list[dict]) -> dict:
    """The four parts of a comparison's At a glance, each a list of findings with the people who have them."""
    return {"labels": [s["label"] for s in summaries], "variants": _variants(summaries), "strong": _strong(summaries),
            "genes": _genes(summaries), "medicines": _medicines(summaries)}


#: Whether one copy of a variant can be enough for its condition, in a table cell's words.
_ONE_COPY_WORDS = {"dominant": "One copy can be enough", "recessive": "Two copies are needed: one makes a carrier",
                   "x_linked": "X chromosome: one copy can be enough for a male",
                   "mixed": "One copy can be enough for some of its conditions",
                   "unknown": "Not stated whether one copy is enough",
                   "susceptibility": "Linked to susceptibility: a common change"}

_LABEL_IN_BRACKETS = re.compile(r"^.*\(([^()]+)\)$")


def _short_label(gene: str, headline: str) -> str:
    """A gene result in a cell's few words: the label the plain headline carries in brackets, without the gene's name
    the row already opens with."""
    in_brackets = _LABEL_IN_BRACKETS.match(headline)
    label = in_brackets.group(1) if in_brackets else headline
    return label[len(gene):].strip() if label.startswith(f"{gene} ") else label


def _row(labels: list[str], **fields) -> dict:
    return {"cells": [None] * len(labels), **fields}


def glance_table(findings: dict) -> list[dict]:
    """`glance_findings` as one data table: a row per finding under its kind, a column per person, a few words in each
    person's cell (Anton, 2026-12-27: "horizontal scrolling with many people", "why not just using dataframes"). A
    variant whose people differ in copies is one row here, since the cell says each person's copies."""
    labels = findings["labels"]
    slot = {label: n for n, label in enumerate(labels)}
    variants: dict[str, dict] = {}
    for f in findings["variants"]:
        conditions = f["first_conditions"] + f["more_conditions"]
        row = variants.setdefault(f["rsid"] or f["gene"], _row(labels, f=f, notes=[], condition=conditions[0] if conditions else None,
                                                               more=conditions[1:]))
        kind = (f.get("inheritance") or {}).get("kind") or "unknown"
        # Two different variants in one gene keep their own label, which says what is known of the pair.
        note = _ONE_COPY_WORDS.get(kind) if "two_variants" not in (f.get("inheritance") or {}) else f["inheritance"]["label"]
        if note not in [n["text"] for n in row["notes"]]:
            row["notes"].append({"text": note, "hint": f["hint"]})
        # Red is for copies that can be enough by the conditions' own names; a carrier or an unstated case is not tinted.
        enough = kind != "susceptibility" and (f["zygosity"] == "hom" or kind in ("dominant", "mixed", "x_linked", "two_variants"))
        for p in f["people"]:
            row["cells"][slot[p["label"]]] = {"main": "two copies" if f["zygosity"] == "hom" else "one copy", "sub": p["genotype_str"],
                                              "target": p["row"], "is_row": True, "weak": p["weak"], "tone": "risk" if enough else "", "inferred": False}
    strong = []
    for f in findings["strong"]:
        row = _row(labels, f=f)
        for o in f["outcomes"]:
            for p in o["people"]:
                row["cells"][slot[p["label"]]] = {"main": "raises risk" if o["direction"] == "risk" else "protective", "sub": p["genotype_str"],
                                                  "target": p["row"], "is_row": True, "weak": p["weak"], "tone": o["direction"], "inferred": p["inferred"]}
        strong.append(row)
    genes = []
    for g in findings["genes"]:
        row = _row(labels, f=g, meanings=[])
        for o in g["outcomes"]:
            label = _short_label(g["gene"], o["headline"]) if o["decided"] else "not decided"
            words = ". ".join(t for t in ((o["headline"] if label != o["headline"] else ""), o["text"]) if t)
            if words:
                row["meanings"].append({"label": label, "text": words, "people": [p["label"] for p in o["people"]]})
            for p in o["people"]:
                sub = f"{p['assumed']} of {p['positions']} positions assumed" if p.get("assumed") and not p.get("inferred") else ""
                row["cells"][slot[p["label"]]] = {"main": label, "sub": sub, "target": p["anchor"], "is_row": False,
                                                  "tone": "" if o["decided"] else "undecided", "inferred": bool(p.get("inferred"))}
        genes.append(row)
    medicines = []
    for d in findings["medicines"]["read"] + findings["medicines"]["inferred"]:
        row = _row(labels, f=d)
        for n, m in enumerate(d["cells"]):
            if m and m["answer"]:
                a = m["answer"]
                row["cells"][n] = {"main": a["main"], "sub": a["sub"], "target": m["target"], "is_row": m["is_row"],
                                   "tone": {"found": "found", "unread": "undecided"}.get(a["status"], ""),
                                   "inferred": m["mark"] == "inferred" and a["status"] == "no_change"}
            elif m:
                row["cells"][n] = {"main": "read" if m["mark"] == "read" else "", "sub": "", "target": m["target"], "is_row": m["is_row"],
                                   "tone": "", "inferred": m["mark"] == "inferred"}
        medicines.append(row)
    return [{"kind": kind, "rows": rows} for kind, rows in (("variants", list(variants.values())), ("strong", strong), ("genes", genes),
                                                            ("medicines", medicines)) if rows]
