"""The list of results that would call for a specific step (`action_steps`): what each medicine does in the body, what
the guideline tells the prescriber, and the warning the list never goes without.

Anton, 2026-12-26: "we have to give huge warnings that they have to first revalidate the results". Medicine rows are
called through `call_gene` on a panel shaped like CYP2C19 / clopidogrel, where CPIC's advice for a normal result (take
the ordinary dose) is strong too, and rendered through the real template."""

from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace
from typing import Optional

import polars as pl
import pytest

from just_dna_pipelines.annotation import report_logic
from just_dna_pipelines.annotation.action_steps import (
    NO_DOSE_ADVICE,
    advice_in_a_word,
    calls_for_step,
    group_steps,
    medicine_advice,
    medicine_steps,
    step_records,
)
from just_dna_pipelines.annotation.phenotype_caller import GeneDefinition, SiteEvidence, _write_calls, call_gene
from just_dna_pipelines.annotation.report_check import check_report
from just_dna_pipelines.annotation.report_logic import _build_variant
from just_dna_pipelines.annotation.run_manifest import run_manifest_path

COMMON, SLOW, FAST = "10:1", "10:2", "10:3"
WARNING = "Confirm with a medical lab or a doctor first. Never start, stop or change a medicine because of this page."


def _panel() -> GeneDefinition:
    """*1 and *17 carry G at COMMON, *2 is SLOW's A, *17 is FAST's T; *2 is the only version that is a risk."""
    def row(a: str, b: str, label: str, direction: str, strength: str) -> dict:
        return {"haplotype_a": a, "haplotype_b": b, "phenotype": label, "conclusion": f"{label}.", "direction": direction,
                "clin_sig": None, "drug": "clopidogrel", "response": label, "clinical_context": "ACS",
                "recommendation_strength": strength}
    return GeneDefinition(
        gene="CYP2C19", haplotype_alleles={"*1": {COMMON: "G"}, "*2": {COMMON: "G", SLOW: "A"}, "*17": {COMMON: "G", FAST: "T"}},
        site_meta={k: {"rsid": r, "ref": ref, "requires_callable": True, "alleles": {ref, alt}}
                   for k, r, ref, alt in ((COMMON, "rsC", "A", "G"), (SLOW, "rsS", "G", "A"), (FAST, "rsF", "C", "T"))},
        diplotypes=[row("*1", "*1", "Normal Metabolizer", "neutral", "strong"), row("*1", "*2", "Intermediate Metabolizer", "risk", "strong"),
                    row("*2", "*2", "Poor Metabolizer", "risk", "moderate"), row("*1", "*17", "Rapid Metabolizer", "neutral", "strong"),
                    row("*17", "*17", "Ultrarapid Metabolizer", "neutral", "strong"), row("*17", "*2", "Mixed Metabolizer", "risk", "no_recommendation")],
        structural_alleles=set())


def _call(slow: Optional[list[str]], fast: Optional[list[str]], evidence: str = "called"):
    gene = _panel()
    observed = {COMMON: ["G", "G"], SLOW: slow, FAST: fast}
    return call_gene("drug_response", gene, [
        SiteEvidence(chrom="10", start=int(k.split(":")[1]), rsid=gene.site_meta[k]["rsid"], ref=gene.site_meta[k]["ref"],
                     observed=o, evidence=evidence if o else "no_call", matched_by=None, restored_flank_bp=None) for k, o in observed.items()])


def _summary(tmp_path: Path, call) -> tuple[dict, list[dict]]:
    _write_calls([call], tmp_path / "drug_response_phenotypes.parquet")
    manifest = SimpleNamespace(modules=[SimpleNamespace(module="drug_response", kind="phenotype", phenotypes_path=None)])
    mods = report_logic.build_phenotype_report_data(manifest, tmp_path, {})
    return report_logic.build_opening_summary(None, [], [], mods, {}, {}), mods


def _html(summary: dict, mods: list[dict], variants: list[dict] = ()) -> str:
    return report_logic.report_environment().get_template("longevity_report.html.j2").render(
        report_title="t", report_description="d", preview_row_limit=10, user_name="t", sample_name="s", longevity=None,
        other_modules=[], pgx_modules=[], phenotype_modules=mods, credits=[], opening_summary=summary,
        confirm_first=group_steps([{"label": "", "s": summary}]), module_provenance=[], module_exclusions=[],
        module_display_names={})


