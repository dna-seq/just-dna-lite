"""`pipelines check-report` (RM18): a rendered report checked against its run manifest.

Anton, 2026-12-14: move what the reviewer checks by hand into code. A fixture report is rendered by the real
template, its manifest by the real builder; each tampering below must be caught, with the row named.
"""

import json
from pathlib import Path

import pytest

from just_dna_pipelines.annotation.report_check import _check_ancestry_summaries, _check_evidence, check_report, exit_code, parse_html
from just_dna_pipelines.annotation.report_logic import (
    _build_variant,
    apply_ancestry_match,
    apply_effect_bars,
    apply_trait_labels,
    apply_weight_visibility,
    module_coverage_notes,
    report_environment,
)
from just_dna_pipelines.annotation.run_manifest import build_run_manifest, run_manifest_path, write_run_manifest


def _study(pmid: str, ancestry: list[str], population: str = "") -> dict:
    return {"pmid": pmid, "population": population, "conclusion": "c", "study_design": "gwas", "ancestry": ancestry}


def _rows() -> list[dict]:
    def row(rsid, genotype, unit, studies, **extra):
        return _build_variant({"rsid": rsid, "gene": "G", "genotype": genotype, "module": "m", "weight": 0.0,
                               "state": "significant", "direction": "risk", "effect_size": 1.3,
                               "effect_measure": "OR", "effect_allele": "T", "trait_efo_id": "MONDO_1",
                               "effect_unit": unit, "phenotype": f"{rsid} finding", **extra}, {rsid: studies})
    return [
        row("rs1", ["C", "T"], "per copy of the effect allele", [_study("1", ["EUR"]), _study("1", ["EUR"])]),
        row("rs2", ["T", "T"], "model not stated", [_study("2", [], "European and Asian samples")]),
        row("rs3", ["C", "C"], "per copy; per copy not stated", [_study("3", ["EAS"]), _study("4", [], "Han")]),
        row("rs4", ["C", "T"], None, [_study("5", [], "")]),
    ]


def _render(tmp_path: Path, rows: list[dict]) -> Path:
    apply_weight_visibility(rows, False)
    apply_effect_bars(rows)
    apply_trait_labels(rows, "Module M")
    counts = apply_ancestry_match(rows, "EUR")
    module = {"module_name": "m", "display_name": "M", "variants": rows,
              "summary": {"total_variants": len(rows), "directional": True, "weighted": False, "total_positive": 0,
                          "total_negative": 0, "total_weight": 0.0, "total_restored": 0, "ancestry_counts": counts}}
    ancestry = {"superpopulation": "EUR", "confidence": 1.0}
    html = report_environment().get_template("longevity_report.html.j2").render(
        report_title="T", user_name="u", sample_name="s", preview_row_limit=50, other_modules=[module],
        sample_ancestry=ancestry, sample_superpopulation="EUR", sample_ancestry_words="European")
    report = tmp_path / "m_20261214_120000.html"
    report.write_text(html, encoding="utf-8")
    write_run_manifest(build_run_manifest(report_path=report, sample_name="s", module_provenance=[],
                                          registry_ids={}, sections=[module], sample_ancestry=ancestry), report)
    return report


def test_a_correct_report_passes_every_check(tmp_path: Path) -> None:
    findings = check_report(_render(tmp_path, _rows()), layout=False)
    failed = [f for f in findings if f.outcome == "failed"]
    assert not failed, failed
    assert {f.check for f in findings} >= {"evidence", "bars", "ancestry", "columns"}
    assert exit_code(findings) == 0


def test_one_paper_on_two_lines_and_a_preprint_by_doi_pass(tmp_path: Path) -> None:
    """The seven-person report of 2026-12-25 failed on two right rows: a folded line's "2 analyses with the same
    details" ran into its PubMed id and read as a second paper, and a preprint has no PubMed id at all."""
    def row(rsid, studies):
        return _build_variant({"rsid": rsid, "gene": "G", "genotype": ["C", "T"], "module": "m", "weight": 0.0,
                               "state": "significant", "direction": "neutral", "phenotype": "x"}, {rsid: studies})
    one = _study("34887591", ["EUR"], "Graham 2021")
    preprint = {**_study("", ["EAS"], "Japanese"), "doi": "10.21203/rs.3.rs-6869504/v1"}
    report = _render(tmp_path, [row("rs1", [one, one, {**one, "conclusion": "another"}]), row("rs2", [preprint])])
    html = report.read_text(encoding="utf-8")
    assert "2 analyses with the same details" in html and "pubmed.ncbi.nlm.nih.gov/NONE" not in html
    assert 'href="https://doi.org/10.21203/rs.3.rs-6869504/v1"' in html
    failed = [f for f in check_report(report, layout=False) if f.outcome == "failed" and f.check == "evidence"]
    assert not failed, failed


