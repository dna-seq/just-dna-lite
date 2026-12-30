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
* a called gene pair with a medicine row whose recommendation is strong or moderate **and** whose ``direction`` is
  ``risk``. The strength alone is not enough: CPIC's "take the ordinary dose" for a normal result is strong too.

A gene the file could not decide is listed apart where a change was read that the module's rules make a risk
(`phenotype_caller.open_medicines`). Results resting only on positions the file does not list are left out.
"""

from __future__ import annotations

import re
from typing import Optional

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
