"""The list of results that would call for a specific step (`action_steps`) and the warning it never goes without.

Anton, 2026-12-26: "we have to give huge warnings that they have to first revalidate the results". Medicine rows are
called through `call_gene` on a panel shaped like CYP2C19 / clopidogrel, where CPIC's advice for a normal result (take
the ordinary dose) is strong too, and rendered through the real template."""

from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace
from typing import Optional

import pytest

from just_dna_pipelines.annotation import report_logic
from just_dna_pipelines.annotation.action_steps import calls_for_step, group_steps, step_records
from just_dna_pipelines.annotation.phenotype_caller import GeneDefinition, SiteEvidence, _write_calls, call_gene
from just_dna_pipelines.annotation.report_check import check_report
from just_dna_pipelines.annotation.report_logic import _build_variant
from just_dna_pipelines.annotation.run_manifest import run_manifest_path

COMMON, SLOW, FAST = "10:1", "10:2", "10:3"
WARNING = "Do not act on these results without confirmation by a medical lab or a doctor. And we are serious about this!"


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
        module_display_names={}, umami_script_tag="")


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
    if listed:
        assert summary["steps"][0]["step"] == "Show this result to the prescriber before taking clopidogrel"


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
    assert WARNING in html and "Could matter, but the file cannot settle it" in html and "Then:</span>" not in html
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
], ids=["as-rendered", "no-heading", "no-box", "no-section", "no-line"])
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
    assert section.index(WARNING) < section.index("Then:") and "<details" not in section
    assert "Never start, stop or change a medicine because of this page" in section
    assert html.index('id="confirm-first"') < html.index("<h2>At a glance") if "<h2>At a glance" in html else True