@pytest.mark.parametrize(("old", "new", "check", "row"), [
    ("1 paper, 2 analyses", "3 papers, 2 analyses", "evidence", "rs1"),
    ("European and Asian samples (population not coded)", "Population not specified", "evidence", "rs2"),
    ("✓ studies include your ancestry (EUR)", "⚠ no study in your ancestry (EUR)", "ancestry", "rs1"),
    ("− lower odds", "− lower odds", "bars", "rs1"),
    ("<th>Finding<span", "<th>Result<span", "columns", "table"),
], ids=["paper-count", "population-hidden", "ancestry-mark", "sign-wraps", "column-missing"])
def test_each_tampering_is_caught_and_names_its_row(tmp_path: Path, old: str, new: str, check: str, row: str) -> None:
    report = _render(tmp_path, _rows())
    html = report.read_text(encoding="utf-8")
    assert old in html, old
    report.write_text(html.replace(old, new, 1), encoding="utf-8")
    findings = check_report(report, layout=False)
    failed = [f for f in findings if f.outcome == "failed"]
    assert any(f.check == check and row in f.where for f in failed), failed
    assert exit_code(findings) == 1


@pytest.mark.parametrize(("cell", "outcome"), [("Labrador Retrievers", "passed"), ("Poodles", "failed")])
def test_an_animal_s_breed_is_held_to_the_studies_table_without_the_note(cell: str, outcome: str) -> None:
    evidence = parse_html(f'<td class="evidence-cell"><small>{cell}</small> 1 paper</td>').find_all("td")[0]
    found = _check_evidence("rs1", evidence, [{"pmid": "1", "population": "Labrador Retrievers (310 dogs)"}],
                            {"evidence": {"population_coverage": "text"}})
    assert [f.outcome for f in found] == ["passed", outcome]


def test_a_bar_on_a_row_without_a_per_copy_model_fails(tmp_path: Path) -> None:
    report = _render(tmp_path, _rows())
    html = report.read_text(encoding="utf-8")
    # Give rs2 (no stated model, shown as a study dot) a bar copied from rs1's row.
    bar = html[html.index('<div class="effect-bar-cell">'):html.index("</div>", html.index('<div class="effect-bar-cell">')) + 6]
    reported = html.index("Study: 1.3× the odds for allele T")
    start = html.rindex('<div class="study-estimate', 0, reported)
    end = html.index("</div>", reported) + len("</div>")
    report.write_text(html[:start] + bar + html[end:], encoding="utf-8")
    failed = [f for f in check_report(report, layout=False) if f.outcome == "failed"]
    assert any(f.check == "bars" and "rs2" in f.where for f in failed), failed


@pytest.mark.parametrize("sentence", [
    "No study of these results gives a population to compare with your ancestry.",
    "The studies behind these results do not say which population they studied, so they cannot be set against your ancestry.",
    "1 of 4 results read from your file rest on studies that include your ancestry. For 1, no study names its ancestry.",
    "Of the 5 results read from your file whose studies carry ancestry codes, 1 include your ancestry.",
    "Of the 2 results read from your file whose studies carry ancestry codes, 2 include your ancestry.",
], ids=["no-population", "no-population-2026-12-21", "old-wording", "wrong-denominator", "wrong-matches"])
def test_a_section_summary_contradicting_its_rows_fails(tmp_path: Path, sentence: str) -> None:
    """The model reviewer on 8bb9ea7: the old template's "no study names its ancestry" passed the check; the
    counts it states are now compared with the rows read directly."""
    report = _render(tmp_path, _rows())
    html = report.read_text(encoding="utf-8")
    start = html.index('<p class="section-intro ancestry-summary">')
    end = html.index("</p>", start)
    report.write_text(html[:start] + f'<p class="section-intro ancestry-summary">{sentence}' + html[end:],
                      encoding="utf-8")
    failed = [f for f in check_report(report, layout=False) if f.outcome == "failed"]
    assert any(f.check == "ancestry" and "section summary" in f.where for f in failed), failed


