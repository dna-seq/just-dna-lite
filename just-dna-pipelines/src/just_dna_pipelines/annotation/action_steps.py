"""The few results that would call for a specific step, listed first and under a warning (Anton, 2026-12-26).

They asked for recommendations beyond "live healthily", and then, of the list: "we have to give huge warnings that
they have to first revalidate the results ... we actually mean it as we are research grade and it can fully happen
that with additional data the conclusions of recommendations can change". So the section never stands without its
warning (`confirm_first_section.html.j2`), and check-report fails a page where it does.

A result is listed only where its module says so, never from an effect's size, a tier or a label:

* a position read from the file whose genotype the module marks ``actionability: actionable`` (the format's closed
  vocabulary); the step is the module's own short text (``conclusion_concise``);
* a called gene pair with a medicine row whose recommendation is strong or moderate **and** whose ``direction`` is
  ``risk``. The strength alone is not enough: CPIC's "take the ordinary dose" for a normal result is strong too.

A gene the file could not decide is listed apart where a change was read that the module's rules make a risk
(`phenotype_caller.open_medicines`). Results resting only on positions the file does not list are left out.
"""

from __future__ import annotations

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
    if v.get("actionability") != ACTIONABLE or v.get("restored"):
        return None
    return {**links, "key": f"{module}|{v.get('rsid') or v.get('gene')}", "gene": v.get("gene"), "rsid": v.get("rsid"),
            "genotype_str": v.get("genotype_str"), "step": v.get("conclusion_concise") or NO_STEP_TEXT,
            "result": v.get("phenotype") or "", "partly": False, "module": module, "display_name": display_name,
            "anchor": anchor}


def medicine_step(gene: dict, module: str, display_name: str, anchor: str, headline: str, partly: bool) -> Optional[dict]:
    """A called gene pair's medicines that call for a step, as one entry, or None."""
    drugs = list(dict.fromkeys(d["drug"] for d in gene.get("drug_rows") or [] if calls_for_step(d)))
    if gene.get("status") != "called" or not drugs:
        return None
    return {"key": f"{module}|{gene['gene']}|{'|'.join(drugs)}", "gene": gene["gene"], "rsid": None, "genotype_str": "",
            "step": f"Show this result to the prescriber before taking {_any_of(drugs)}",
            "result": headline, "partly": partly, "module": module, "display_name": display_name, "anchor": anchor}


def open_step(gene: dict, module: str, display_name: str, anchor: str) -> Optional[dict]:
    """An undecided gene with a change read that could matter for a medicine, or None."""
    drugs = gene.get("open_medicines") or []
    if gene.get("status") not in ("ambiguous", "not_assessable") or not drugs:
        return None
    return {"key": f"{module}|{gene['gene']}|{'|'.join(drugs)}", "gene": gene["gene"], "drugs": _any_of(drugs),
            "module": module, "display_name": display_name, "anchor": anchor}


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
    return {kind: list(lines.values()) for kind, lines in grouped.items()}


def step_records(grouped: dict) -> dict:
    """The section as the run manifest keeps it, for check-report."""
    return {kind: [{"module": line["module"], "gene": line["gene"], "rsid": line.get("rsid"), "step": line.get("step"),
                    "people": [p["label"] for p in line["people"]]} for line in grouped[kind]]
            for kind in ("steps", "open_steps")}