@pytest.mark.parametrize(("slow", "fast", "listed"), [
    (["A", "G"], ["C", "C"], True),      # one slow copy
    (["A", "A"], ["C", "C"], True),      # two
    (["G", "G"], ["C", "C"], False),     # normal: strong advice, to take the ordinary dose
    (["G", "G"], ["C", "T"], False),     # rapid: the same
    (["A", "G"], ["C", "T"], False),     # a risk the guideline gives no recommendation for
], ids=["one-slow", "two-slow", "normal", "rapid", "no-recommendation"])
def test_a_medicine_is_listed_only_where_the_module_says_risk_and_the_guideline_advises(slow, fast, listed, tmp_path) -> None:
    call = _call(slow, fast)
    assert call.status == "called"
    summary, mods = _summary(tmp_path, call)
    assert [s["gene"] for s in summary["steps"]] == (["CYP2C19"] if listed else []) and summary["open_steps"] == []
    html = _html(summary, mods)
    assert (WARNING in html) is listed
    # The page opens on this table, so the versions the test knows stand in it, before any medicine (2026-12-28).
    head = html.split('id="confirm-first"')[1].split("<table")[0] if listed else ""
    assert ("can be wrong even when it looks clear" in head) is listed
    known = mods[0]["genes"][0]["versions_known"]
    assert summary["test_limits"] == [{"gene": "CYP2C19", "versions_known": known}] and known
    if listed:
        assert f"(CYP2C19: {', '.join(known)})" in head
    if listed:
        # This panel's texts hold no advice, and the report never makes any up.
        assert (summary["steps"][0]["drugs"], summary["steps"][0]["step"]) == ("Clopidogrel", NO_DOSE_ADVICE)
        assert NO_DOSE_ADVICE in html


# Shaped like drug_response 0.2.0's own texts, shortened.
START = "The enzyme does most of the work. One of your two copies carries *17. "
END = " It calls this advice moderate. Two other blockers depend less on this gene, and the guideline gives no advice for them."
FAST_BLOCKER = (START + "So the drug is likely cleared faster than usual: a standard dose is more likely to fail. The 2020 CPIC "
                "guideline advises the usual starting dose. Against the stomach bacterium H. pylori, it suggests the prescriber "
                "consider a dose of {drug} half again to twice as high." + END)
SLOW_ONE = (START + "So more of it stays in the blood. The 2023 CPIC guideline advises the usual starting dose, raised more slowly "
            "than usual, and a lower maintenance dose." + END)
SLOW_TWO = (START + "So much more of it stays in the blood. The 2023 CPIC guideline advises the prescriber to consider another "
            "antidepressant. If citalopram is still the right choice, it suggests a lower starting dose." + END)
HEART = ("These do not balance out, and the guideline counts the pair as slow. The measured rate of heart attacks is higher. For a "
         "heart attack, the 2022 CPIC guideline advises the prescriber against the ordinary dose, and names prasugrel as "
         "alternatives; prasugrel is not an option for someone who has had a stroke. It calls this advice strong, raised from "
         "moderate. This result alone does not justify a higher dose. This test reads only a few places.")
STROKE = ("Less active drug is made. After a stroke, the 2022 CPIC guideline suggests the prescriber consider a different "
          "platelet-blocking drug; it calls this advice moderate. It notes that prasugrel is not an option for someone who has had "
          "a stroke. This result alone does not justify a higher dose.")
LIMIT = ("Your two copies clear it slowly. For adults with this result, CPIC sets an upper limit on the starting dose; your "
         "prescriber can consider another statin.")


@pytest.mark.parametrize(("text", "word", "starts", "ends", "before"), [
    (FAST_BLOCKER, "Usual dose at first; more for some uses", "The 2020 CPIC", "twice as high.", "The drug is likely cleared"),
    (SLOW_ONE, "Usual dose at first, then less", "The 2023 CPIC", "a lower maintenance dose.", "More of it stays"),
    (SLOW_TWO, "Another medicine, or less of this one", "The 2023 CPIC", "a lower starting dose.", "Much more of it"),
    (HEART, "Another medicine", "For a heart attack", "had a stroke.", "The measured rate"),
    (STROKE, "Another medicine", "After a stroke", "platelet-blocking drug.", "Less active drug"),
    (LIMIT, "A limit on the starting dose", "For adults", "another statin.", "Your two copies"),
], ids=["more", "less", "another-or-less", "heart", "stroke", "limit"])
def test_the_advice_is_the_module_s_own_sentences_and_its_word_comes_from_them(text, word, starts, ends, before) -> None:
    """Anton, 2026-12-28: "I do not know if I have to take more or less or anything else"."""
    read = medicine_advice(text)
    assert read["advice"].startswith(starts) and read["advice"].endswith(ends) and read["consequence"].startswith(before)
    assert advice_in_a_word(read["advice"]) == word
    assert "calls this advice" not in read["advice"] + " ".join(read["also_said"])
    # A dose the text says is not justified is told as said, never as "more".
    assert ("This result alone does not justify a higher dose." in read["also_said"]) is (text in (HEART, STROKE))