def test_no_manifest_and_no_browser_are_not_assessed_never_passed(tmp_path: Path, monkeypatch) -> None:
    report = _render(tmp_path, _rows())
    report.with_name(report.stem + ".manifest.json").unlink()
    monkeypatch.setattr("just_dna_pipelines.annotation.report_check._chromium", lambda: None)
    findings = check_report(report, layout=True)
    assert {(f.check, f.outcome) for f in findings} >= {("manifest", "not_assessed"), ("layout", "not_assessed")}
    assert exit_code(findings) in (1, 4)


def test_an_effect_header_with_its_scale_line_still_counts_as_effect(tmp_path: Path) -> None:
    """Skin 0.3.1: the Effect header holds its unit after a <br>; the column check read it as a missing Effect."""
    rows = _rows()
    for v in rows:
        v["effect_measure"], v["effect_size"] = "beta", 0.27
        v["effect_unit"] = "points on a 0 (blue) to 6 (dark brown) scale per copy"
    findings = check_report(_render(tmp_path, rows), layout=False)
    assert not [f for f in findings if f.check == "columns" and f.outcome == "failed"]


# --- Empty displays (the model reviewer, 2026-12-18: "The checker produced zero checks on these empty displays")

_PANEL_COVERAGE = {"sites": 57_643, "read": 0, "other_genotype": 31, "called": 31}


def _render_empty_panel(tmp_path: Path) -> Path:
    panel = {"module_name": "cancer", "display_name": "Cancer", "variants": [],
             "summary": {"total_variants": 0, "clinvar_panel_positions": 40_000, "directional": True}}
    provenance = [{"name": "cancer", "coverage": _PANEL_COVERAGE}]
    html = report_environment().get_template("longevity_report.html.j2").render(
        report_title="T", user_name="u", sample_name="s", preview_row_limit=50, other_modules=[panel],
        coverage_notes=module_coverage_notes(provenance))
    report = tmp_path / "cancer_20261218_120000.html"
    report.write_text(html, encoding="utf-8")
    write_run_manifest(build_run_manifest(report_path=report, sample_name="s", module_provenance=provenance,
                                          registry_ids={}, sections=[panel]), report)
    return report


def test_an_empty_panel_is_checked_and_passes(tmp_path: Path) -> None:
    findings = [f for f in check_report(_render_empty_panel(tmp_path), layout=False) if f.check == "empty"]
    assert [(f.outcome, f.where) for f in findings] == [("passed", "empty section cancer")]


@pytest.mark.parametrize(("old", "new", "said"), [
    ("This is not a clean bill of health.", "That is reassuring, but it is not a clean bill of health.", "reassuring"),
    ('data-called="31"', 'data-called="310"', "the run counted 31"),
    ('data-sites="57643"', 'data-sites="7"', "says 31 of 7"),
], ids=["all-clear-word", "calls-not-the-run's", "more-calls-than-positions"])
def test_each_empty_panel_tampering_is_caught(tmp_path: Path, old: str, new: str, said: str) -> None:
    report = _render_empty_panel(tmp_path)
    html = report.read_text(encoding="utf-8")
    assert old in html, old
    report.write_text(html.replace(old, new, 1), encoding="utf-8")
    failed = [f for f in check_report(report, layout=False) if f.outcome == "failed"]
    assert [f.check for f in failed] == ["empty"] and said in failed[0].detail, failed


def test_an_empty_section_beside_manifest_rows_fails(tmp_path: Path) -> None:
    report = _render_empty_panel(tmp_path)
    path = run_manifest_path(report)
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest["rows"].append({"module": "cancer", "rsid": "rs1", "genotype": "C/T", "call_status": "called"})
    path.write_text(json.dumps(manifest), encoding="utf-8")
    failed = [f for f in check_report(report, layout=False) if f.outcome == "failed"]
    assert [f.check for f in failed] == ["empty"] and "manifest records 1 rows" in failed[0].detail


