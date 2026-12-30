"""The few results that would call for a specific step, under one line of warning (Anton, 2026-12-26 and 2026-12-28).

They asked for recommendations beyond "live healthily", and then, of the list: "we have to give huge warnings that
they have to first revalidate the results ... we actually mean it as we are research grade and it can fully happen
that with additional data the conclusions of recommendations can change". So the section never stands without its
warning (`confirm_first_section.html.j2`), and check-report fails a page where it does. The first version was a red box
over a list that named medicines and no effect; Anton, 2026-12-28: "It should be a smaller warning for a subsection ...
why is the effect not written? I do not know if I have to take more or less or anything else". So each medicine now says
what happens to it in the body and what the guideline tells the prescriber, both in the module's own sentences
(`medicine_advice`), never in ours.

A result is listed only where its module says so, never from an effect's size, a tier or a label:

* a position read from the file whose genotype the module marks ``actionability: actionable`` (the format's closed
  vocabulary); the step is the module's own short text (``conclusion_concise``);
* a changed reading at a single place of a gene, read from the file, with a guideline behind it (ClinPGx level 1A or
  1B), whose own text gives that guideline's advice with its grade (`place_steps`; the lead, 2026-12-30);
* a called gene pair with a medicine row whose recommendation is strong or moderate **and** whose ``direction`` is
  ``risk``. The strength alone is not enough: CPIC's "take the ordinary dose" for a normal result is strong too.

A gene the file could not decide is listed apart where a change was read that the module's rules make a risk
(`phenotype_caller.open_medicines`). Results resting only on positions the file does not list are left out.
"""

from __future__ import annotations

import re
from typing import Optional

from just_dna_pipelines.annotation.glance_findings import of_person

ACTIONABLE = "actionable"
STEP_STRENGTHS: frozenset[str] = frozenset({"strong", "moderate"})
NO_STEP_TEXT = "Show this result to a doctor"


def calls_for_step(drug_row: dict) -> bool:
    """Whether a medicine row of a gene pair asks for something other than the ordinary use of the medicine."""
    return (bool(drug_row.get("drug")) and drug_row.get("direction") == "risk"
            and drug_row.get("recommendation_strength") in STEP_STRENGTHS)


def _any_of(names: list[str]) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} or {names[-1]}"


def position_step(v: dict, module: str, display_name: str, anchor: str, links: dict) -> Optional[dict]:
    """A read row its module marks actionable, or None."""
    if v.get("actionability") != ACTIONABLE or v.get("restored") or v.get("other_sex"):
        return None
    return {**links, "key": f"{module}|{v.get('rsid') or v.get('gene')}", "gene": v.get("gene"), "rsid": v.get("rsid"),
            "genotype_str": v.get("genotype_str"), "step": v.get("conclusion_concise") or NO_STEP_TEXT,
            "result": v.get("phenotype") or "", "partly": False, "module": module, "display_name": display_name,
            "anchor": anchor}


_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z])")
#: Where the advice starts. A sentence that only names the guideline (how it counts a mixed pair) is not advice.
_ADVISES = re.compile(r"\bguideline (?:advises|suggests|gives (?!no\b))|\bCPIC sets\b")
#: The guideline's grade of its own advice, a sentence or the tail of one: not advice.
_GRADE = re.compile(r"(?:^|; )it calls this advice\b.*$", re.IGNORECASE)
#: Sentences after the advice that still answer "more or less": what a larger dose does, and who cannot take the other
#: medicine. The rest there is about the test and about other medicines.
_ALSO_SAID = re.compile(r"\b(?:larger|higher) dose\b|\bnot an option\b")
_ANOTHER = re.compile(r"\bconsider (?:another|a different)\b|\bas alternatives\b|\bto avoid\b")
_LIMIT = re.compile(r"\b(?:upper limit on the starting dose|starting dose limit)\b")
_USUAL_START = re.compile(r"\busual starting dose\b")
_LESS = re.compile(r"\blower (?:starting|maintenance|daily|than usual)?\s*dose\b|\bdose half the usual\b")
_MORE = re.compile(r"\bhigher (?:starting|maintenance|daily)?\s*dose\b|\bhalf again to twice as high\b")
NO_DOSE_ADVICE = "No dose advice in the module"


def advice_in_a_word(advice: str) -> str:
    """Whether the guideline's text says another medicine, less or more, read from its own phrases; "" when it uses
    none of them, since a wrong word here is worse than none."""
    if _LIMIT.search(advice):
        return "A limit on the starting dose"
    another, start, less, more = (bool(p.search(advice)) for p in (_ANOTHER, _USUAL_START, _LESS, _MORE))
    if less and more:
        return ""
    amount = "less" if less else "more" if more else ""
    if another:
        return f"Another medicine, or {amount} of this one" if amount else "Another medicine"
    if start:
        return {"less": "Usual dose at first, then less", "more": "Usual dose at first; more for some uses"}.get(amount, "Usual dose")
    return amount.capitalize()