@pytest.mark.parametrize("text", ["", "CYP2C19 *2/*2: Poor Metabolizer", "The guideline gives no advice for this medicine."])
def test_a_text_without_advice_gives_none(text: str) -> None:
    assert medicine_advice(text) == {"consequence": "", "advice": "", "also_said": []} and advice_in_a_word("") == ""


def test_an_advice_that_says_both_less_and_more_gets_no_word() -> None:
    assert advice_in_a_word("The guideline advises a lower starting dose, then a higher maintenance dose.") == ""


def _drug(drug: str, text: str, concise: str, context: str = "general") -> dict:
    return {"drug": drug, "conclusion": text, "concise": concise, "clinical_context": context, "direction": "risk",
            "recommendation_strength": "strong"}


def _steps(*rows: dict, headline: str = "Rapid Metabolizer") -> list[dict]:
    return medicine_steps({"gene": "CYP2C19", "status": "called", "drug_rows": list(rows)}, "m", "Medicines", "a", headline, False)


def test_medicines_with_one_text_share_a_line_and_a_medicine_keeps_each_situation() -> None:
    blockers = [_drug(d, FAST_BLOCKER.format(drug=d), f"{d.capitalize()} cleared faster than usual") for d in ("lansoprazole", "omeprazole")]
    clopidogrel = [_drug("clopidogrel", HEART, "Clopidogrel switched on less than usual", "ACS"),
                   _drug("clopidogrel", STROKE, "Clopidogrel switched on less than usual", "NVI")]
    first, second = _steps(*blockers, *clopidogrel)
    assert (first["drugs"], first["effect"]) == ("Lansoprazole, omeprazole", "Cleared faster than usual")
    assert "a dose of this medicine half again" in first["advice"][0]["text"] and "lansoprazole" not in str(first["advice"])
    assert [a["text"].split(",")[0] for a in second["advice"]] == ["For a heart attack", "After a stroke"]
    # Said in the first situation's advice already, and once however many situations repeat it.
    assert second["also_said"] == ["This result alone does not justify a higher dose."]


def test_people_whose_advice_differs_never_share_a_line() -> None:
    def person(label: str, text: str, result: str) -> dict:
        return {"label": label, "s": {"steps": _steps(_drug("citalopram", text, "Citalopram cleared slowly"), headline=result)}}
    grouped = group_steps([person("Dad", SLOW_ONE, "Intermediate"), person("Son", SLOW_TWO, "Poor"), person("Girl", SLOW_ONE, "Intermediate")])
    assert [[p["label"] for p in line["people"]] for line in grouped["steps"]] == [["Dad", "Girl"], ["Son"]]


def test_a_medicine_row_without_a_direction_is_not_guessed() -> None:
    row = {"drug": "simvastatin", "recommendation_strength": "strong", "direction": None}
    assert not calls_for_step(row) and calls_for_step({**row, "direction": "risk"})


def test_a_result_resting_only_on_unlisted_positions_is_not_listed(tmp_path) -> None:
    summary, _ = _summary(tmp_path, _call(["A", "G"], ["C", "C"], evidence="restored_hom_ref"))
    assert summary["inferred_calls"] and summary["steps"] == []


def test_an_undecided_gene_is_named_apart_only_where_a_change_that_matters_was_read(tmp_path) -> None:
    """The slow version's own change read, another place not: Mom's CYP2C19, rs4244285 unread."""
    slow = _call(["A", "G"], None)
    assert slow.status == "not_assessable" and slow.open_medicines == ["clopidogrel"]
    summary, mods = _summary(tmp_path, slow)
    assert summary["steps"] == [] and [s["drugs"] for s in summary["open_steps"]] == ["clopidogrel"]
    html = _html(summary, mods)
    assert WARNING in html and "Could matter, but the file cannot settle it" in html and "What happens in the body" not in html
    # rsC's G is read on both copies too, but the common version carries it: alone it names no medicine
    common = _call(None, ["C", "C"])
    assert common.status == "not_assessable" and common.markers_seen and common.open_medicines == []