# --- A Finding stating a per-copy estimate over an effect shown "as reported" (coronary 2.4.1, MECOM rs11721038)

def test_a_per_copy_finding_over_an_as_reported_effect_fails(tmp_path: Path) -> None:
    report = _render(tmp_path, _rows())
    path = run_manifest_path(report)
    manifest = json.loads(path.read_text(encoding="utf-8"))
    rs1 = next(r for r in manifest["rows"] if r["rsid"] == "rs1")
    assert rs1["effect"]["model"] == "per_copy" and rs1["call_status"] == "called"
    rs1["result"] = "Lower odds: 1 C (OR 0.956/copy)"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    assert [f.outcome for f in check_report(report, layout=False) if f.check == "per_copy"] == ["passed"]
    rs1["effect"] = {**rs1["effect"], "model": "as_reported",
                     "missing": "the structured study unit (effect_unit) is missing or does not say per copy"}
    path.write_text(json.dumps(manifest), encoding="utf-8")
    failed = [f for f in check_report(report, layout=False) if f.check == "per_copy"]
    assert [(f.outcome, f.where.split()[0]) for f in failed] == [("failed", "rs1")]
    rs1["call_status"] = "inferred"  # shown as reported on purpose: not judged
    path.write_text(json.dumps(manifest), encoding="utf-8")
    assert not [f for f in check_report(report, layout=False) if f.check == "per_copy"]


def test_a_per_copy_finding_withheld_by_the_modules_own_flag_is_not_a_contradiction(tmp_path: Path) -> None:
    """lipidmetabolism 3.0.1: three strand-ambiguous sites (C/G, A/T) flagged strand_unconfirmed say "SD/copy"
    in their Finding and are shown as reported on purpose."""
    report = _render(tmp_path, _rows())
    path = run_manifest_path(report)
    manifest = json.loads(path.read_text(encoding="utf-8"))
    rs1 = next(r for r in manifest["rows"] if r["rsid"] == "rs1")
    rs1["result"] = "Higher LDL: 1 T (+0.0169 SD/copy)"
    rs1["effect"] = {**rs1["effect"], "model": "as_reported",
                     "missing": "the module marks this allele's orientation as unconfirmed (strand_unconfirmed)"}
    path.write_text(json.dumps(manifest), encoding="utf-8")
    assert [f.outcome for f in check_report(report, layout=False) if f.check == "per_copy"] == ["passed"]


@pytest.mark.parametrize(("old", "new", "said"), [
    ('data-kind="dot"', 'data-kind="words"', "the run recorded 'dot'"),
    ('<span class="effect-dot"', '<span class="effect-gone"', "without its mark"),
], ids=["kind-not-the-run's", "dot-missing"])
def test_each_study_estimate_tampering_is_caught(tmp_path: Path, old: str, new: str, said: str) -> None:
    report = _render(tmp_path, _rows())
    html = report.read_text(encoding="utf-8")
    assert old in html, old
    report.write_text(html.replace(old, new, 1), encoding="utf-8")
    failed = [f for f in check_report(report, layout=False) if f.outcome == "failed" and f.check == "study"]
    assert failed and said in failed[0].detail, failed


def test_an_unresolved_allele_showing_the_readers_count_fails(tmp_path: Path) -> None:
    rows = _rows()
    rows[1]["flags"] = ["strand_unconfirmed"]
    rows[1]["no_bar"] = "strand_unconfirmed"
    rows[1]["effect_copies"] = None  # as `_build_variant` leaves a strand_unconfirmed row
    rows[1]["genotype_marks"] = [{**m, "effect": False} for m in rows[1]["genotype_marks"]]
    report = _render(tmp_path, rows)
    html = report.read_text(encoding="utf-8")
    assert 'data-kind="unresolved"' in html
    assert [f.outcome for f in check_report(report, layout=False) if f.check == "study" and "rs2" in f.where] == ["passed"]
    cut = html.index('data-kind="unresolved"')
    end = html.index("</div>", cut)
    report.write_text(html[:end] + '<small>You carry 1 of 2 T</small>' + html[end:], encoding="utf-8")
    failed = [f for f in check_report(report, layout=False) if f.outcome == "failed" and f.check == "study"]
    assert failed and "allele count" in failed[0].detail