def medicine_advice(conclusion: str) -> dict:
    """What a pair's text for one medicine says in the body, and what the guideline tells the prescriber.

    ``consequence`` is the sentence just before the first one where the guideline advises, ``advice`` runs from that one to
    where the guideline grades its advice, ``also`` holds the later sentences of `_ALSO_SAID`. All empty where the
    text holds no advice."""
    sentences = _SENTENCE_END.split(conclusion.strip())
    first = next((i for i, s in enumerate(sentences) if _ADVISES.search(s)), None)
    if first is None:
        return {"consequence": "", "advice": "", "also_said": []}
    advice, rest = [], sentences[first:]
    while rest:
        sentence = rest.pop(0)
        kept = _GRADE.sub("", sentence).strip()
        if kept:
            advice.append(kept if kept.endswith(".") else f"{kept}.")
        if kept != sentence:
            break
    consequence = re.sub(r"^So (\w)", lambda m: m.group(1).upper(), sentences[first - 1]) if first else ""
    return {"consequence": consequence, "advice": " ".join(advice), "also_said": [s for s in rest if _ALSO_SAID.search(s)]}


#: CPIC's situations for one medicine, as the end of a sentence about it.
_SITUATIONS = {
    "CVI ACS PCI": "after a heart attack, or for a stent or balloon opening of a heart artery",
    "CVI non-ACS non-PCI": "for other heart or circulation reasons",
    "NVI": "after a stroke, or for a neck or brain artery",
}


def _situation(row: dict) -> str:
    code = str(row.get("clinical_context") or "").strip()
    return _SITUATIONS.get(code) or f"in this situation: {row.get('context_words') or code or 'not named by the module'}"


def _not_twice(effect: str, consequence: str) -> str:
    """The consequence without an opening clause that only repeats the effect beside it ("Cleared more slowly than
    usual. The drug is likely cleared more slowly than usual: more of it stays ...")."""
    opening, colon, rest = consequence.partition(": ")
    if not effect or not colon or effect.lower() not in opening.lower():
        return consequence
    return rest[:1].upper() + rest[1:]


def _unnamed(text: str, drug: str) -> str:
    """The text with its medicine's name taken out, so medicines with one text share a line."""
    text = re.sub(rf"^{re.escape(drug)}\b", "This medicine", text, flags=re.IGNORECASE)
    return re.sub(rf"\b{re.escape(drug)}\b", "this medicine", text, flags=re.IGNORECASE)


def _effect(row: dict) -> str:
    """The module's short line without the medicine's name, which stands beside it: "Cleared faster than usual"."""
    line = (row.get("concise") or row.get("response") or "").strip().rstrip(".")
    line = re.sub(rf"^{re.escape(row['drug'])}\s+", "", line, flags=re.IGNORECASE)
    return line[:1].upper() + line[1:]


def medicine_steps(gene: dict, module: str, display_name: str, anchor: str, headline: str, partly: bool) -> list[dict]:
    """A called gene pair's medicines that call for a step: an entry per medicine, those with the same text sharing
    one. A medicine with advice for several situations (clopidogrel) keeps each, the situation named in the text."""
    if gene.get("status") != "called":
        return []
    texts: dict[str, dict] = {}
    for row in gene.get("drug_rows") or []:
        if not calls_for_step(row):
            continue
        read = medicine_advice(row.get("conclusion") or "")
        effect = _effect(row)
        entry = texts.setdefault(row["drug"], {"effect": effect, "consequence": _not_twice(effect, read["consequence"]),
                                               "advice": [], "also_said": [], "no_advice": []})
        if read["advice"] and all(a["text"] != read["advice"] for a in entry["advice"]):
            entry["advice"].append({"word": advice_in_a_word(read["advice"]), "text": read["advice"],
                                    "situation": _situation(row)})
        entry["also_said"] += [s for s in read["also_said"] if s not in entry["also_said"]]
    # A situation where the guideline declines to advise is said, never left to read as "the same" (the lead, 2026-12-28).
    for row in gene.get("drug_rows") or []:
        if row.get("drug") in texts and row.get("recommendation_strength") == "no_recommendation":
            where = _situation(row)
            line = f"{where[:1].upper()}{where[1:]} the guideline gives no advice."
            if line not in texts[row["drug"]]["no_advice"]:
                texts[row["drug"]]["no_advice"].append(line)
    for entry in texts.values():
        said = " ".join(a["text"] for a in entry["advice"])
        entry["also_said"] = [s for s in entry["also_said"] if s.removeprefix("It notes that ").rstrip(".") not in said]
    shared: dict[str, dict] = {}
    for drug, entry in texts.items():
        plain = _unnamed(repr(entry), drug)
        shared.setdefault(plain, {"drugs": [], "own": entry})["drugs"].append(drug)
    steps = []
    for plain, line in shared.items():
        own, drugs = line["own"], line["drugs"]
        if len(drugs) > 1:
            own = {**own, "effect": own["effect"], "consequence": _unnamed(own["consequence"], drugs[0]),
                   "advice": [{**a, "text": _unnamed(a["text"], drugs[0])} for a in own["advice"]],
                   "also_said": [_unnamed(s, drugs[0]) for s in own["also_said"]]}
        steps.append({**own, "key": f"{module}|{gene['gene']}|{'|'.join(drugs)}|{plain}", "gene": gene["gene"], "rsid": None,
                      "genotype_str": "", "drugs": ", ".join(drugs).capitalize(),
                      "step": "; ".join(f"{a['word']}: {a['text']}" if a["word"] else a["text"] for a in own["advice"]) or NO_DOSE_ADVICE,
                      "result": headline, "partly": partly, "module": module, "display_name": display_name, "anchor": anchor})
    return steps