def _variant(genotype: list[str], restored: bool = False, **fields) -> dict:
    return _build_variant({"rsid": "rs6025", "gene": "F5", "genotype": genotype, "module": "clots", "direction": "risk",
                           "phenotype": "Factor V Leiden, one copy", "genotype_evidence": "restored_hom_ref" if restored else "called",
                           **fields}, {})


def _module(variants: list[dict]) -> dict:
    return {"module_name": "clots", "display_name": "Blood clots", "variants": variants}


def test_a_position_is_listed_by_the_module_s_own_mark_never_by_its_tier_or_size() -> None:
    step = "Tell the doctor before surgery"
    marked = _variant(["C", "T"], actionability="actionable", conclusion_concise=step)
    others = [_variant(["C", "T"], actionability=a, flags=["tier:S"], effect_size=9.0) for a in (None, "modifiable", "preventable")]
    inferred = _variant(["C", "C"], restored=True, actionability="actionable", conclusion_concise=step)
    summary = report_logic.build_opening_summary(None, [_module([marked, *others, inferred])], [], [], {}, {})
    assert [(s["step"], s["genotype_str"]) for s in summary["steps"]] == [(step, marked["genotype_str"])]


def test_people_with_the_same_result_share_a_line_and_other_steps_keep_their_own() -> None:
    def person(label: str, step: str) -> dict:
        v = _variant(["C", "T"], actionability="actionable", conclusion_concise=step)
        return {"label": label, "s": report_logic.build_opening_summary(None, [_module([v])], [], [], {}, {})}
    grouped = group_steps([person("Anton", "See a doctor"), person("Livia", "Have a test"), person("Mia", "See a doctor")])
    assert [(line["step"], [p["label"] for p in line["people"]]) for line in grouped["steps"]] == [
        ("See a doctor", ["Anton", "Mia"]), ("Have a test", ["Livia"])]


@pytest.mark.parametrize(("old", "new", "outcome"), [
    ("", "", "passed"),
    (WARNING, "Results", "failed"),
    ('class="confirm-warning"', 'class="note"', "failed"),
    ('<section class="report-section" id="confirm-first"', '<section class="report-section" id="other"', "failed"),
    ("data-step=", "data-gone=", "failed"),
    ('<p class="confirm-warning" role="note">' + WARNING + "</p>",
     '<details><p class="confirm-warning" role="note">' + WARNING + "</p></details>", "failed"),
], ids=["as-rendered", "no-words", "no-class", "no-section", "no-line", "folded"])
def test_check_report_fails_a_list_without_its_warning(old: str, new: str, outcome: str, tmp_path: Path) -> None:
    summary, mods = _summary(tmp_path, _call(["A", "G"], ["C", "C"]))
    html = _html(summary, mods)
    assert old in html
    report = tmp_path / "report.html"
    report.write_text(html.replace(old, new) if old else html, encoding="utf-8")
    run_manifest_path(report).write_text(json.dumps(
        {"rows": [], "modules": [], "confirm_first": step_records(group_steps([{"label": "", "s": summary}]))}), encoding="utf-8")
    assert [f.outcome for f in check_report(report, layout=False) if f.check == "steps"] == [outcome]


def test_the_warning_stands_before_the_first_step_and_is_not_folded(tmp_path: Path) -> None:
    html = _html(*_summary(tmp_path, _call(["A", "A"], ["C", "C"])))
    section = re.search(r'<section class="report-section" id="confirm-first".*?</section>', html, re.S).group(0)
    assert section.index(WARNING) < section.index("<table") and "<details" not in section


def _card(*rows: dict) -> str:
    html = report_logic.report_environment().get_template("confirm_first_section.html.j2").render(
        confirm_first=group_steps([{"label": "", "s": {"steps": _steps(*rows)}}]))
    return " ".join(html.split())


def test_one_answer_for_every_situation_is_said_once_and_other_wordings_wait_in_a_fold() -> None:
    concise = "Clopidogrel switched on less than usual"
    html = _card(_drug("clopidogrel", HEART, concise, "ACS"), _drug("clopidogrel", STROKE, concise, "NVI"))
    seen, fold = html.split("<details>")
    assert html.count("Another medicine.") == 1 and "For a heart attack" in seen and "After a stroke" in fold
    assert "does not justify a higher dose" in seen