def test_per_allele_beside_an_unstated_dosage_model_fails(tmp_path: Path) -> None:
    """Fuchs rs11659764 read "Study OR 7.15 per A" beside "The study did not specify how the effect changes with each
    copy" (the model reviewer, 2026-12-19)."""
    report = _render(tmp_path, _rows())
    html = report.read_text(encoding="utf-8")
    assert "<strong>1.3×</strong> the odds for allele T" in html
    assert [f.outcome for f in check_report(report, layout=False) if f.check == "study" and "rs2" in f.where] == ["passed"]
    report.write_text(html.replace("<strong>1.3×</strong> the odds for allele T", "<strong>1.3×</strong> the odds per T", 1), encoding="utf-8")
    failed = [f for f in check_report(report, layout=False) if f.outcome == "failed" and f.check == "study"]
    assert failed and "per <allele>" in failed[0].detail


@pytest.mark.parametrize(("inject", "said"), [
    ("mark", "marked on the reader's genotype"),
    ("copies", "copies counted"),
], ids=["bold-letter", "copies-row"])
def test_an_unresolved_allele_marked_or_counted_on_the_page_fails(tmp_path: Path, inject: str, said: str) -> None:
    """Lipid rs28601761 (the model reviewer, 2026-12-19): no effect plot, yet a bold letter titled "The allele the
    study measured". Judged from the page, so a manifest that agrees with the page cannot hide it."""
    rows = _rows()
    rows[1]["flags"] = ["strand_unconfirmed"]
    rows[1]["no_bar"] = "strand_unconfirmed"
    rows[1]["effect_copies"] = None
    rows[1]["genotype_marks"] = [{**m, "effect": False} for m in rows[1]["genotype_marks"]]
    report = _render(tmp_path, rows)
    html = report.read_text(encoding="utf-8")
    assert [f.outcome for f in check_report(report, layout=False) if f.check == "study" and "rs2" in f.where] == ["passed"]
    if inject == "mark":
        html = html.replace('<td class="genotype-cell" data-label="Your genotype">T/T<br>', '<td class="genotype-cell" data-label="Your genotype"><strong class="effect-allele">T</strong>/T<br>', 1)
    else:
        start = html.index('class="variant-detail', html.index('data-kind="unresolved"'))
        cut = html.index("<tr>", start)
        html = html[:cut] + "<tr><th>Copies of the version the study measured</th><td>2 of 2 (T)</td></tr>" + html[cut:]
    report.write_text(html, encoding="utf-8")
    failed = [f for f in check_report(report, layout=False) if f.outcome == "failed" and f.check == "study"]
    assert failed and said in failed[0].detail, failed


# --- A comparison's manifest (compare_report.write_comparison) lists module names and no rows

def test_a_comparison_manifest_is_read_as_one_not_a_run_manifest(tmp_path: Path) -> None:
    """A comparison page beside its own manifest crashed `_check_empty_displays` (its `modules` are names, not
    records). Its page checks still run; checks against the run's rows are said not assessed, never passed."""
    report = _render_empty_panel(tmp_path)
    run_manifest_path(report).write_text(json.dumps(
        {"kind": "comparison", "samples": ["a", "b"], "labels": ["A", "B"], "modules": ["cancer"],
         "not_compared": [], "versions_differ": {}, "counts": {}}), encoding="utf-8")
    findings = check_report(report, layout=False)
    assert ("manifest", "not_assessed") in {(f.check, f.outcome) for f in findings}
    assert any("comparison" in f.detail for f in findings if f.check == "manifest")
    assert [(f.outcome, f.where) for f in findings if f.check == "empty"] == [("passed", "empty section cancer")]