#: A single place's advice, in the module's sentence that also states the guideline's grade of it. A sentence without
#: the grade tells of another case ("with a change that leaves no working enzyme the advice is to avoid the medicine").
_PLACE_ADVISES = re.compile(r"\bthe advice (?:for this result )?is to (?P<what>[^,.]+)")
_GRADED = re.compile(r"\badvice it calls\b")
_ONLY_CHANGE = re.compile(r"\bwhere this is the only change found\b")
_WHOSE_COPIES = re.compile(r"\bof your (?:two )?copies\b")
_THEN_ADJUSTED = re.compile(r"^The dose is then adjusted\b")
#: What a text says of more changes than its own: how the guideline takes them together, and what a second one can do.
_SECOND_CHANGE = re.compile(r"^(?:A second\b.*\bchange\b|If another place\b|.*\badvice goes by the combined result\b)")


def place_advice(conclusion: str) -> dict:
    """What a single place's text says happens in the body, the guideline's graded advice for it, whether that advice
    holds only while no other change is found, and what the text says of a second change. ``advice`` is empty where the
    text gives none."""
    sentences = _SENTENCE_END.split((conclusion or "").strip())
    at = next((i for i, s in enumerate(sentences) if _PLACE_ADVISES.search(s) and _GRADED.search(s)), None)
    copies = next((i for i, s in enumerate(sentences) if _WHOSE_COPIES.search(s)), None)
    said = {"consequence": sentences[copies + 1] if copies is not None and copies + 1 < len(sentences) else "",
            "second": [s for s in sentences if _SECOND_CHANGE.search(s)], "advice": "", "word": "", "only_change": False}
    if at is None:
        return said
    what = _PLACE_ADVISES.search(sentences[at])["what"]
    then = [s for s in sentences[at + 1:at + 2] if _THEN_ADJUSTED.search(s)]
    word = "Avoid it" if what.startswith("avoid") else "Less" if "half the usual dose" in what else advice_in_a_word(what)
    return {**said, "advice": " ".join([sentences[at], *then]), "word": word,
            "only_change": bool(_ONLY_CHANGE.search(sentences[at]))}


def _what_happens(found: list[dict], said: list[dict]) -> str:
    """The places' own sentences on what happens in the body, each headed by its place where they differ."""
    of = {s["consequence"]: p["rsid"] for p, s in reversed(list(zip(found, said))) if s["consequence"]}
    texts = list(dict.fromkeys(s["consequence"] for s in said if s["consequence"]))
    return texts[0] if len(texts) == 1 else " ".join(f"{of[t]}: {t}" for t in texts)