@pytest.mark.parametrize("third", ["moderate", "no_recommendation", None])
def test_the_fold_names_its_situations_and_one_without_advice_is_said(third) -> None:
    """The lead, 2026-12-28: "The same for other reasons to take it" was wrong for an intermediate CYP2C19 result, where
    the guideline declines to advise on other heart and circulation reasons; for a poor one it advises on all three."""
    concise = "Clopidogrel switched on less than usual"
    rows = [_drug("clopidogrel", HEART, concise, "CVI ACS PCI"), _drug("clopidogrel", STROKE, concise, "NVI")]
    if third:
        text = HEART.replace("For a heart attack", "For another heart reason") if third == "moderate" else "No advice is given."
        rows.append({**_drug("clopidogrel", text, concise, "CVI non-ACS non-PCI"), "recommendation_strength": third})
    html = _card(*rows)
    assert "other reasons to take it" not in html
    fold = "The same after a stroke, or for a neck or brain artery" + ("; and for other heart or circulation reasons" if third == "moderate" else "")
    assert f"<summary>{fold}</summary>" in html
    none = "For other heart or circulation reasons the guideline gives no advice."
    assert (none in html) is (third == "no_recommendation")
    assert third != "no_recommendation" or none not in html.split("<details>")[1].split("</details>")[0]


def test_a_consequence_does_not_open_by_repeating_the_effect_beside_it() -> None:
    from just_dna_pipelines.annotation.action_steps import _not_twice
    said = "The drug is likely cleared more slowly than usual: more of it stays in the blood."
    assert _not_twice("Cleared more slowly than usual", said) == "More of it stays in the blood."
    assert _not_twice("Works less", said) == said and _not_twice("", said) == said


def test_situations_with_different_answers_all_stay_in_sight() -> None:
    html = _card(_drug("x", HEART, "X slow", "ACS"), _drug("x", SLOW_ONE, "X slow", "other"))
    assert "<details" not in html and "Another medicine." in html and "Usual dose at first, then less." in html
    assert html.index('id="confirm-first"') < html.index("<h2>At a glance") if "<h2>At a glance" in html else True


def test_linking_the_people_of_a_comparison_leaves_a_medicines_advice_as_written() -> None:
    """The full seven-person page printed `{'label': 'Dad', 'row': None}` under each medicine: both used one key."""
    from just_dna_pipelines.annotation.compare_report import link_glance_to_rows
    people = [{"label": name, "s": {"steps": _steps(_drug("clopidogrel", HEART, "Clopidogrel switched on less than usual", "CVI ACS PCI"))}}
              for name in ("Dad", "Son")]
    link_glance_to_rows(people, [], [])
    html = report_logic.report_environment().get_template("confirm_first_section.html.j2").render(confirm_first=group_steps(people))
    assert "This result alone does not justify a higher dose." in html
    assert "genotype_str" not in html and "label&#39;" not in html


def test_a_position_s_own_step_reaches_the_list_from_the_module_s_annotations_table() -> None:
    """The compiler writes `conclusion_concise` to annotations.parquet and never to weights.parquet: left out of the
    join, every marked position read "Show this result to a doctor" (Cholesterol and blood fats 3.0.17, 2026-12-29)."""
    step = "Have lipoprotein(a) measured once"
    weights = pl.DataFrame({"rsid": ["rs1", "rs1"], "variant_key": ["rs1", "rs1"], "genotype": [["A", "G"], ["A", "A"]],
                            "phased": [False, False], "actionability": ["actionable", None], "direction": ["risk", "neutral"]})
    texts = pl.DataFrame({"variant_key": ["rs1", "rs1"], "genotype": ["A/G", "A/A"], "gene": ["LPA", "LPA"],
                          "phenotype": ["one G", "no G"], "conclusion_concise": [step, None]})
    rows = report_logic._join_annotations(weights.lazy(), texts.lazy(), "lipids").collect().to_dicts()
    variants = [_build_variant({**r, "module": "lipids", "genotype_evidence": "called"}, {}) for r in rows]
    steps = report_logic.build_opening_summary(None, [_module(variants)], [], [], {}, {})["steps"]
    assert [(s["genotype_str"], s["step"]) for s in steps] == [("A/G", step)]