def test_a_tag_shown_as_text_is_a_failure_and_look_alikes_are_not() -> None:
    """The sleep cohort page showed `<span title="…">35 reads here</span>` as text on 332 rows (2026-12-24)."""
    from just_dna_pipelines.annotation.report_check import _check_shown_markup, parse_html

    def outcome(body: str) -> tuple[str, str]:
        [finding] = _check_shown_markup(parse_html(f"<html><body>{body}</body></html>"))
        return finding.outcome, finding.detail

    assert outcome('<td>&lt;span title="How many reads"&gt;35 reads here&lt;/span&gt;</td>')[0] == "failed"
    assert "2 HTML tag(s)" in outcome("<p>&lt;span&gt;x&lt;/span&gt;</p>")[1]
    assert "1 program record(s)" in outcome("<p>{&#39;label&#39;: &#39;Dad&#39;, &#39;row&#39;: None}</p>")[1]
    # Rendered markup, a symbolic allele, a comparison sign and a script's own text are no finding.
    assert outcome('<td><span title="How many reads">35 reads here</span></td>')[0] == "passed"
    assert outcome("<td>&lt;DEL:1&gt; and &lt;CNV:TR:7&gt;, p &lt; 0.05 &gt; 0</td>")[0] == "passed"
    assert outcome('<script>var t = "<span>x</span>";</script><p>fine</p>')[0] == "passed"


def test_a_variant_two_modules_list_is_checked_against_each_module_s_own_record(tmp_path: Path) -> None:
    """A report of every module failed 50 rows (rs429358, rs7412, ...) because a page row was held to the record of
    the same rsID and genotype in another module: here module a draws a per-copy bar for rs9, module b shows the
    study's figure for the same genotype, and each row must meet its own module's record (2026-12-24)."""
    def row(module: str, unit: str) -> dict:
        return _build_variant({"rsid": "rs9", "gene": "G", "genotype": ["C", "T"], "module": module, "weight": 0.0,
                               "state": "significant", "direction": "risk", "effect_size": 1.3, "effect_measure": "OR",
                               "effect_allele": "T", "trait_efo_id": "MONDO_1", "effect_unit": unit,
                               "phenotype": f"rs9 finding in {module}"}, {"rs9": [_study("9", ["EUR"])]})
    modules = []
    for name, unit in (("a", "per copy of the effect allele"), ("b", "model not stated")):
        rows = [row(name, unit)]
        apply_weight_visibility(rows, False)
        apply_effect_bars(rows)
        apply_trait_labels(rows, f"Module {name}")
        counts = apply_ancestry_match(rows, "EUR")
        modules.append({"module_name": name, "display_name": name.upper(), "variants": rows,
                        "summary": {"total_variants": 1, "directional": True, "weighted": False, "total_positive": 0,
                                    "total_negative": 0, "total_weight": 0.0, "total_restored": 0,
                                    "ancestry_counts": counts}})
    ancestry = {"superpopulation": "EUR", "confidence": 1.0}
    html = report_environment().get_template("longevity_report.html.j2").render(
        report_title="T", user_name="u", sample_name="s", preview_row_limit=50, other_modules=modules,
        sample_ancestry=ancestry, sample_superpopulation="EUR", sample_ancestry_words="European")
    report = tmp_path / "two_20261224_120000.html"
    report.write_text(html, encoding="utf-8")
    write_run_manifest(build_run_manifest(report_path=report, sample_name="s", module_provenance=[],
                                          registry_ids={}, sections=modules, sample_ancestry=ancestry), report)
    assert 'id="module-a"' in html and 'id="module-b"' in html
    findings = check_report(report, layout=False)
    failed = [f for f in findings if f.outcome == "failed"]
    assert not failed, failed
    assert sum(f.check == "bars" and "rs9" in f.where for f in findings) >= 2


@pytest.mark.parametrize(("greyed", "outcome"), [(" all-inferred", "passed"), ("", "failed")])
def test_a_row_greyed_as_inferred_for_everyone_is_not_counted_as_read(greyed, outcome) -> None:
    """A short comparison table keeps such rows in place (Anton, 2026-12-27); the section's sentence is about read ones."""
    page = ('<section class="report-section"><p class="ancestry-summary">No study of these results gives a population.</p>'
            f'<table><tbody id="m"><tr class="variant-summary compare-row{greyed}"><td class="evidence-cell">European</td></tr>'
            "</tbody></table></section>")
    assert [f.outcome for f in _check_ancestry_summaries(parse_html(page))] == [outcome]