def place_steps(answers: list[dict], module: str, display_name: str, anchor: str, guideline: frozenset[str]) -> list[dict]:
    """The medicines whose guideline has advice for a change read at a single place of a gene, one entry per medicine
    and gene; medicines with the same words share one. Advice given for "the only change found" is not repeated to
    someone with a second one: the module's own sentences on a second change stand instead."""
    shared: dict[str, dict] = {}
    for a in answers:
        found = [p for p in a["found"] if not p["restored"]]
        said = [place_advice(p["conclusion"]) for p in found]
        if a["level"] not in guideline or not any(s["advice"] for s in said):
            continue
        holds = [s for s in said if s["advice"] and not (s["only_change"] and len(a["found"]) > 1)]
        advice = [{"word": s["word"], "text": s["advice"], "situation": ""} for s in holds]
        if not advice:
            second = list(dict.fromkeys(t for s in said for t in s["second"]))
            advice = [{"word": "", "situation": "", "text": " ".join(
                [f"Changes were found at {len(a['found'])} places, and the module gives the guideline's advice for a single one.", *second])}]
        entry = {"effect": "; ".join(dict.fromkeys(p["result"] for p in found)),
                 "consequence": _what_happens(found, said),
                 "advice": [x for n, x in enumerate(advice) if x not in advice[:n]], "also_said": [], "no_advice": []}
        result = "; ".join(f"{p['rsid']} {p['genotype_str']}" for p in found)
        line = shared.setdefault(repr((a["gene"], result, entry)), {"drugs": [], "own": entry, "answer": a, "result": result})
        line["drugs"].append(a["drug"])
    return [{**line["own"], "key": f"{module}|{line['answer']['gene']}|{'|'.join(line['drugs'])}|{plain}", "gene": line["answer"]["gene"],
             "rsid": None, "genotype_str": "", "drugs": ", ".join(line["drugs"]).capitalize(), "place": True,
             "step": "; ".join(f"{x['word']}: {x['text']}" if x["word"] else x["text"] for x in line["own"]["advice"]),
             "result": line["result"], "partly": bool(line["answer"]["assumed"]), "module": module, "display_name": display_name,
             "undecided": len(line["answer"]["unread"]), "anchor": anchor} for plain, line in shared.items()]


def open_step(gene: dict, module: str, display_name: str, anchor: str) -> Optional[dict]:
    """An undecided gene with a change read that could matter for a medicine, or None."""
    drugs = gene.get("open_medicines") or []
    if gene.get("status") not in ("ambiguous", "not_assessable") or not drugs:
        return None
    return {"key": f"{module}|{gene['gene']}|{'|'.join(drugs)}", "gene": gene["gene"], "drugs": _any_of(drugs),
            "module": module, "display_name": display_name, "anchor": anchor}


def medicine_test_limits(modules: list[dict]) -> list[dict]:
    """The gene versions each medicine test knows (``gene``, ``versions_known``), once per gene: any other version is
    unseen and reads as one of them (`versions_limit`, `phenotype_section.html.j2`)."""
    genes = {g["gene"]: g["versions_known"] for m in modules for g in m.get("genes") or []
             if g.get("drug_rows") and g.get("versions_known")}
    return [{"gene": gene, "versions_known": known} for gene, known in genes.items()]


def shared_limits(summaries: list[dict], genes: Optional[set[str]] = None) -> list[dict]:
    """Every person's `medicine_test_limits`, once per gene; only ``genes`` where given."""
    found = {x["gene"]: x for summary in summaries for x in (summary.get("s") or {}).get("test_limits") or []}
    return [x for gene, x in sorted(found.items()) if genes is None or gene in genes]


def group_steps(summaries: list[dict]) -> dict:
    """The section's two tables from each person's summary (``{"label", "s"}``; one with an empty label for a single
    report): a line per result and step, its people in label order. The same gene with other medicines, or a position
    whose genotypes call for different steps, stays on lines of its own."""
    grouped: dict[str, dict[tuple[str, str], dict]] = {"steps": {}, "open_steps": {}}
    for summary in summaries:
        for kind, lines in grouped.items():
            for entry in (summary.get("s") or {}).get(kind) or []:
                if summary["label"] and entry.get("place"):     # a module's text to one reader, said of the people beside it
                    entry = {**entry, "consequence": of_person(entry["consequence"])}
                line = lines.setdefault((entry["key"], entry.get("step") or ""), {**entry, "people": []})
                line["people"].append({**entry, "label": summary["label"]})
    # One medicine's lines together, whoever has them.
    tables = {kind: sorted(lines.values(), key=lambda line: line.get("drugs") or "") for kind, lines in grouped.items()}
    # The genes behind this table's medicines, for the limit said above it: the page opens here (the model reviewer,
    # 2026-12-28).
    named = {line["gene"] for lines in tables.values() for line in lines if line.get("drugs")}
    return {**tables, "limits": shared_limits(summaries, named)}


def step_records(grouped: dict) -> dict:
    """The section as the run manifest keeps it, for check-report."""
    return {kind: [{"module": line["module"], "gene": line["gene"], "rsid": line.get("rsid"), "drugs": line.get("drugs"),
                    "effect": line.get("effect"), "step": line.get("step"),
                    "people": [p["label"] for p in line["people"]]} for line in grouped[kind]]
            for kind in ("steps", "open_steps")}
