"""A report for several people (RM20): rows joined by position, labelled per person, versions checked.

Each sample's view model is built the way `report_logic.build_report_context` builds it (variants through
`_build_variant`), and the comparison is rendered through the real report template.
"""

from __future__ import annotations

import base64
import json
import re
from pathlib import Path
from typing import Optional

import numpy as np
import polars as pl
import pytest
from typer.testing import CliRunner
from kinship_fixtures import NO_HARD_REGIONS, child, founder, make_genome, write_sample

from just_dna_pipelines import kinship
from just_dna_pipelines.annotation import compare_report, module_prs, report_logic, restoration
from just_dna_pipelines.annotation.hf_modules import AnnotationManifest, ModuleInfo
from just_dna_pipelines.cli import app as cli_app
from just_dna_pipelines.annotation.restoration import unread_sites_path
from just_dna_pipelines.lite_mcp import samples as sample_details
from just_dna_pipelines.annotation.deferred_rows import restore_rows
from just_dna_pipelines.annotation.grid_library import SCRIPT_SLOT, STYLE_SLOT, inline_grid_library, without_grid_library
from just_dna_pipelines.annotation.report_check import check_report
from just_dna_pipelines.annotation.report_logic import _build_variant, apply_directionality
from just_dna_pipelines.annotation.site_genotypes import SiteGenotype


def _page(path: Path) -> str:
    """The comparison as a browser shows it once every row is opened: its compressed rows put back."""
    return restore_rows(without_grid_library(path.read_text(encoding="utf-8")))


def _row(rsid: str, genotype: list[str], restored: bool = False) -> dict:
    v = _build_variant({"rsid": rsid, "gene": "G", "genotype": genotype, "module": "m", "weight": 0.0,
                        "state": "significant", "direction": "risk", "phenotype": f"{rsid} result"}, {})
    v["restored"] = restored
    return v


def _module(rows: list[dict], name: str = "m", version: str = "1.0.0") -> dict:
    return {"module_name": name, "display_name": name.upper(), "variants": rows,
            "summary": {"total_variants": len(rows), "directional": apply_directionality(rows), "weighted": False,
                        "total_positive": 0, "total_negative": 0, "total_weight": 0.0}}


def _built(mods: list[dict], versions: dict[str, tuple[str, str]]) -> dict:
    context = {"report_title": "t", "report_description": "d", "preview_row_limit": 10, "user_name": "u",
               "sample_name": "s", "longevity": None, "other_modules": mods, "pgx_modules": [], "phenotype_modules": [],
               "credits": [], "module_provenance": [], "module_exclusions": [], "module_display_names": {}, "coverage_notes": {}, "opening_summary": None}
    provenance = [{"name": n, "version": v, "digest": d} for n, (v, d) in versions.items()]
    return {"context": context, "module_provenance": provenance, "registry_ids": {}, "sections": mods,
            "ancestry_record": None}


@pytest.mark.parametrize(("rows", "kind"), [
    ([{"genotype_str": "A/G"}, {"genotype_str": "A/G"}], "same"),
    ([{"genotype_str": "A/G"}, {"genotype_str": "G/G"}], "differ"),
    ([{"genotype_str": "A/G"}, {"genotype_str": "G/G", "restored": True}], "differ-inf"),
    ([{"genotype_str": "A/G"}, None], "one"),
    ([{"genotype_str": "G/G"}, {"genotype_str": "G/G", "restored": True}], "same"),
])
def test_how_two_peoples_rows_at_one_position_compare(rows, kind) -> None:
    got, words = compare_report.compare_kind(rows, ["Anton", "Livia"])
    assert got == kind
    if kind == "one":
        assert words == "Read for Anton only"
    if rows[-1] and rows[-1].get("restored"):
        assert "inferred" in words


def test_a_genotype_inferred_for_everyone_says_so() -> None:
    same = {"genotype_str": "T/T", "restored": True}
    assert compare_report.compare_kind([same, same], ["Anton", "Livia"])[1] == "Same genotype (inferred for everyone)"
    assert compare_report.compare_kind([{"genotype_str": "T/T"}, same], ["Anton", "Livia"])[1] == "Same genotype (inferred for at least one)"


@pytest.mark.parametrize(("rows", "words"), [
    ([None, {"genotype_str": "A/A", "restored": True}, None], "Inferred for Livia only, read for no one"),
    ([{"genotype_str": "A/G"}, {"genotype_str": "A/A", "restored": True}, None], "Read for Anton only; inferred for Livia"),
    ([{"genotype_str": "A/A", "restored": True}, {"genotype_str": "A/A", "restored": True}, None],
     "Inferred for Anton, Livia only, read for no one"),
])
def test_a_position_some_people_lack_never_calls_an_inferred_genotype_read(rows, words) -> None:
    """The lead, 2026-12-24: the badge counted inferred genotypes as read ("Read for Mom only" over "A/A inferred")."""
    assert compare_report.compare_kind(rows, ["Anton", "Livia", "Mia"]) == ("one", words)


def test_rows_are_joined_by_position_labelled_and_differences_come_first() -> None:
    anton = _module([_row("rs1", ["A", "G"]), _row("rs2", ["G", "G"]), _row("rs3", ["C", "T"])])
    livia = _module([_row("rs1", ["A", "G"]), _row("rs2", ["A", "G"]), _row("rs4", ["T", "T"])])
    merged = compare_report.merge_module([anton, livia], ["Anton", "Livia"])
    order = [(v["rsid"], v["sample_label"], v["compare_kind"]) for v in merged["variants"]]
    assert order == [("rs2", "Anton", "differ"), ("rs2", "Livia", "differ"),
                     ("rs3", "Anton", "one"), ("rs4", "Livia", "one"),
                     ("rs1", "Anton", "same"), ("rs1", "Livia", "same")]
    # Every input row survives exactly once, and only a group's first row carries the comparison's words.
    assert len(merged["variants"]) == len(anton["variants"]) + len(livia["variants"])
    firsts = [v for v in merged["variants"] if v["pair_first"]]
    assert len(firsts) == 4 and all(v["compare_label"] for v in firsts)
    assert all(not v["compare_label"] for v in merged["variants"] if not v["pair_first"])
    assert [p["label"] for p in merged["people"]] == ["Anton", "Livia"]


def test_an_inferred_row_stays_beside_its_partner_unless_the_whole_group_is_inferred() -> None:
    anton = _module([_row("rs1", ["A", "G"]), _row("rs2", ["G", "G"], restored=True)])
    livia = _module([_row("rs1", ["G", "G"], restored=True), _row("rs2", ["G", "G"], restored=True)])
    merged = compare_report.merge_module([anton, livia], ["Anton", "Livia"])
    inline = {(v["rsid"], v["sample_label"]): v["pair_inline"] for v in merged["variants"]}
    assert inline[("rs1", "Livia")] is True and inline[("rs2", "Anton")] is False


def test_a_module_version_that_differs_is_marked_in_its_section(monkeypatch, tmp_path) -> None:
    a = _built([_module([_row("rs1", ["A", "G"])])], {"m": ("1.0.0", "sha256:aa")})
    b = _built([_module([_row("rs1", ["G", "G"])])], {"m": ("1.1.0", "sha256:bb")})
    builts = iter([a, b])
    monkeypatch.setattr(report_logic, "build_report_context", lambda *args, **kw: next(builts))
    built = compare_report.build_comparison([tmp_path / "a", tmp_path / "b"], ["Anton", "Livia"])
    assert built["context"]["other_modules"][0]["version_note"] == "versions differ: Anton 1.0.0, Livia 1.1.0"


@pytest.mark.parametrize(("old", "new"), [("1.0.0", "1.1.0"), ("1.1.0", "1.0.0")])
def test_a_person_whose_results_another_build_read_is_named_above_the_table(monkeypatch, tmp_path, old: str, new: str) -> None:
    """The page's texts come from the installed module (*new*); whoever's results do not is said, in either order."""
    built = []
    for version in (old, new):
        person = _built([_module([_row("rs1", ["A", "G"])])], {"m": (version, f"sha256:{version}")})
        person["module_provenance"][0].update(texts_version=new, texts_digest=f"sha256:{new}", texts_differ=version != new)
        built.append(person)
    builts = iter(built)
    monkeypatch.setattr(report_logic, "build_report_context", lambda *args, **kw: next(builts))
    path = compare_report.write_comparison([tmp_path / "a", tmp_path / "b"], ["Anton", "Livia"], tmp_path / "out")
    html = _page(path)
    section = html[html.index('id="module-m"'):]
    said = section[section.index("texts-moved"):]
    assert section.index("texts-moved") < section.index("<table")
    assert f"Anton: results read with version {old}; installed now: version {new}." in said[:said.index("</div>")]
    assert "Livia" not in said[:said.index("</div>")]
    moved = json.loads(path.with_suffix(".manifest.json").read_text())["texts_moved"]
    assert [m["person"] for m in moved["m"]] == ["Anton"]


@pytest.mark.parametrize(("label", "more", "shown"), [
    ("Prostate cancer: 2 G (1.13× odds/copy)", {}, "Prostate cancer: 2 G"),
    ("Prostate cancer: 2 G (1.1× odds/copy)", {}, "Prostate cancer: 2 G"),                      # the same size, rounded
    ("Prostate cancer: 2 G (1.31× odds/copy)", {}, "Prostate cancer: 2 G (1.31× odds/copy)"),   # another figure: kept
    ("Prostate cancer: 2 G (1.13× odds/copy)", {"study_only": False}, "Prostate cancer: 2 G (1.13× odds/copy)"),
    ("Prostate cancer: 2 G (1.13× odds/copy)", {"measure_note": {"stated": False}}, "Prostate cancer: 2 G (1.13× odds/copy)"),
    ("Prostate cancer: 0 G copies", {}, "Prostate cancer: 0 G copies"),
])
def test_the_studys_figure_stands_in_its_own_column_and_not_in_every_persons_cell(label: str, more: dict, shown: str) -> None:
    row = {"phenotype": label, "study_only": True, "effect_size": 1.126, "measure_note": {"stated": True, "ratio": True}, **more}
    assert compare_report.finding_beside_the_measure(row) == shown


def test_the_studies_under_a_position_name_whom_they_are_for_where_someones_are_left_out() -> None:
    """Another build of the module read Anton's result: the installed build's studies are Livia's alone."""
    def cell(slot: int, label: str, **more) -> dict:
        return {**_row("rs1", ["A", "G"]), "compare_key": "k", "compare_kind": "same", "compare_text": "", "sample_slot": slot,
                "sample_label": label, **more}
    old = cell(0, "Anton", texts_withheld=True, phenotype="", studies=[])
    new = cell(1, "Livia", studies=[{"pmid": "1"}])
    pos = compare_report.compare_positions([old, new], 2, ["Anton", "Livia"])[0]
    assert pos["studies_for"] == "Livia" and pos["studies_cell"] is new
    assert [g["labels"] for g in pos["detail_groups"]] == [["Anton"], ["Livia"]], "one shared text would be another build's"
    both = compare_report.compare_positions([cell(0, "Anton", studies=[{"pmid": "1"}]), new], 2, ["Anton", "Livia"])[0]
    assert both["studies_for"] == ""


def test_the_comparison_renders_every_persons_row_and_writes_a_manifest(monkeypatch, tmp_path) -> None:
    same = {"m": ("1.0.0", "sha256:aa"), "only_a": ("1.0.0", "sha256:cc")}
    a = _built([_module([_row("rs1", ["A", "G"]), _row("rs2", ["C", "T"])]), _module([_row("rs9", ["A", "A"])], "only_a")], same)
    b = _built([_module([_row("rs1", ["G", "G"])])], {"m": ("1.0.0", "sha256:aa")})
    builts = iter([a, b])
    monkeypatch.setattr(report_logic, "build_report_context", lambda *args, **kw: next(builts))
    path = compare_report.write_comparison([tmp_path / "a", tmp_path / "b"], ["Anton", "Livia"], tmp_path / "out")
    html = _page(path)
    _assert_column_groups(html)                                    # rs1 for both, rs2 for Anton only
    assert "Different, all read" in html and "Read for Anton only" in html
    assert "Not compared here: only_a." in html                    # a module one sample lacks is named, not dropped
    manifest = json.loads(path.with_suffix(".manifest.json").read_text())
    assert manifest["labels"] == ["Anton", "Livia"] and manifest["modules"] == ["m"]
    assert manifest["counts"]["m"] == {"differ": 1, "differ-inf": 0, "one": 1, "same": 0}
    assert manifest["not_compared"] == ["only_a"] and manifest["versions_differ"] == {}
    # Each person's row at each compared position, for check-report (the lead, 2026-12-24): the single report's own
    # record, in the page's column order, and the page's cells carry the same row and person.
    assert manifest["rows_recorded"] is True
    rows = {r["people"]["Anton"]["rsid"]: r for r in manifest["rows"]}
    assert set(rows) == {"rs1", "rs2"} and all(list(r["people"]) == ["Anton", "Livia"] for r in rows.values())
    assert rows["rs1"]["people"]["Livia"]["genotype"] == "G/G" and rows["rs1"]["why_none"] == {}
    assert rows["rs2"]["people"]["Livia"] is None and rows["rs2"]["why_none"]["Livia"]
    assert set(rows["rs1"]["people"]["Anton"]) >= {"variant_key", "genotype", "call_status", "effect"}
    for r in manifest["rows"]:
        for label in ("Anton", "Livia"):
            assert f'data-row="{r["row_target"]}" data-person="{label}"' in html, (r["row_target"], label)


@pytest.mark.parametrize("modules", [1, 2])
def test_a_result_to_confirm_stands_once_on_a_comparison_of_one_module_or_several(monkeypatch, tmp_path, modules: int) -> None:
    """A page of one module has no Overview, and the list was drawn only there: two people's marked results were in the
    manifest and nowhere on the page (Cholesterol and blood fats 3.0.17, 2026-12-29)."""
    def person(genotype: list[str]) -> dict:
        marked = {**_row("rs1", genotype), "row_anchor": "r1", "actionability": "actionable",
                  "conclusion_concise": "Have the blood test"}
        mods = [_module([marked]), _module([_row("rs9", ["A", "A"])], "other")][:modules]
        built = _built(mods, {m["module_name"]: ("1.0.0", "sha256:aa") for m in mods})
        built["context"]["opening_summary"] = report_logic.build_opening_summary(None, mods, [], [], {}, {})
        return built
    builts = iter([person(["A", "G"]), person(["G", "G"])])
    monkeypatch.setattr(report_logic, "build_report_context", lambda *args, **kw: next(builts))
    path = compare_report.write_comparison([tmp_path / "a", tmp_path / "b"], ["Anton", "Livia"], tmp_path / "out")
    sections = re.findall(r'<section class="report-section" id="confirm-first".*?</section>', _page(path), re.S)
    assert len(sections) == 1 and "Have the blood test" in sections[0]
    assert all(f"<strong>{label}</strong>" in sections[0] for label in ("Anton", "Livia"))
    # Each link names its person, on whom the row then opens (`linkPerson`); without it the row stayed closed on a phone.
    links = re.findall(r"<a [^>]*revealRow[^>]*>", sections[0])
    assert [re.search(r'data-person="([^"]+)"', link).group(1) for link in links] == ["Anton", "Livia"]
    assert [f.outcome for f in check_report(path, layout=False) if f.check == "steps"] == ["passed"]
    # And the checker holds a comparison to its own record: it passed the page that lacked the list.
    path.write_text(path.read_text(encoding="utf-8").replace('id="confirm-first"', 'id="gone"'), encoding="utf-8")
    assert [f.outcome for f in check_report(path, layout=False) if f.check == "steps"] == ["failed"]


def _two_person_page(monkeypatch, tmp_path) -> Path:
    same = {"m": ("1.0.0", "sha256:aa")}
    a = _built([_module([_row("rs1", ["A", "G"]), _row("rs2", ["C", "T"])])], same)
    b = _built([_module([_row("rs1", ["G", "G"])])], same)
    builts = iter([a, b])
    monkeypatch.setattr(report_logic, "build_report_context", lambda *args, **kw: next(builts))
    return compare_report.write_comparison([tmp_path / "a", tmp_path / "b"], ["Anton", "Livia"], tmp_path / "out")


def test_check_report_holds_each_persons_cells_to_their_own_record(monkeypatch, tmp_path) -> None:
    """A cohort page's bars and study figures were not checked at all: 790 of 793 findings on a seven-person page
    read "row not in the manifest" (2026-12-24). With the rows recorded, each person's cells are checked."""
    from just_dna_pipelines.annotation import report_check

    path = _two_person_page(monkeypatch, tmp_path)
    findings = report_check.check_report(path, layout=False)
    assert not [f for f in findings if f.outcome == "failed"], [f for f in findings if f.outcome == "failed"]
    assert not [f for f in findings if "row not in the manifest" in f.detail]
    assert not [f for f in findings if f.check == "manifest"]            # the manifest is read, not set aside
    cohort = [f for f in findings if f.check == "cohort"]
    # rs2 is Anton's alone: Livia's cell there is checked to show no result of hers.
    assert any(f.where.endswith("· Livia") and f.detail == "no row, and no effect shown" for f in cohort)
    assert any("every recorded cell is on the page (4)" in f.detail for f in cohort)


@pytest.mark.parametrize("tamper", ["drop_a_cell", "unknown_person", "old_manifest", "effect_without_a_row"])
def test_check_report_catches_a_cohort_page_that_disagrees_with_its_record(monkeypatch, tmp_path, tamper) -> None:
    from just_dna_pipelines.annotation import report_check

    # The effect case needs rows that draw a bar: the fixture the other checker tests use.
    path = (_checked_comparison(monkeypatch, tmp_path) if tamper == "effect_without_a_row"
            else _two_person_page(monkeypatch, tmp_path))
    manifest_path = path.with_suffix(".manifest.json")
    manifest = json.loads(manifest_path.read_text())
    html = _page(path)
    if tamper == "drop_a_cell":
        # The page loses every cell of one person at one position, while the record still holds it.
        target = next(r["row_target"] for r in manifest["rows"] if r["people"]["Livia"] is not None)
        mark = f'data-row="{target}" data-person="Livia"'
        assert mark in html
        path.write_text(html.replace(mark, f'data-row="{target}" data-person="Somebody"'))
        expected = ("failed", "the manifest has no entry")
    elif tamper == "unknown_person":
        for row in manifest["rows"]:
            row["people"]["Ghost"] = None
        manifest_path.write_text(json.dumps(manifest))
        expected = ("failed", "recorded cell(s) are not on the page")
    elif tamper == "effect_without_a_row":
        # The record says Anton has no row at a position where the page draws his effect.
        row = next(r for r in manifest["rows"] if r["people"]["Anton"] is not None
                   and (r["people"]["Anton"].get("effect") or {}).get("model"))
        row["people"]["Anton"] = None
        manifest_path.write_text(json.dumps(manifest))
        expected = ("failed", "an effect is shown where the run has no row")
    else:
        manifest.pop("rows_recorded")
        manifest.pop("rows")
        manifest_path.write_text(json.dumps(manifest))
        expected = ("not_assessed", "records no rows")
    findings = report_check.check_report(path, layout=False)
    assert any(f.outcome == expected[0] and expected[1] in f.detail for f in findings), [
        (f.check, f.outcome, f.detail) for f in findings if f.outcome != "passed"]


@pytest.mark.parametrize(("modules", "pairs", "named"), [(1, False, True), (1, True, True), (2, False, False)],
                         ids=["one-module", "one-module-with-gene-pairs", "two-modules"])
def test_a_comparison_of_one_module_names_it_in_its_title(monkeypatch, tmp_path, modules, pairs, named) -> None:
    """The module seat's reviewer, 2026-12-24: the page's heading and tab title named seven people and no trait."""
    versions = {"m": ("1.0.0", "sha256:aa"), "n": ("1.0.0", "sha256:bb")}
    builts = []
    for _ in range(2):
        mods = [_module([_row("rs1", ["A", "G"])]), _module([_row("rs2", ["A", "G"])], "n")][:modules]
        built = _built(mods, {k: versions[k] for k in list(versions)[:modules]})
        if pairs:
            built["context"]["phenotype_modules"] = [{"module_name": "m", "display_name": "M", "anchor": "module-m-pairs",
                                                      "genes": [], "members": []}]
        builts.append(built)
    it = iter(builts)
    monkeypatch.setattr(report_logic, "build_report_context", lambda *args, **kw: next(it))
    title = compare_report.build_comparison([tmp_path / "a", tmp_path / "b"], ["Anton", "Livia"])["context"]["report_title"]
    assert title == ("M: Anton and Livia, side by side" if named else "Anton and Livia, side by side")


def test_a_heading_counts_people_whose_names_would_fill_the_screen_and_the_samples_line_names_them(monkeypatch, tmp_path) -> None:
    """Sixteen dogs' names stood in the heading's type over the whole first screen (2026-12-30)."""
    labels = [f"A person with a long name {n}" for n in range(6)]
    monkeypatch.setattr(report_logic, "build_report_context",
                        lambda *args, **kw: _built([_module([_row("rs1", ["A", "G"])])], {"m": ("1.0.0", "sha256:aa")}))
    context = compare_report.build_comparison([tmp_path / str(n) for n in range(6)], labels)["context"]
    assert context["report_title"] == "M: 6 people, side by side" and all(label in context["sample_name"] for label in labels)


@pytest.mark.parametrize("only_anton", [False, True], ids=["everyone-ran-it", "one-person-ran-it"])
def test_the_description_counts_the_compared_modules_and_names_those_shown_per_person(monkeypatch, tmp_path,
                                                                                       only_anton) -> None:
    """A drug-response module every person ran is compared like any module; one only some ran stays per person."""
    versions = {"m": ("1.0.0", "sha256:aa"), "n": ("1.0.0", "sha256:bb")}
    builts = []
    for slot in range(2):
        built = _built([_module([_row("rs1", ["A", "G"])]), _module([_row("rs2", ["A", "G"])], "n")], versions)
        if slot == 0 or not only_anton:
            built["context"]["pgx_modules"] = [{"module_name": "pharmgkb", "display_name": "Drug Response",
                                                "drugs": [], "summary": {}}]
        builts.append(built)
    it = iter(builts)
    monkeypatch.setattr(report_logic, "build_report_context", lambda *args, **kw: next(it))
    built = compare_report.build_comparison([tmp_path / "a", tmp_path / "b"], ["Anton", "Livia"])
    description = built["context"]["report_description"]
    assert description.startswith(f"{2 if only_anton else 3} modules compared side by side")
    # The record a cohort's Reports tab counts from holds the same modules: it said 17 beside the page's 18.
    assert built["modules"] == ["m", "n"] + ([] if only_anton else ["pharmgkb"])
    assert built["per_person"] == (["Drug Response"] if only_anton else [])
    assert ("Drug Response shown separately for each person" in description) == only_anton
    assert len(built["context"]["pgx_compare"]) == (0 if only_anton else 1)


def _drug_row(rsid: str, genotype: list[str], drug: str, level: str, kind: str, conclusion: str) -> dict:
    return _build_variant({"rsid": rsid, "gene": "VKORC1", "genotype": genotype, "module": "pharmgkb", "weight": 0.0,
                           "drug": drug, "evidence_level": level, "phenotype_category": kind,
                           "conclusion": conclusion}, {})


def test_drug_rows_are_one_table_with_a_column_per_person(monkeypatch, tmp_path) -> None:
    """Anton, 2026-12-23: "why in a cohort report I see Anton Kulaga only instead of proper comparative table on
    drugs", and of "evidence 1A": "wtf is 1A?". One position annotated twice for one drug (dose, toxicity) stays two
    rows; the same position under another drug is a third."""
    same = {"m": ("1.0.0", "sha256:aa")}
    builts = []
    for genotype, dose in ((["C", "T"], "May need a lower dose. More text."), (["T", "T"], "May need a much lower dose.")):
        rows = {"warfarin": [_drug_row("rs9923231", genotype, "warfarin", "1A", "dosage", dose),
                             _drug_row("rs9923231", genotype, "warfarin", "2A", "toxicity", "Bleeding risk may differ.")],
                "acenocoumarol": [_drug_row("rs9923231", genotype, "acenocoumarol", "1B", "dosage", "Dose may differ.")]}
        built = _built([_module([_row("rs1", ["A", "G"])])], same)
        built["context"]["pgx_modules"] = [{"module_name": "pharmgkb", "display_name": "Drug Response", "summary": {},
                                            "drugs": [{"drug": d, "variants": v} for d, v in rows.items()]}]
        builts.append(built)
    feed = iter(builts)
    monkeypatch.setattr(report_logic, "build_report_context", lambda *args, **kw: next(feed))
    built = compare_report.build_comparison([tmp_path / "a", tmp_path / "b"], ["Anton", "Livia"])
    drug_table, = built["context"]["pgx_compare"]
    assert built["context"]["pgx_modules"] == [] and drug_table["drugs"] == 2
    rows = [(pos["lead"]["trait_label"], pos["lead"]["trait_note"], [c["genotype_str"] for c in pos["cells"]],
             [c["phenotype"] for c in pos["cells"]]) for pos in drug_table["positions"]]
    assert sorted(rows) == sorted([
        ("Warfarin", "Dosage · Guideline-backed (ClinPGx level 1A)", ["C/T", "T/T"],
         ["May need a lower dose.", "May need a much lower dose."]),                 # the first sentence only
        ("Warfarin", "Toxicity · Moderate evidence (ClinPGx level 2A)", ["C/T", "T/T"], ["Bleeding risk may differ."] * 2),
        ("Acenocoumarol", "Dosage · Strong evidence (ClinPGx level 1B)", ["C/T", "T/T"], ["Dose may differ."] * 2),
    ])
    html = report_logic.report_environment().get_template("longevity_report.html.j2").render(**built["context"])
    section = html.split('id="module-pharmgkb"')[1].split("</section>")[0]
    assert '<th class="phenotype-head" rowspan="2">Medicine</th>' in section and section.count('class="person-group') == 2
    assert "evidence 1A" not in html and ">1A<" not in html and "Guideline-backed (ClinPGx level 1A)" in section


@pytest.mark.parametrize(("level", "label"), [("1A", "Guideline-backed (ClinPGx level 1A)"), ("1b", "Strong evidence (ClinPGx level 1B)"),
                                              ("3", "Weak evidence (ClinPGx level 3)"), ("9Z", "ClinPGx level 9Z"), ("", ""), (None, "")])
def test_an_evidence_level_is_said_in_words_with_its_code_after(level, label) -> None:
    assert report_logic.pgx_evidence_label(level) == label
    assert bool(report_logic.pgx_evidence_hint(level)) == (str(level or "").upper() in report_logic.PGX_EVIDENCE_WORDS)


def test_a_comparison_needs_two_samples_with_a_label_each(tmp_path) -> None:
    with pytest.raises(ValueError):
        compare_report.build_comparison([tmp_path], ["Anton"])
    with pytest.raises(ValueError):
        compare_report.build_comparison([tmp_path, tmp_path], ["Anton"])


def test_effect_bars_share_one_scale_across_people() -> None:
    """Anton carries a large effect Livia lacks; alone, Livia's small effect filled her table's bar. Merged, both
    people's bars are on one scale, so the same effect draws the same length in either column."""
    def row(rsid, genotype, size):
        return _build_variant({"rsid": rsid, "gene": "G", "genotype": genotype, "module": "m", "weight": 0.0,
                               "state": "significant", "direction": "risk", "effect_size": size, "effect_measure": "OR",
                               "effect_allele": "T", "trait_efo_id": "MONDO_1",
                               "effect_unit": "per copy of the effect allele", "flags": ["tier:B"]}, {})
    anton = [row("rs1", ["C", "T"], 1.2), row("rs2", ["T", "T"], 3.0)]
    livia = [row("rs1", ["C", "T"], 1.2)]
    for rows in (anton, livia):
        report_logic.apply_effect_bars(rows)
    assert livia[0]["effect_bar"]["width"] > anton[0]["effect_bar"]["width"]   # alone: two scales
    merged = compare_report.merge_module([_module(anton), _module(livia)], ["Anton", "Livia"])
    rs1 = [v for v in merged["variants"] if v["rsid"] == "rs1"]
    assert len(rs1) == 2 and rs1[0]["effect_bar"]["width"] == rs1[1]["effect_bar"]["width"] < 50


def test_a_comparison_of_a_one_section_module_keeps_the_section_s_text(monkeypatch, tmp_path) -> None:
    one = {"title": "Prostate cancer", "description": ["A result here applies only to someone who has a prostate."]}
    same = {"m": ("1.0.0", "sha256:aa")}
    builts = iter([_built([{**_module([{**_row("rs1", g), "category": "Prostate cancer"}]), "only_section": one}], same)
                   for g in (["A", "G"], ["G", "G"])])
    monkeypatch.setattr(report_logic, "build_report_context", lambda *args, **kw: next(builts))
    html = _page(compare_report.write_comparison([tmp_path / "a", tmp_path / "b"], ["Anton", "Livia"], tmp_path / "out"))
    assert html.index(one["title"] + "</h3>") < html.index(one["description"][0])


def test_a_comparison_s_bar_names_its_unit_in_each_person_s_cell_and_a_ratio_s_does_not(monkeypatch, tmp_path) -> None:
    """Bones 0.1.7 read "+0.078, 1 copy" in a person's column, the unit standing only in a column scrolled out of
    sight (just-dna-curation's module seat, 2026-12-26). How common the condition is comes over with its section."""
    def row(rsid, measure, size, unit):
        return _build_variant({"rsid": rsid, "gene": "G", "genotype": ["C", "T"], "module": "m", "weight": 0.0,
                               "state": "significant", "direction": "risk", "effect_size": size, "effect_measure": measure,
                               "effect_allele": "T", "trait_efo_id": f"EFO_{rsid}", "effect_unit": unit,
                               "flags": ["tier:B"]}, {})
    def person():
        rows = [row("rs1", "beta", 0.078, "health problems out of the 49 counted per copy of the effect allele"),
                row("rs2", "OR", 1.2, "per copy of the effect allele")]
        report_logic.apply_effect_bars(rows)
        return {**_module(rows), "commonness": {"found": True, "section": "Frailty", "common": "half at age 80",
                                                "population": "Great Britain", "source": "", "pmids": ["25474696"]}}
    same = {"m": ("1.0.0", "sha256:aa")}
    builts = iter([_built([person()], same), _built([person()], same)])
    monkeypatch.setattr(report_logic, "build_report_context", lambda *args, **kw: next(builts))
    html = _page(compare_report.write_comparison([tmp_path / "a", tmp_path / "b"], ["Anton", "Livia"], tmp_path / "out"))
    cells = {(r, who): html.split(f'data-person="{who}" data-label="Effect"')[i + 1].split("</td>")[0]
             for who in ("Anton", "Livia") for i, r in enumerate(("first", "second"))}
    for who in ("Anton", "Livia"):
        beta, ratio = sorted((cells["first", who], cells["second", who]), key=lambda c: "the odds" in c)
        assert "+0.078, 1 copy" in beta and "Unit: health problems out of the 49 counted" in beta
        assert "1.2× the odds, 1 copy" in ratio and "Unit:" not in ratio
    # The opened row says it too, once for the genotype both share (the model reviewer, 2026-12-26), a ratio's never.
    details = re.findall(r"<th>Effect for this genotype</th>\s*<td>(.*?)</td>", html)
    beta, ratio = sorted(details, key=lambda c: "the odds" in c)
    assert "+0.078" in beta and "Unit: health problems out of the 49 counted</small>" in beta and "Unit:" not in ratio
    assert html.count('data-commonness="found"') == 1 and "half at age 80" in html


def test_a_row_read_for_one_person_says_why_the_other_has_none(tmp_path) -> None:
    """Blocker 3: the missing person's reason comes from their own run's per-position record, in the single report's
    words; a run written before the record says it was not recorded, never guesses."""
    def placed(rsid, start):
        v = _row(rsid, ["A", "G"])
        v.update(chrom="1", start=start)
        return v
    anton = _module([placed("rs1", 100), placed("rs2", 200)])
    livia = _module([placed("rs1", 100)])
    reasons = {("1", 200): "quality_filtered"}
    merged = compare_report.merge_module([anton, livia], ["Anton", "Livia"], [{}, reasons])
    label = next(v["compare_label"] for v in merged["variants"] if v["rsid"] == "rs2")
    assert label == "Read for Anton only. Livia: " + report_logic.coverage_reason_text("quality_filtered", person=True)
    old = compare_report.merge_module([_module([placed("rs2", 200)]), _module([])], ["Anton", "Livia"], [{}, None])
    assert old["variants"][0]["compare_label"].endswith("Livia: not recorded why")
    pl.DataFrame({"chrom": ["chr1"], "start": [200], "reason": ["no_nearby_call"]}).write_parquet(
        tmp_path / "m_unread_sites.parquet")
    assert compare_report.read_unread_sites(tmp_path, "m") == {("1", 200): "no_nearby_call"}
    assert compare_report.read_unread_sites(tmp_path, "absent") is None
    # A run that also kept the dropped records' numbers writes more columns; the reasons read the same.
    wide = pl.read_parquet(tmp_path / "m_unread_sites.parquet").with_columns(pl.lit(12.4).alias("dropped_qual"))
    wide.write_parquet(tmp_path / "m_unread_sites.parquet")
    assert compare_report.read_unread_sites(tmp_path, "m") == {("1", 200): "no_nearby_call"}


def _longevity(rows_by_pathway: dict[str, list[dict]]) -> dict:
    """A Longevity Map section as `build_longevity_report_data` shapes it: one table per pathway."""
    cats = {}
    for key, meta in report_logic.LONGEVITY_CATEGORIES.items():
        rows = rows_by_pathway.get(key, [])
        for v in rows:
            v["category"] = key
        cats[key] = {"title": meta["title"], "description": meta["description"], "variants": rows,
                     "positive_count": 0, "negative_count": 0, "total_count": len(rows)}
    rows = [v for c in cats.values() for v in c["variants"]]
    return {"categories": cats, "module_name": "longevitymap", "meta_findings": [], "risk_rows": [],
            "heritability": {"found": False, "label": "Longevity"},
            "summary": {"total_variants": len(rows), "directional": apply_directionality(rows), "weighted": False,
                        "total_positive": 0, "total_negative": 0, "total_weight": 0.0, "total_restored": 0}}


def test_longevity_maps_pathway_tables_are_compared_not_left_out(monkeypatch, tmp_path) -> None:
    pathways = list(report_logic.LONGEVITY_CATEGORIES)
    versions = {"longevitymap": ("3.0.1", "sha256:aa")}
    a = _built([], versions)
    a["context"]["longevity"] = _longevity({pathways[0]: [_row("rs1", ["A", "G"])], pathways[1]: [_row("rs2", ["C", "T"])]})
    b = _built([], versions)
    b["context"]["longevity"] = _longevity({pathways[0]: [_row("rs1", ["G", "G"])]})
    for built in (a, b):
        built["context"]["module_display_names"] = {"longevitymap": "Longevity Map"}
    builts = iter([a, b])
    monkeypatch.setattr(report_logic, "build_report_context", lambda *args, **kw: next(builts))
    path = compare_report.write_comparison([tmp_path / "a", tmp_path / "b"], ["Anton", "Livia"], tmp_path / "out")
    manifest = json.loads(path.with_suffix(".manifest.json").read_text())
    assert manifest["modules"] == ["longevitymap"] and manifest["not_compared"] == []
    assert manifest["counts"]["longevitymap"] == {"differ": 1, "differ-inf": 0, "one": 1, "same": 0}
    html = _page(path)
    assert "Not compared here" not in html
    # Each pathway that holds a row keeps its own table, title and description; an empty one shows no table.
    for key in pathways[:2]:
        meta = report_logic.LONGEVITY_CATEGORIES[key]
        assert meta["title"] in html and meta["description"][:60] in html
    assert report_logic.LONGEVITY_CATEGORIES[pathways[2]]["title"] not in html
    _assert_column_groups(html)


def _assert_column_groups(html: str) -> None:
    """rs1 read for both people, rs2 for Anton only: one row per position, a column group per person (the maintainer,
    2026-12-21), Livia's cell at rs2 saying why she has no result there, never a row of her own."""
    assert re.findall(r'<th class="person-group person-start person-\d" colspan="\d"[^>]*><span class="person-name">(\w+)</span>', html)[:2] == ["Anton", "Livia"]
    heads = re.findall(r'<th class="person-group person-start person-\d" colspan="\d"[^>]*><span class="person-name">(\w+)</span>', html)
    assert heads == ["Anton", "Livia"] * (len(heads) // 2)         # one header pair per table
    assert len(re.findall(r'<tr class="variant-summary compare-row', html)) == 2
    cells = re.findall(r'<td class="genotype-cell person-start person-(\d)"[^>]*>', html)
    assert sorted(cells) == ["0", "0", "1"]
    missing = re.findall(r'person-1 person-missing"[^>]*><small class="muted-note">([^<]+)</small>', html)
    assert missing == ["Livia: not recorded why"]
    # The expanded row holds one block per genotype, headed by the people sharing it: rs1 differs, so one each; at
    # rs2 Livia has no reading.
    assert re.findall(r'<h4 class="group-head">(\w+)', html) == ["Anton", "Livia", "Anton", "Livia"]


def test_positions_have_a_cell_per_person_and_one_risk_anchor_each() -> None:
    """Each person's single report numbered its own higher-risk anchors from 1, so a comparison held two
    "risk-m-1" ids; one anchor per position now, shared by every person's chip there."""
    anton = _module([_row("rs1", ["A", "G"]), _row("rs2", ["C", "T"])])
    livia = _module([_row("rs1", ["G", "G"]), _row("rs3", ["T", "T"])])
    for m in (anton, livia):
        for n, v in enumerate(m["variants"], 1):
            v["higher_risk"], v["risk_anchor"] = True, f"risk-m-{n}"
    merged = compare_report.merge_module([anton, livia], ["Anton", "Livia"])
    positions = merged["positions"]
    assert [p["lead"]["rsid"] for p in positions] == ["rs1", "rs2", "rs3"]
    assert [[c["rsid"] if c else None for c in p["cells"]] for p in positions] == [
        ["rs1", "rs1"], ["rs2", None], [None, "rs3"]]
    anchors = [p["risk_anchor"] for p in positions]
    assert len(set(anchors)) == len(anchors) == 3
    assert {v["risk_anchor"] for v in merged["risk_rows"]} == set(anchors)
    assert positions[1]["missing"] == {1: "Livia: not recorded why"} and positions[0]["missing"] == {}


def test_a_one_sex_mark_stays_with_its_own_genotype_in_a_comparison(monkeypatch, tmp_path) -> None:
    """The model reviewer's check, 2026-12-29: at a dog's SLC3A1 one copy matters in males, two copies in both sexes and
    no copy in neither. The mark is read from each genotype's own line, never for the whole place."""
    def row(genotype: list[str], direction: str, flags: list[str]) -> dict:
        return _build_variant({"rsid": "rs1", "gene": "SLC3A1", "genotype": genotype, "module": "m", "weight": 0.0,
                               "state": "significant", "direction": direction, "phenotype": "Bladder stones",
                               "flags": flags}, {})
    people = [_module([row(["A", "G"], "risk", ["tier:A", "males_only"])]), _module([row(["A", "A"], "risk", ["tier:A"])]),
              _module([row(["G", "G"], "neutral", ["tier:A"])])]
    for module in people:
        module["risk_rows"] = report_logic.apply_risk_order(module["variants"], True, "m")
    builts = iter([_built([module], {"m": ("1.0.0", "sha256:aa")}) for module in people])
    monkeypatch.setattr(report_logic, "build_report_context", lambda *args, **kw: next(builts))
    names = ["One copy", "Two copies", "No copy"]
    html = _page(compare_report.write_comparison([tmp_path / n for n in "abc"], names, tmp_path / "out"))
    said = {int(slot): re.findall(r'<span class="risk-badge">([^<]*)</span>', cell)
            for slot, cell in re.findall(r'<td class="finding-cell person-(\d+)"(.*?)</td>', html, re.S)}
    assert said == {0: ["Higher risk in males"], 1: ["Higher risk"], 2: []}


def test_a_man_and_a_woman_with_one_genotype_are_not_one_group_where_it_matters_in_men(monkeypatch, tmp_path) -> None:
    """The comparison asks each person's own sex, and the opened row says each result apart (Anton, 2026-12-29)."""
    asked: list[str] = []

    def built(*args, sex: str = "", **kw) -> dict:
        asked.append(sex)
        v = _build_variant({"rsid": "rs1", "gene": "SLC3A1", "genotype": ["A", "G"], "module": "m", "weight": 0.0,
                            "state": "significant", "direction": "risk", "phenotype": "Bladder stones",
                            "flags": ["tier:A", "males_only"]}, {})
        report_logic.apply_sample_sex([v], sex)
        module = _module([v])
        module["risk_rows"] = report_logic.apply_risk_order(module["variants"], True, "m")
        return _built([module], {"m": ("1.0.0", "sha256:aa")})

    monkeypatch.setattr(report_logic, "build_report_context", built)
    monkeypatch.setattr(compare_report, "known_sexes", lambda dirs, details: ["male", "female", ""])
    html = _page(compare_report.write_comparison([tmp_path / n for n in "abc"], ["He", "She", "Not known"], tmp_path / "out"))
    said = {int(slot): re.findall(r'<span class="(?:risk|carrier)-badge"[^>]*>([^<]*)</span>', cell)
            for slot, cell in re.findall(r'<td class="finding-cell person-(\d+)"(.*?)</td>', html, re.S)}
    assert asked == ["male", "female", ""]
    assert said == {0: ["Higher risk"], 1: ["Carrier: matters for children"], 2: ["Higher risk in males"]}
    # The opened row: three groups, each under its own badge, though the genotype and its text are the same.
    heads = [re.findall(r'<span class="(?:risk|carrier)-badge"[^>]*>([^<]*)</span>', h) for h in re.findall(r'<h4 class="group-head">(.*?)</h4>', html, re.S)]
    assert sorted(heads) == [["Carrier: matters for children"], ["Higher risk"], ["Higher risk in males"]]


@pytest.mark.parametrize(("matches", "expected"), [
    (["included", "included"], ["✓ includes Anton and Livia's ancestry (EUR)"]),
    (["included", "not_included"], ["✓ includes Anton's ancestry (EUR)", "⚠ no study in Livia's ancestry (EUR)"]),
    # Three or more who all share it are "everyone": seven names made the Evidence column a word per line.
    (["included", "included", "included"], ["✓ includes everyone's ancestry (EUR)"]),
    (["included", "included", "not_included"],
     ["✓ includes Anton's ancestry (EUR)", "✓ includes Livia's ancestry (EUR)", "⚠ no study in Mia's ancestry (EUR)"]),
])
def test_the_evidence_cell_names_whose_ancestry_the_studies_include(monkeypatch, tmp_path, matches, expected) -> None:
    """A comparison never says "your ancestry": it names the people, once when the studies include them all."""
    same = {"m": ("1.0.0", "sha256:aa")}
    labels = ["Anton", "Livia", "Mia"][:len(matches)]
    builts_list = []
    for match in matches:
        v = _row("rs1", ["A", "G"])
        v["ancestry_match"] = match
        v["evidence_summary"] = {"population": "European", "papers": 1, "analyses": 1, "agreement": "single source"}
        built = _built([_module([v])], same)
        built["context"]["sample_superpopulation"] = "EUR"
        builts_list.append(built)
    builts = iter(builts_list)
    monkeypatch.setattr(report_logic, "build_report_context", lambda *args, **kw: next(builts))
    html = _page(compare_report.write_comparison([tmp_path / name for name in labels], labels, tmp_path / "out"))
    notes = re.findall(r'<small class="ancestry-match [a-z-]+" title="[^"]*">([^<]+)</small>', html)
    assert notes == expected
    # Shared evidence sits before the people's column groups (Anton, 2026-12-21), in the header and in every row.
    table = html.split('class="ui variants compare-table"')[1].split("</table>")[0]
    assert table.index(">Evidence</th>") < table.index('class="person-group')
    row = table.split('compare-row')[1]
    assert row.index('class="evidence-cell"') < row.index('class="genotype-cell')
    assert "your ancestry" not in html.split('class="ui variants compare-table"')[1].split("</table>")[0]
    # The grid reads its columns from these classes (`showCompareGrid`): Gene and Evidence once, a group per person.
    assert 'class="gene-head"' in table and 'class="evidence-head"' in table and table.count('class="gene-cell"') == 1
    assert table.count('class="person-group') == len(labels) and "one column per person" in html


def test_a_persons_effect_cell_names_them_not_you(monkeypatch, tmp_path) -> None:
    """Each column group is about one named person: "Livia carries 2 of 2 G", never "You carry"."""
    same = {"m": ("1.0.0", "sha256:aa")}
    rows = []
    for genotype in (["A", "G"], ["G", "G"]):
        v = _row("rs1", genotype)
        v.update(effect_allele="G", effect_size="1.3", effect_measure="OR", effect_copies=genotype.count("G"))
        rows.append(v)
    builts = iter([_built([_module([rows[0]])], same), _built([_module([rows[1]])], same)])
    monkeypatch.setattr(report_logic, "build_report_context", lambda *args, **kw: next(builts))
    html = _page(compare_report.write_comparison([tmp_path / "a", tmp_path / "b"], ["Anton", "Livia"], tmp_path / "out"))
    table = html.split('class="ui variants compare-table"')[1].split("</table>")[0]
    assert "Anton carries 1 of 2 G" in table and "Livia carries 2 of 2 G" in table
    assert "You carry" not in table


def test_a_person_with_no_copy_of_the_effect_allele_is_named_too() -> None:
    """The per-copy bar's sentence for no copies said "None of your copies" in Livia's column (the pair, 2026-12-23)."""
    rows = [_build_variant({"rsid": "rs1", "gene": "G", "genotype": genotype, "module": "m", "weight": 0.0,
                            "state": "significant", "direction": "risk", "effect_size": 1.3, "effect_measure": "OR",
                            "effect_allele": "T", "trait_efo_id": "MONDO_1", "phenotype": "p",
                            "effect_unit": "per copy of the effect allele"}, {})
            for genotype in (["C", "T"], ["C", "C"])]
    merged = compare_report.merge_module([_module([rows[0]]), _module([rows[1]])], ["Anton", "Livia"])
    texts = {v["sample_label"]: v["effect_bar"]["text"] for v in merged["variants"]}
    assert texts["Livia"].startswith("0 copies of T, the version studied") and "your" not in " ".join(texts.values()).lower()


def test_each_persons_block_names_them_and_reads_their_own_ancestry(monkeypatch, tmp_path) -> None:
    """A comparison's per-person block is that person's: "read from Livia's file", Livia's inferred ancestry, never the
    first person's (the report-wide one) and never "your file" (the seven-person cohort, 2026-12-22)."""
    same = {"m": ("1.0.0", "sha256:aa")}
    builts = []
    for sp, conf in (("EUR", 0.98), ("EAS", 0.91)):
        v = _row("rs1", ["A", "G"])
        v["ancestry_match"] = "included"
        module = _module([v])
        module["summary"]["ancestry_counts"] = {"read": 1, "assessable": 1, "included": 1, "not_included": 0,
                                                "no_match_coded": 0, "text_only": 0, "no_population": 0}
        built = _built([module], same)
        built["context"].update(sample_superpopulation=sp, sample_ancestry_words=sp.lower() + " words",
                                sample_ancestry={"confidence": conf})
        builts.append(built)
    feed = iter(builts)
    monkeypatch.setattr(report_logic, "build_report_context", lambda *args, **kw: next(feed))
    html = _page(compare_report.write_comparison([tmp_path / "a", tmp_path / "b"], ["Anton", "Livia"], tmp_path / "out"))
    # A link in a person's block opens its row on that person (`linkPerson`), who is named here.
    named = re.findall(r'class="person-col" data-person="([^"]+)"><h3 class="module-group person-head">([^<]+)<', html)
    assert named == [("Anton", "Anton"), ("Livia", "Livia")]
    blocks = re.split(r'class="person-col" data-person="[^"]+"><h3 class="module-group person-head">', html)[1:]
    anton = next(b for b in blocks if b.startswith("Anton")).split('class="section-howto"')[0]
    livia = next(b for b in blocks if b.startswith("Livia")).split('class="section-howto"')[0]
    flat = lambda text: " ".join(text.split())
    assert "read from Anton&#39;s file" in flat(anton) or "read from Anton's file" in flat(anton)
    assert "read from Livia&#39;s file" in flat(livia) or "read from Livia's file" in flat(livia)
    assert "eur words (EUR)" in flat(anton) and "98%" in flat(anton)
    assert "eas words (EAS)" in flat(livia) and "91%" in flat(livia) and "(EUR)" not in flat(livia)
    for block in (anton, livia):
        assert "your file" not in flat(block) and "your ancestry" not in flat(block)



def _unknown_gene_module(name: str) -> dict:
    """A gene-pair module whose one gene the file lists no position of (status unknown)."""
    site = {"gene": "CYP2C19", "rsid": "rs1", "chrom": "10", "start": 1, "ref": "G", "observed": [], "marks": [],
            "evidence": "restored_hom_ref", "restored_flank_bp": 40}
    gene = {"gene": "CYP2C19", "topic": "CYP2C19", "status": "unknown", "phenotype": "", "sites": [site],
            "candidates": [], "drug_rows": [], "structural_evidence": [], "rules": {},
            "ai_explain_links": [{"provider": "claude", "base": "https://claude.ai/new?q=", "q": "x",
                                  "label": "Ask Claude to explain: CYP2C19. Opens Claude with a prompt containing your DNA letters at these positions; nothing is sent until you click."}]}
    return {"module_name": name, "display_name": name.upper(), "genes": [gene], "members": [site]}


def test_each_persons_summary_standouts_and_gene_pairs_name_them(monkeypatch, tmp_path) -> None:
    """At a glance, What stands out and Combined results are each person's own in a comparison: they name the person,
    never "your file" or "you carry" (the pair rendered 2026-12-22 still spoke to "you" there), and each person's At a
    glance links reach that person's own gene-pair section, whose ids no longer repeat across people."""
    same = {"m": ("1.0.0", "sha256:aa")}
    builts = []
    for genotype in (["A", "G"], ["G", "G"]):
        v = _row("rs1", genotype)
        module = _module([v])
        module["standouts"] = [{"v": v, "text": "4.2× the odds for carriers of one copy, like you", "copies": genotype.count("G"),
                                "tone": "risk", "phenotype": ""}]
        built = _built([module], same)
        summary = {"clinvar": [], "strong": [], "drugs": [], "phenotype_calls": [], "panels": [],
                   "phenotype_undecided": [{"gene": "CYP2C19", "display_name": "PGX", "anchor": "module-pgx",
                                            "status": "unknown", "positions": 1}]}
        built["context"].update(opening_summary=summary, phenotype_modules=[_unknown_gene_module("pgx")])
        builts.append(built)
    feed = iter(builts)
    monkeypatch.setattr(report_logic, "build_report_context", lambda *args, **kw: next(feed))
    html = _page(compare_report.write_comparison([tmp_path / "a", tmp_path / "b"], ["Anton", "Livia"], tmp_path / "out"))
    flat = " ".join(html.replace("&#39;", "'").split())
    for slot, (name, copies) in enumerate((("Anton", 1), ("Livia", 2))):
        # one row for the gene in At a glance, naming both people, each linked to their own result (Anton, 2026-12-27)
        glance = flat.split('data-kind="genes"')[1].split("</section>")[0]
        assert glance.count("Function unknown: the file lists none of the 1 position this result reads") == 1
        assert f'<a href="#module-pgx-{slot}" title="Open {name}\'s result">not decided</a>' in glance and f'id="module-pgx-{slot}"' in flat
        assert f"(4.2× the odds for carriers of one copy, like {name}, {name} carries {copies}" in flat
        pairs = flat.split(f'id="module-pgx-{slot}"')[1].split("</article>")[0]
        assert f"{name}'s file lists none of the 1 position" in pairs and f"so {name}'s CYP2C19 result" in pairs
        assert f'id="phenotype-CYP2C19-{slot}"' in pairs and f"{name}'s letters" in flat
    # The shared words speak of the people compared, never to one reader (the module seat on Skin 0.4.6, 2026-12-24).
    assert "like you" not in flat and "sets the DNA files of 2 people side by side" in flat
    assert "your DNA" not in flat and "your file" not in flat.split('id="about"')[1].split("</section>")[0].lower()
    assert 'href="#module-pgx"' not in flat and 'id="phenotype-CYP2C19"' not in flat
    assert flat.count("<h2>At a glance</h2>") == 1 and "the file cannot say whether a prescribing guideline applies" in flat
    people_part = flat.split("<h2>At a glance</h2>")[1].split('id="about"')[0]
    assert "containing Livia's DNA letters" in people_part  # the AI links' tooltips, on the row and the gene pair
    ids = re.findall(r'id="([^"]+)"', html)
    assert len(ids) == len(set(ids)), sorted({i for i in ids if ids.count(i) > 1})  # each person's tables their own
    for gone in ("your file", "you carry", "Your file", "your DNA", "Your DNA", "Your letters", "Your results"):
        assert gone not in people_part, gone


def test_the_versions_a_medicine_test_knows_stand_above_everyones_results(monkeypatch, tmp_path) -> None:
    """Each person's block says them too, but is folded in a comparison, so the limit was not visible without a click
    (the model reviewer, 2026-12-28, of CYP2C19 *8/*17 read as *1/*17). A gene deciding no medicine says nothing."""
    def modules(slot: int) -> list[dict]:
        drugs = _pair_gene("called", "Poor Metabolizer", ("*2", "*2"), {"ACS": "Lower active drug"})
        return [{"module_name": "drugs", "display_name": f"Medicines · {slot}", "anchor": f"m-{slot}", "person_slot": slot,
                 "genes": [{**drugs, "versions_known": ["*1", "*2"]},
                           {"gene": "ABO", "status": "called", "phenotype": "O", "pair_lines": [], "drug_rows": [], "versions_known": ["O"]}]}]
    table, = compare_report.compare_gene_pairs([modules(0), modules(1)], ["Anton", "Livia"])
    assert table["limits"] == [{"gene": drugs_gene, "versions_known": ["*1", "*2"]} for drugs_gene in [table["rows"][0]["gene"]]]
    builts = []
    for genotype in (["A", "G"], ["G", "G"]):
        built = _built([_module([_row("rs1", genotype)])], {"m": ("1.0.0", "sha256:aa")})
        module = _unknown_gene_module("pgx")
        module["genes"] = [{**g, "versions_known": ["*1", "*2", "*17"], "drug_rows": [{"drug": "clopidogrel"}]} for g in module["genes"]]
        built["context"]["phenotype_modules"] = [module]
        builts.append(built)
    feed = iter(builts)
    monkeypatch.setattr(report_logic, "build_report_context", lambda *args, **kw: next(feed))
    flat = " ".join(_page(compare_report.write_comparison([tmp_path / "a", tmp_path / "b"], ["Anton", "Livia"], tmp_path / "out")).split())
    limit = flat.index("only these versions of CYP2C19: *1, *2, *17. It cannot see any other version")
    assert limit < flat.index('compare-scores gene-pairs keep-first">') < flat.index('<details class="person-fold">')


NO_QUESTION = {"found": True, "genes": "not applicable", "spots": "not applicable", "meaning": "A tested pair, no share of a trait."}


def test_a_gene_pair_section_stands_above_everyones_results_and_each_link_reaches_its_own_gene(monkeypatch, tmp_path) -> None:
    """The module seat on statins, 2026-12-26: both genes' "result in full" links went to the top of the person's results,
    and the explanation stood above the first person's block alone, where the others' links never led."""
    builts = []
    for _ in range(2):
        module = _unknown_gene_module("pgx")
        response = [{"drug": "fluvastatin", "response": "slower", "recommendation_strength": "strong", "clinical_context": ""}]
        module["genes"] = [{**module["genes"][0], "gene": gene, "topic": gene, "status": "called", "phenotype": f"{gene} usual",
                            "called_conclusions": [], "conclusion_parts": report_logic.factor_conclusions([]),
                            "drug_rows": response} for gene in ("SLCO1B1", "CYP2C9")]
        module["sections"] = [{"title": "Fluvastatin: how it is cleared", "slug": "fluvastatin-how-it-is-cleared", "genes": ["CYP2C9"],
                               "description": ["One enzyme **clears** it, a < b."], "heritability": NO_QUESTION},
                              {"title": "Statins into the liver", "slug": "statins-into-the-liver", "genes": ["SLCO1B1"],
                               "description": [], "heritability": NO_QUESTION}]
        built = _built([_module([_row("rs1", ["A", "G"])])], {"m": ("1.0.0", "sha256:aa")})
        built["context"]["phenotype_modules"] = [module]
        builts.append(built)
    feed = iter(builts)
    monkeypatch.setattr(report_logic, "build_report_context", lambda *args, **kw: next(feed))
    html = _page(compare_report.write_comparison([tmp_path / "a", tmp_path / "b"], ["Anton", "Livia"], tmp_path / "out"))
    # A README's bold is bold, its other signs stay text, and what heritability does not apply to is said once.
    assert html.count("One enzyme <strong>clears</strong> it, a &lt; b.") == 1
    assert html.count("Heritability does not apply to these sections.") == 1 and "apply to this section" not in html
    assert html.index("One enzyme <strong>") < html.index('class="ui compare-scores gene-pairs keep-first"')
    ids = set(re.findall(r'id="([^"]+)"', html))
    for slot, name in enumerate(("Anton", "Livia")):
        for gene in ("SLCO1B1", "CYP2C9"):
            target = f"phenotype-{gene}-{slot}"
            assert target in ids and re.search(rf'<a href="#{target}">{name}(?:\'|&#39;)s result in full</a>', html), target
    assert "about-pgx-fluvastatin-how-it-is-cleared" in ids
    assert html.count('href="#about-pgx-fluvastatin-how-it-is-cleared"') == 2          # beside each person's CYP2C9 only
    # Each person's full text waits closed under their name, with their results named on the closed line.
    folds = re.findall(r'<details class="person-fold"([^>]*)><summary>(.*?)</summary>', html, re.S)
    assert len(folds) == 2 and not any("open" in attributes for attributes, _ in folds)
    assert all("SLCO1B1: SLCO1B1 usual" in line and "CYP2C9: CYP2C9 usual" in line for _, line in folds)


# --- Rows written once, compressed, filled in on demand (the 367 MB comparison, 2026-12-22) ------------------

import shutil
import subprocess

from just_dna_pipelines.annotation import deferred_rows
from just_dna_pipelines.annotation.hf_modules import ModuleInfo
from just_dna_pipelines.annotation.restoration import unread_sites_path


def _write_long_comparison(monkeypatch, tmp_path, n: int) -> tuple[Path, list[str]]:
    """A comparison of ``n`` positions (more than a table's preview), and the page the template rendered for it."""
    rows_a = [_row(f"rs{i}", ["A", "G"]) for i in range(n)]
    rows_a[n - 1]["phenotype"] = "Ω café résumé"                       # unicode reaches the block and back
    for i, v in enumerate(rows_a):                                     # as apply_risk_order marks them
        v.update(higher_risk=True, risk_anchor=f"risk-m-{i}")
    rows_b = [_row(f"rs{i}", ["G", "G"]) for i in range(n)]
    versions = {"m": ("1.0.0", "sha256:aa")}
    builts = iter([_built([_module(rows_a)], versions), _built([_module(rows_b)], versions)])
    monkeypatch.setattr(report_logic, "build_report_context", lambda *args, **kw: next(builts))
    rendered: list[str] = []

    def recording_defer(html: str) -> str:
        rendered.append(html)
        return deferred_rows.defer_rows(html)

    monkeypatch.setattr(compare_report, "defer_rows", recording_defer)
    path = compare_report.write_comparison([tmp_path / "a", tmp_path / "b"], ["Anton", "Livia"], tmp_path / "out")
    return path, rendered


def _three_people_one_position(monkeypatch, tmp_path) -> str:
    """Anton and Mia carry A/G with one conclusion, Livia G/G with another; all three share the position's study."""
    studies = {"rs1": [{"pmid": "11", "population": "European", "conclusion": "c", "study_design": "gwas"}]}
    builts = []
    for genotype, conclusion in ((["A", "G"], "One copy raises it."), (["G", "G"], "Two copies raise it more."),
                                 (["A", "G"], "One copy raises it.")):
        v = _build_variant({"rsid": "rs1", "gene": "G", "genotype": genotype, "module": "m", "weight": 0.0,
                            "state": "significant", "direction": "risk", "phenotype": "p", "conclusion": conclusion},
                           studies)
        v["evidence_summary"] = {"population": "European", "papers": 1, "analyses": 1, "agreement": "single source"}
        builts.append(_built([_module([v])], {"m": ("1.0.0", "sha256:aa")}))
    feed = iter(builts)
    monkeypatch.setattr(report_logic, "build_report_context", lambda *args, **kw: next(feed))
    labels = ["Anton", "Livia", "Mia"]
    return _page(compare_report.write_comparison([tmp_path / n for n in labels], labels, tmp_path / "out"))


def test_an_opened_row_says_each_text_once_with_the_names_sharing_it_and_the_studies_once(monkeypatch, tmp_path) -> None:
    """Anton, 2026-12-22, of the seven-person page: the same conclusion stood once per person, and so did the
    studies, which belong to the position."""
    html = _three_people_one_position(monkeypatch, tmp_path)
    detail = html.split('<tr class="variant-detail"')[1].split("</tr>\n<tr class=\"variant-summary")[0]
    assert re.findall(r'<h4 class="group-head">([^<]+?) <span', detail) == ["Anton and Mia", "Livia"]
    assert detail.count("One copy raises it.") == 1 and detail.count("Two copies raise it more.") == 1
    assert detail.count('class="position-studies"') == 1 and detail.count("pubmed.ncbi.nlm.nih.gov/11/") == 1
    assert "Supporting studies" not in detail                      # no studies row inside a person's block
    # The paper is a link in the collapsed row too (Anton: "papers in Evidence are not links").
    row = html.split('<tr class="variant-summary compare-row')[1].split('<tr class="variant-detail"')[0]
    assert '<a href="https://pubmed.ncbi.nlm.nih.gov/11/" target="_blank" rel="noopener"' in row and "PMID 11" in row


@pytest.mark.parametrize(("cells", "filled", "missing", "expected"), [
    ([{"genotype_str": "A/G", "conclusion": "x"}, {"genotype_str": "A/G", "conclusion": "x"}], {}, {},
     [("row", "Anton and Livia")]),
    ([{"genotype_str": "A/G", "conclusion": "x"}, {"genotype_str": "A/G", "conclusion": "x", "restored": True}], {}, {},
     [("row", "Anton"), ("row", "Livia")]),                         # read and inferred are never one group
    ([{"genotype_str": "A/G", "conclusion": "x"}, None, None], {1: {"genotype_str": "G/G", "restored": True},
                                                                2: {"genotype_str": "G/G", "restored": True}}, {},
     [("row", "Anton"), ("filled", "Livia and Mia")]),
    ([{"genotype_str": "A/G"}, None, None], {}, {1: "Livia: not read clearly", 2: "Mia: not read clearly"},
     [("row", "Anton"), ("missing", "Livia and Mia")]),
    ([{"genotype_str": "A/G"}, None], {}, {}, [("row", "Anton"), ("missing", "Livia")]),
])
def test_people_are_grouped_by_what_their_file_says_at_a_position(cells, filled, missing, expected) -> None:
    labels = ["Anton", "Livia", "Mia"][:len(cells)]
    for cell, label in zip(cells, labels):
        if cell is not None:
            cell["sample_label"] = label
    groups = compare_report.detail_groups({"cells": cells, "filled": filled, "missing": missing}, labels)
    assert [(g["kind"], g["names"]) for g in groups] == expected
    assert sorted(slot for g in groups for slot in g["slots"]) == list(range(len(cells)))   # everyone, once
    assert all("not read clearly" == g["text"] for g in groups if g["kind"] == "missing" and missing)


def test_a_shared_effect_sentence_names_everyone_it_is_about() -> None:
    bar = {"text": "Anton carries no T: the study's 1.3× the odds is for carriers"}
    cells = [{"genotype_str": "C/C", "sample_label": "Anton", "effect_bar": bar},
             {"genotype_str": "C/C", "sample_label": "Livia", "effect_bar": dict(bar)}]
    group, = compare_report.detail_groups({"cells": cells}, ["Anton", "Livia"])
    assert group["effect_text"] == "Anton and Livia carry no T: the study's 1.3× the odds is for carriers"
    alone, = compare_report.detail_groups({"cells": cells[:1]}, ["Anton"])
    assert alone["effect_text"] == bar["text"] and not alone["shared"]


def test_a_comparison_s_rows_all_go_to_its_compressed_block_and_the_grid_library_is_in_the_page(monkeypatch, tmp_path) -> None:
    """The page draws a comparison's table as a grid from its block (Anton, 2026-12-22: "datagrids"), so no row of it
    stays in the page's HTML; the block and the page's index give every one back."""
    n = report_logic.TABLE_PREVIEW_ROWS + 15
    path, rendered = _write_long_comparison(monkeypatch, tmp_path, n)
    written = path.read_text(encoding="utf-8")
    assert SCRIPT_SLOT in rendered[0] and SCRIPT_SLOT not in written and "Tabulator" in written   # the library, inlined
    assert restore_rows(without_grid_library(written)) == rendered[0]   # byte for byte what the template rendered
    page = re.sub(r'<script type="application/octet-stream".*?</script>', "", without_grid_library(written), flags=re.S)
    assert len(re.findall(r'<tr class="variant-summary', page)) == 0
    assert len(re.findall(r'<tr class="variant-summary', rendered[0])) == n
    assert "Ω café résumé" not in page and "Ω café résumé" in _page(path)
    anchors = re.findall(r'<tr class="[^"]*" id="(risk-[^"]+)"', rendered[0])
    index = json.loads(re.search(r'id="deferredIndex">([^<]*)</script>', written).group(1))
    assert len(anchors) == n and set(anchors) <= set(index)        # every anchor that left the page can be found
    assert len(without_grid_library(written)) < len(rendered[0])


def test_a_single_report_s_page_gets_no_grid_library() -> None:
    plain = "<html><head><style></style></head><body></body></html>"
    assert inline_grid_library(plain) == plain and without_grid_library(plain) == plain
    slotted = plain.replace("</head>", STYLE_SLOT + SCRIPT_SLOT + "</head>")
    filled = inline_grid_library(slotted)
    assert "</script" not in filled.split('<script id="gridLibrary">')[1].split("</script>")[0]   # one script element
    assert len(filled) > 400_000 and "MIT licence" in filled and without_grid_library(filled) == slotted


def test_a_page_with_nothing_to_defer_is_unchanged_and_bad_pages_are_refused() -> None:
    plain = "<html><body><table><tbody id=\"t\"><tr class=\"variant-summary\"><td>x</td></tr></tbody></table></body></html>"
    assert deferred_rows.defer_rows(plain) == plain and deferred_rows.restore_rows(plain) == plain
    detail = '<html><body><table><tbody id="t"><tr class="variant-detail" id="d" hidden><td>é</td></tr></tbody></table></body></html>'
    once = deferred_rows.defer_rows(detail)
    assert once != detail and deferred_rows.restore_rows(once) == detail
    with pytest.raises(ValueError, match="already"):
        deferred_rows.defer_rows(once)
    with pytest.raises(ValueError, match="unclosed"):
        deferred_rows.defer_rows(detail.replace("</tr>", ""))
    with pytest.raises(ValueError, match="outside a table"):
        deferred_rows.defer_rows(detail.replace('<tbody id="t">', "<tbody>"))


# A DOM just large enough for the loading path: elements by id, a tbody that takes inserted rows (registering the
# ids in them), a detail row filled through innerHTML, and focus. The script and the blocks are the written page's.
_DEFERRED_DOM_JS = r"""
const input = JSON.parse(require("fs").readFileSync(0, "utf8"));
const byId = {};
function element(id, extra) {
    const el = Object.assign({ id: id, attrs: {}, hidden: false, childElementCount: 0, textContent: "",
        classList: { remove: () => {}, contains: () => false, toggle: () => {} },
        hasAttribute(a) { return a in this.attrs; }, getAttribute(a) { return this.attrs[a]; },
        setAttribute(a, v) { this.attrs[a] = v; }, closest: () => null, scrollIntoView: () => {},
        focus() { focused = this.id; }, remove() { delete byId[this.id]; } }, extra || {});
    byId[id] = el;
    return el;
}
let focused = null, inserted = "";
const tbody = element(input.tbody, { insertAdjacentHTML(where, html) {
    inserted += html;
    for (const m of html.matchAll(/<tr class="([^"]*)" id="([^"]+)"/g)) element(m[2], { classList: { remove: () => {}, contains: () => false } });
} });
element(input.tbody + "Deferred", { textContent: input.block });
element("deferredIndex", { textContent: input.index });
let asked_tables = null;
const detail = element(input.detail_id, { attrs: { "data-deferred": "" }, classList: { contains: c => c === "variant-detail" },
    closest: s => s === "tbody" ? tbody : null, innerHTML: "",
    querySelectorAll(s) { asked_tables = s; return []; } });
const summary = { nextElementSibling: detail };
const button = { attrs: {}, closest: () => summary, setAttribute(a, v) { this.attrs[a] = v; }, getAttribute(a) { return this.attrs[a]; } };
global.window = { addEventListener: () => {}, scrollY: 0 };
global.history = { replaceState: () => {} };
global.document = { addEventListener: () => {}, getElementById: id => byId[id] || null, querySelector: () => null };
eval(input.script);
setVariantDetails(button, true);
setTimeout(function() {
    const opened = { filled: detail.innerHTML === input.detail_html, shown: !detail.hidden,
                     block_gone: !byId[input.tbody + "Deferred"], tail: inserted === input.tail,
                     tables_labelled: typeof asked_tables === "string" && asked_tables.includes("table.ui") };
    revealRow({ preventDefault: () => {} }, input.reveal);
    setTimeout(function() { console.log(JSON.stringify(Object.assign(opened, { revealed: focused === input.reveal }))); }, 50);
}, 200);
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node to run the report's script")
def test_the_page_fills_an_opened_row_and_reveals_a_deferred_one_from_its_own_blocks(monkeypatch, tmp_path) -> None:
    n = report_logic.TABLE_PREVIEW_ROWS + 5
    path, _ = _write_long_comparison(monkeypatch, tmp_path, n)
    written = path.read_text(encoding="utf-8")
    tbody, blob = re.search(r'<script type="application/octet-stream" id="([^"]+)Deferred">([^<]*)</script>', written).groups()
    part = deferred_rows._unpack(blob)
    detail_id = next(iter(part["details"]))
    index = json.loads(re.search(r'id="deferredIndex">([^<]*)</script>', written).group(1))
    reveal = next(k for k, t in index.items() if t == tbody and k.startswith("risk-"))
    script = next(s for s in re.findall(r"<script>(.*?)</script>", written, re.S) if "withTableLoaded" in s)
    payload = json.dumps({"script": script, "tbody": tbody, "block": blob, "index": json.dumps(index),
                          "detail_id": detail_id, "detail_html": part["details"][detail_id], "tail": part["tail"],
                          "reveal": reveal})
    run = subprocess.run(["node", "-e", _DEFERRED_DOM_JS], input=payload, capture_output=True, text=True,
                         timeout=60)
    assert run.returncode == 0, run.stderr[-2000:]
    # `tables_labelled`: the tables inside the filled row are turned into phone cards as they arrive (the studies table
    # of an opened row was 760 px wide in a 338 px box, the module seat's review, 2026-12-24).
    assert json.loads(run.stdout) == {"filled": True, "shown": True, "block_gone": True, "tail": True,
                                      "tables_labelled": True, "revealed": True}


_WIDENED_JS = r"""
const input = JSON.parse(require("fs").readFileSync(0, "utf8"));
const from = input.script.indexOf("function withTableLoaded"), to = input.script.indexOf("/* A comparison's table as a grid");
const block = {remove() {}};
const tbody = {id: "t", innerHTML: "", insertAdjacentHTML(_, html) { this.innerHTML += html; },
               closest: () => ({matches: () => false})};
const document = {getElementById: id => id === "t" ? tbody : id === "tDeferred" ? block : null};
const deferredLoads = {}, deferredDetails = {}, deferredTails = {}, compareGrids = {}, PHONE_CARD_TABLES = "";
let wide = false; const drawn = [];
const drawsAsGrid = () => wide, labelPhoneTable = () => {};
const decodeDeferred = () => Promise.resolve({tail: "<tr>a</tr><tr>b</tr>", details: {d: "x"}});
const showCompareGrid = (body, part) => { drawn.push({tail: part.tail, details: part.details, left: body.innerHTML}); return Promise.resolve(); };
eval(input.script.slice(from, to) + `
withTableLoaded("t", () => {
    const cards = tbody.innerHTML;
    wide = true;
    withTableLoaded("t", () => withTableLoaded("t", () => console.log(JSON.stringify({cards: cards, drawn: drawn}))));
});`);
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node to run the report's script")
def test_a_table_read_as_phone_cards_becomes_a_grid_of_the_same_rows_when_the_window_widens() -> None:
    """Bones at 390 px, then 1366 px without a reload (the model reviewer, 2026-12-27): the grid drawn after the cards
    had no rows, and the cards' table stayed, 4,042 px wide."""
    template = (Path(compare_report.__file__).parent / "templates" / "longevity_report.html.j2").read_text(encoding="utf-8")
    run = subprocess.run(["node", "-e", _WIDENED_JS], input=json.dumps({"script": template}), capture_output=True, text=True, timeout=60)
    assert run.returncode == 0, run.stderr[-2000:]
    rows = "<tr>a</tr><tr>b</tr>"
    said = json.loads(run.stdout)
    assert said["cards"] == rows
    assert said["drawn"] == [{"tail": rows, "details": {"d": "x"}, "left": ""}] * 2      # asked twice, never emptied


_NARROWED_JS = r"""
const input = JSON.parse(require("fs").readFileSync(0, "utf8"));
const cut = name => { const at = input.script.indexOf(name); return input.script.slice(at, input.script.indexOf("\n}\n", at) + 3); };
const TABLE_PREVIEW_ROWS = 10, PHONE_CARD_TABLES = "", log = [];
const row = n => ({n: n, hidden: true, classList: {contains: c => c === "variant-summary", remove: c => { if (c === "preview-overflow") log.push("shown " + n); }}, querySelector: () => ({n: n})});
const search = {value: ""}, shell = {querySelector: () => search};
const table = {matches: () => false, closest: () => shell};
const tbody = {id: "t", children: [], closest: () => table, set innerHTML(html) { log.push("rows " + html); this.children = [row(0), row(1)]; }};
const document = {getElementById: () => tbody};
const setVariantDetails = (button, open) => log.push((open ? "open " : "closed ") + button.n);
const labelPhoneTable = () => {}, countShownRows = () => log.push("counted");
const filterLoadedTableRows = (input, id) => log.push("search " + input.value);
const deferredTails = {t: "<a><b>"}, GRID_PHONE = {matches: false}, compareGrids = {};
const grid = compareGrids.t = {id: "t", ready: Promise.resolve(), query: "rs1", rows: [{id: 0, open: false}, {id: 1, open: true}], leave: () => log.push("grid gone")};
eval(cut("function cardsAgain") + `
cardsAgain(grid).then(() => { const wide = log.length; GRID_PHONE.matches = true;
    return cardsAgain(grid).then(() => cardsAgain(grid)).then(() => console.log(JSON.stringify({wide: wide, log: log, grids: Object.keys(compareGrids), tails: Object.keys(deferredTails)}))); });`);
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node to run the report's script")
def test_a_grid_becomes_phone_cards_again_when_the_window_narrows() -> None:
    """A phone turned back upright left the reader dragging a grid sideways (the model reviewer, 2026-12-27)."""
    template = (Path(compare_report.__file__).parent / "templates" / "longevity_report.html.j2").read_text(encoding="utf-8")
    run = subprocess.run(["node", "-e", _NARROWED_JS], input=json.dumps({"script": template}), capture_output=True, text=True, timeout=60)
    assert run.returncode == 0, run.stderr[-2000:]
    assert json.loads(run.stdout) == {
        "wide": 0,                                  # a wide window keeps its grid
        "log": ["grid gone", "rows <a><b>", "closed 0", "open 1", "shown 1", "search rs1"],      # once, however often asked
        "grids": [], "tails": []}                   # so the next wide window draws a grid from these rows again


_IMPORTANT_ROWS_JS = r"""
const input = JSON.parse(require("fs").readFileSync(0, "utf8"));
const cut = function(name) { const at = input.script.indexOf(name); return input.script.slice(at, input.script.indexOf("\n}\n", at) + 3); };
const TABLE_PREVIEW_ROWS = input.limit;
eval(input.script.slice(input.script.indexOf("const GRID_IMPORTANT_EACH"), input.script.indexOf("function markImportantRows")) + cut("function markImportantRows")
     + "; const rows = input.rows; const n = markImportantRows(rows); const few = markImportantRows(input.rows.slice(0, input.limit));"
     + "console.log(JSON.stringify({n: n, few: few, each: GRID_IMPORTANT_EACH, groups: GRID_GROUPS, rows: rows.map(r => [r.id, r.group || null, r.strength === undefined ? null : r.strength])}));");
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node to run the report's script")
def test_a_long_table_opens_on_its_strongest_risk_and_protective_rows_apart() -> None:
    """Anton, 2026-12-23: "focus on something important but also ability to show everything", and "separate best
    protective and best risk positions". The page's own function is run on rows built here: read rows only, the
    strongest first under each heading, a finding with no size kept, an inferred row never picked."""
    template = (Path(report_logic.__file__).parent / "templates" / "longevity_report.html.j2").read_text(encoding="utf-8").replace("{{ subj.young }}", "children")
    limit = 10
    def row(i: int, rank: int, effect: float, side: str = "", tier: int = 9) -> dict:
        return {"id": i, "tierSort": tier, "people": [{"rank": rank, "effect": effect, "side": side}, {"rank": 4, "effect": 0, "side": ""}]}
    rows = ([row(i, 0, float(i), "risk") for i in range(20)]                       # 20 read risk rows, sizes 0..19
            + [row(20 + i, 1, float(i + 1), "prot") for i in range(3)]             # 3 read protective rows
            + [row(23, 2, 99.0, "prot"), row(24, 2, 99.0)]                         # inferred, however large: never
            + [row(25, 1, 0.0, tier=0), row(26, 1, 5.0, tier=1)]                   # the table's best tier is 0
            + [row(27 + i, 1, float(i + 1)) for i in range(4)])                    # no direction, sized
    run = subprocess.run(["node", "-e", _IMPORTANT_ROWS_JS], input=json.dumps({"script": template, "rows": rows, "limit": limit}),
                         capture_output=True, text=True, timeout=60)
    assert run.returncode == 0, run.stderr[-2000:]
    out = json.loads(run.stdout)
    risk, carrier, prot, tier, large = out["groups"]
    assert not any(group == carrier for _, group, _ in out["rows"])  # no carrier row among these
    by_group: dict = {}
    for i, group, strength in out["rows"]:
        if group is not None:
            by_group.setdefault(group, []).append((strength, i))
    each = out["each"]
    # The strongest risk rows, largest first; the unsized one (row 0) is beyond the cut here.
    assert [i for _, i in sorted(by_group[risk])] == list(range(19, 19 - each, -1))
    assert [i for _, i in sorted(by_group[prot])] == [22, 21, 20]
    assert [i for _, i in sorted(by_group[tier])] == [25]
    assert [i for _, i in sorted(by_group[large])] == [26, 30, 29, 28, 27]  # row 26 (size 5) is not in the best tier
    assert out["n"] == sum(len(v) for v in by_group.values()) and all(g in out["groups"] for g in by_group)
    picked = {i for v in by_group.values() for _, i in v}
    assert 23 not in picked and 24 not in picked
    assert out["few"] == 0  # a table no longer than the first screen is shown whole


# --- check-report on a comparison: each person's block read as theirs (2026-12-22: 5,652 false failures) --------

from just_dna_pipelines.annotation.report_check import check_report, exit_code
from just_dna_pipelines.annotation.report_logic import apply_ancestry_match, apply_effect_bars, apply_trait_labels


def _checked_comparison(monkeypatch, tmp_path, anton_rs2_inferred: bool = False, coverage: bool = False) -> Path:
    """Anton reads rs1 with a per-copy bar and rs2 as a study dot; Livia reads both with bars. Their studies are the
    same, written once in each person's expanded block; Anton's ancestry is EUR, Livia's EAS."""
    same = {"m": ("1.0.0", "sha256:aa")}
    studies = {"rs1": [{"pmid": "1", "population": "", "conclusion": "c", "study_design": "gwas", "ancestry": ["EUR"]}],
               "rs2": [{"pmid": "2", "population": "", "conclusion": "c", "study_design": "gwas", "ancestry": ["EUR"]},
                       {"pmid": "3", "population": "", "conclusion": "c", "study_design": "gwas", "ancestry": ["EUR"]}]}
    builts = []
    for superpopulation, rs2_unit in (("EUR", "model not stated"), ("EAS", "per copy of the effect allele")):
        rows = [_build_variant({"rsid": rsid, "gene": "G", "genotype": ["C", "T"], "module": "m", "weight": 0.0,
                                "state": "significant", "direction": "risk", "effect_size": 1.3, "effect_measure": "OR",
                                "effect_allele": "T", "trait_efo_id": "MONDO_1", "effect_unit": unit,
                                "phenotype": f"{rsid} finding"}, studies)
                for rsid, unit in (("rs1", "per copy of the effect allele"), ("rs2", rs2_unit))]
        if anton_rs2_inferred and superpopulation == "EUR":
            rows[1]["restored"] = True
        module = _module(rows)
        apply_effect_bars(rows)
        apply_trait_labels(rows, "M")
        module["summary"]["ancestry_counts"] = apply_ancestry_match(rows, superpopulation)
        built = _built([module], same)
        built["context"].update(sample_superpopulation=superpopulation, sample_ancestry_words=superpopulation.lower(),
                                sample_ancestry={"confidence": 0.95})
        if coverage:
            built["context"]["coverage_notes"] = report_logic.module_coverage_notes(
                [{"name": "m", "coverage": {"sites": 5, "read": 2, "quality_filtered": 2, "no_nearby_call": 1}}])
        builts.append(built)
    feed = iter(builts)
    monkeypatch.setattr(report_logic, "build_report_context", lambda *args, **kw: next(feed))
    return compare_report.write_comparison([tmp_path / "a", tmp_path / "b"], ["Anton", "Livia"], tmp_path / "out")


@pytest.mark.parametrize("anton_rs2_inferred", [False, True], ids=["both-read", "one-cell-inferred"])
def test_check_report_reads_a_comparison_per_person(monkeypatch, tmp_path, anton_rs2_inferred) -> None:
    """A person's sentence counts their read rows: a shared mark beside their inferred cell is not theirs to count."""
    findings = check_report(_checked_comparison(monkeypatch, tmp_path, anton_rs2_inferred), layout=False)
    failed = [f for f in findings if f.outcome == "failed"]
    assert failed == [], failed
    summaries = {f.where for f in findings if f.check == "ancestry" and f.where.startswith("section summary")}
    assert {w.split("(")[-1].rstrip(")") for w in summaries} == {"Anton", "Livia"}
    # The position's studies table, shown once under everyone's results, is set against the shared Evidence cell.
    assert {f.where for f in findings if f.check == "evidence"} == {"rs1 C/T", "rs2 C/T"}
    # The comparison's manifest records each person's rows, so every check ran: nothing is left not assessed.
    assert not [f for f in findings if f.outcome == "not_assessed"]
    assert exit_code(findings) == 0


@pytest.mark.parametrize(("old", "new", "check", "said"), [
    ("read from Livia's file", "read from your file", "ancestry", "says 'your'"),
    ("Of the 2 results read from Livia's file whose studies carry ancestry codes, 0 include",
     "Of the 2 results read from Livia's file whose studies carry ancestry codes, 2 include", "ancestry", "says 2 of 2"),
    ("✓ includes Anton's ancestry", "✓ includes Livia's ancestry", "ancestry", "the rows mark"),
], ids=["your-in-a-comparison", "count-not-the-person's", "mark-moved-to-another-person"])
def test_each_comparison_tampering_is_caught_naming_the_person(monkeypatch, tmp_path, old, new, check, said) -> None:
    report = _checked_comparison(monkeypatch, tmp_path)
    html = _page(report).replace("&#39;", "'")
    assert old in html, old
    report.write_text(html.replace(old, new), encoding="utf-8")
    failed = [f for f in check_report(report, layout=False) if f.outcome == "failed"]
    assert failed and all(f.check == check for f in failed) and any(said in f.detail for f in failed), failed


def test_a_comparison_never_says_your_of_a_person_and_check_report_holds_it(monkeypatch, tmp_path) -> None:
    """The lead, 2026-12-24: "Son 2: your DNA was read here..." in a cell and "your report" in the counts fold. Each
    person's coverage note and reasons name them; a report sentence put back as "your" fails check-report."""
    report = _checked_comparison(monkeypatch, tmp_path, coverage=True)
    html = _page(report).replace("&#39;", "'")
    for name in ("Anton", "Livia"):
        assert f"2 are in {name}'s report and 3 are not" in html
        assert f"not in {name}'s report</summary>" in html
    assert "their DNA was read here, but not clearly enough" in html and "your report" not in html
    assert "your DNA was read" not in html and "A bar shows what your" not in html
    findings = check_report(report, layout=False)
    assert [f for f in findings if f.outcome == "failed"] == []
    assert [f.outcome for f in findings if f.check == "cohort" and f.where == "report"] == ["passed"]
    report.write_text(html.replace("are in Livia's report", "are in your report", 1), encoding="utf-8")
    failed = [f for f in check_report(report, layout=False) if f.outcome == "failed"]
    assert [(f.check, f.where) for f in failed] == [("cohort", "report")] and "in your report" in failed[0].detail


def test_a_person_s_missing_reason_says_their_never_your() -> None:
    assert report_logic.coverage_reason_text("quality_filtered", person=True).startswith("their DNA was read here")
    assert report_logic.coverage_reason_text("quality_filtered").startswith("your DNA was read here")
    assert report_logic.coverage_reason_text(None, person=True) == "not recorded why"
    words = compare_report._missing_words({"chrom": "1", "start": 5}, 1, "Son 2", [None, {("1", 5): "no_nearby_call"}])
    assert words == "Son 2: their test did not read this part of the DNA, or not clearly"


def test_a_position_s_studies_table_short_of_the_evidence_cell_fails(monkeypatch, tmp_path) -> None:
    report = _checked_comparison(monkeypatch, tmp_path)
    html = _page(report)
    assert html.count('class="position-studies"') == 2             # once per position, never once per person
    pmid = html.index('/3/"', html.rindex('class="position-studies"'))  # rs2's second study, in its studies table
    row_start, row_end = html.rindex("<tr", 0, pmid), html.index("</tr>", pmid) + len("</tr>")
    report.write_text(html[:row_start] + html[row_end:], encoding="utf-8")
    failed = [f for f in check_report(report, layout=False) if f.outcome == "failed"]
    assert [(f.check, f.where) for f in failed] == [("evidence", "rs2 C/T")], failed


def test_the_overview_opens_on_who_is_compared_and_how_their_sections_compare(monkeypatch, tmp_path) -> None:
    """Anton, 2026-12-22: the first tab "should mention which samples went to report and how do they compare while you
    give anton kulaga stats with no Livia". It names each person's sample file, counts each module's positions by how
    they compare (once per position), and sets each person's own read and inferred counts side by side; each person's
    At a glance follows in a column, and no per-person "What each section read" table is left."""
    same = {"m": ("1.0.0", "sha256:aa"), "n": ("1.0.0", "sha256:bb")}
    def person(m_rows: list[dict], n_rows: list[dict], read_m: int, inferred_m: int) -> dict:
        built = _built([_module(m_rows, "m"), _module(n_rows, "n")], same)
        built["context"]["opening_summary"] = {"clinvar": [], "strong": [], "drugs": [], "phenotype_calls": [],
                                               "phenotype_undecided": [], "panels": [
            {"display_name": "M", "anchor": "module-m", "read": read_m, "inferred": inferred_m, "sites": None,
             "sites_read": None, "unit": "results"},
            {"display_name": "N", "anchor": "module-n", "read": 1, "inferred": 0, "sites": None, "sites_read": None,
             "unit": "results"}]}
        return built
    anton = person([_row("rs1", ["A", "G"]), _row("rs2", ["C", "T"]), _row("rs4", ["T", "T"])], [_row("rs3", ["A", "A"])], 3, 0)
    livia = person([_row("rs1", ["G", "G"]), _row("rs4", ["T", "T"], restored=True)], [_row("rs3", ["A", "A"])], 1, 1)
    anton["context"].update(sample_superpopulation="EUR", sample_ancestry_words="European",
                            sample_ancestry={"confidence": .98, "fine_population": "CEU",
                                             "fine_confidence": .75, "fine_panel": "1000g"})
    livia["context"].update(sample_superpopulation=None, sample_ancestry={"confidence": .4, "fine_population": "IBS"})
    builts = iter([anton, livia])
    monkeypatch.setattr(report_logic, "build_report_context", lambda *args, **kw: next(builts))
    html = _page(compare_report.write_comparison([tmp_path / "anton.vcf", tmp_path / "livia.vcf"], ["Anton", "Livia"],
                                                 tmp_path / "out"))
    overview = html.split('id="comparison-overview"')[1].split("</section>")[0]
    people = overview.split('class="ui summary-panels compare-people"')[1].split("</table>")[0]
    assert [re.sub(r"<[^>]+>", "", c) for c in re.findall(r"<td>(.*?)</td>", people)] == [
        "Anton", "anton.vcf&#9888; no inferred results", "European", "98%",
        "Livia", "livia.vcf&#9888; no inferred results", "not clear from the file", ""]
    # The model is named once for everyone, and no finer group stands here (Anton, 2026-12-28).
    assert overview.count("Model: Continental group.") == 1
    assert "Utah residents" not in overview and "IBS" not in overview and "How was this estimated" not in html
    assert re.findall(r"<td><strong>([^<]+)</strong></td><td>([^<]+)<", people) == [
        ("Anton", "anton.vcf"), ("Livia", "livia.vcf")]
    # the folded table of numbers under the heat map is gone (Livia, 2026-12-24); the counts it gave stay in the data
    assert "compare-overview" not in overview and "numbers, section by section" not in html
    glance = html.split('<table class="glance-frame"')[1].split("</thead>")[0]
    assert re.findall(r"<button[^>]*>([^<]+)</button>", glance) == ["Finding", "Anton", "Livia"]
    assert "What each section read" not in html
    # no page-wide list of higher-risk chips in a comparison (Anton, 2026-12-22: 581 chips tied to no person)
    assert 'id="higher-risk"' not in html and "Higher-risk results" not in html


def _placed(rsid: str, genotype: list[str], chrom: str, start: int, ref: str) -> dict:
    v = _build_variant({"rsid": rsid, "gene": "G", "genotype": genotype, "module": "m", "weight": 0.0,
                        "state": "significant", "direction": "risk", "phenotype": f"{rsid} result",
                        "chrom": chrom, "start": start, "ref": ref}, {})
    v["restored"] = False
    return v


def test_a_person_without_a_row_is_shown_with_their_own_file_at_that_position(tmp_path) -> None:
    """Anton, 2026-12-22, of the ClinVar tab: "if at least one person has it than you show outer join in table for two
    and for the second person we have inferred value". Livia's file has a call at Anton's first position, of a genotype
    the module has no entry for: it is her genotype, read directly, and the two are compared on it. At the second her
    file has no call, and a callset this small cannot have an absence read as the reference: no reading, with why."""
    livia_dir = tmp_path / "livia"
    livia_dir.mkdir()
    pl.DataFrame({"chrom": ["1"], "start": [100], "ref": ["C"], "alt": ["G"], "GT": ["1/1"],
                  "genotype": [["G", "G"]]},
                 schema={"chrom": pl.String, "start": pl.UInt32, "ref": pl.String, "alt": pl.String, "GT": pl.String,
                         "genotype": pl.List(pl.String)}).write_parquet(livia_dir / "user_vcf_normalized.parquet")
    anton = _module([_placed("rs1", ["C", "T"], "1", 100, "C"), _placed("rs2", ["A", "T"], "2", 200, "A")])
    livia = _module([])
    wanted = compare_report.sites_without_rows([[anton, livia]], 2)
    assert wanted == [{}, {("1", 100): "C", ("2", 200): "A"}]
    fills = [{}, compare_report.site_genotypes(livia_dir, wanted[1])]
    assert fills[1][("1", 100)].status == "called" and fills[1][("1", 100)].genotype_str == "G/G"
    assert fills[1][("2", 200)].status == "none" and fills[1][("2", 200)].reason == "restoration_off"
    merged = compare_report.merge_module([anton, livia], ["Anton", "Livia"], None, fills)
    by_rsid = {p["lead"]["rsid"]: p for p in merged["positions"]}
    assert by_rsid["rs1"]["kind"] == "differ" and by_rsid["rs1"]["filled"] == {
        1: {"genotype_str": "G/G", "restored": False, "status": "called"}}
    assert by_rsid["rs2"]["kind"] == "one" and by_rsid["rs2"]["filled"] == {}
    assert by_rsid["rs2"]["missing"] == {1: "Livia: " + report_logic.coverage_reason_text("restoration_off", person=True)}


def _cat_place(ref: str, genotype: list[str], finding: str) -> dict:
    v = _placed(f"B1:100:{ref}", genotype, "B1", 100, ref)
    return {**v, "phenotype": finding}


def test_one_place_tested_in_two_ways_gives_each_animal_its_own_result_in_both_rows() -> None:
    """Cat traits 0.1.2 (the model reviewer, 2026-12-29): one cat's file writes GA>T (a letter deleted) and the other's
    G>T (the common change), both shown as T/T. Each row said the other cat had "no result in the module", and the two
    were counted as the same genotype."""
    coon = _module([_cat_place("GA", ["T", "T"], "Deleted letter twice")])
    doll = _module([_cat_place("G", ["T", "T"], "Common change only: two copies")])
    fills = [{("B1", 100): SiteGenotype("called", "T/T", other_ref="GA")},
             {("B1", 100): SiteGenotype("called", "T/T", other_ref="G")}]
    merged = compare_report.merge_module([coon, doll], ["Coon", "Doll"], None, fills)
    first, second = merged["positions"]
    assert [p["kind"] for p in (first, second)] == ["one", "one"] and not first["filled"] and not second["filled"]
    assert first["label"].startswith("Read for Coon; tested differently for Doll")
    assert first["elsewhere"][1]["finding"] == "Common change only: two copies"
    assert first["elsewhere"][1]["row_target"] == second["row_target"] and second["elsewhere"][0]["row_target"] == first["row_target"]
    assert [g["kind"] for g in first["detail_groups"]] == ["row", "elsewhere"]
    assert compare_report.read_differences(merged, 2) == {"differ": 0, "comparable": 0}


def test_the_page_links_the_other_row_s_result_instead_of_saying_there_is_none(monkeypatch, tmp_path) -> None:
    builts = iter([_built([_module([_cat_place(ref, ["T", "T"], finding)], "a")], {"a": ("1.0.0", "sha256:aa")})
                   for ref, finding in (("GA", "Deleted letter twice"), ("G", "Common change only: two copies"))])
    monkeypatch.setattr(report_logic, "build_report_context", lambda *args, **kw: next(builts))
    html = _page(compare_report.write_comparison([tmp_path / "a", tmp_path / "b"], ["Coon", "Doll"], tmp_path / "out"))
    found = re.findall(r'Tested differently:</small> <a class="row-link" data-person="([^"]+)" href="#([^"]+)"[^>]*>([^<]+)</a>', html)
    # The link names its animal: the grid's cells do not, and the row then opened without its conclusion.
    assert {(person, finding) for person, _, finding in found} == {("Coon", "Deleted letter twice"), ("Doll", "Common change only: two copies")}
    links = [(target, finding) for _, target, finding in found]
    assert sorted(finding for _, finding in links) == ["Common change only: two copies", "Deleted letter twice"]
    assert all(html.count(f'id="{target}"') == 1 for target, _ in links)
    assert "no result in the module" not in html


def test_equal_letters_over_other_reference_letters_are_not_the_same_genotype() -> None:
    """The file has no row of its own here: its T/T over GA is another change than the row's T/T over G."""
    doll = _module([_cat_place("G", ["T", "T"], "Common change only: two copies")])
    fills = [{}, {("B1", 100): SiteGenotype("called", "T/T", other_ref="GA")}]
    pos = compare_report.merge_module([doll, _module([])], ["Doll", "Coon"], None, fills)["positions"][0]
    assert pos["kind"] == "differ" and pos["filled"][1]["other_ref"] == "GA"


@pytest.mark.parametrize(("ref", "genotype", "asked", "expected"), [
    ("GA", ["TA", "TA"], "G", SiteGenotype("called", "T/T", other_ref="GA", respelled=True)),
    ("GA", ["GA", "TA"], "G", SiteGenotype("called", "G/T", other_ref="GA", respelled=True)),
    ("GA", ["T", "T"], "G", SiteGenotype("called", "T/T", other_ref="GA")),        # a letter deleted: no G letter to give
    ("G", ["T", "T"], "GA", SiteGenotype("called", "T/T", other_ref="G")),         # never extended: A was not read
])
def test_a_record_over_other_reference_letters_is_named_as_such(tmp_path, ref, genotype, asked, expected) -> None:
    _calls_at_one_site(tmp_path / "cat", [(ref, "T", genotype)])
    assert compare_report.site_genotypes(tmp_path / "cat", {("1", 100): asked})[("1", 100)] == expected


def test_an_empty_or_half_empty_entry_is_no_reading_in_a_comparison(tmp_path: Path) -> None:
    """`./1` holds one letter and was shown as that person's one-letter genotype."""
    records = [(100, "./.", []), (200, "./1", ["G"]), (300, "./1", ["G"]), (300, "0/1", ["A", "G"]), (400, "1", ["G"])]
    pl.DataFrame({"chrom": ["1"] * len(records), "start": [r[0] for r in records], "ref": ["A"] * len(records),
                  "alt": ["G"] * len(records), "GT": [r[1] for r in records], "genotype": [r[2] for r in records]},
                 schema={"chrom": pl.String, "start": pl.UInt32, "ref": pl.String, "alt": pl.String, "GT": pl.String,
                         "genotype": pl.List(pl.String)}).write_parquet(tmp_path / "user_vcf_normalized.parquet")
    got = compare_report.site_genotypes(tmp_path, {("1", s): "A" for s in (100, 200, 300, 400)})
    assert got == {("1", 100): SiteGenotype("none", reason="no_reading"),
                   ("1", 200): SiteGenotype("none", reason="no_reading"),
                   ("1", 300): SiteGenotype("called", "A/G"),      # another record there does read it
                   ("1", 400): SiteGenotype("called", "G")}        # one copy, as on a man's X: complete


@pytest.mark.parametrize("absence_means", ["blocks", "weak_reference"])
def test_a_place_read_too_poorly_is_said_so_when_nothing_is_inferred_for_the_file(tmp_path: Path, absence_means: str) -> None:
    """The Labrador's medicine-sensitivity cell said "their test gave no result here", while the count above it said
    the DNA was read there and not clearly enough: with inference off the cell never asked what the filter dropped."""
    sample = tmp_path / "sample"
    _calls_at_one_site(sample, [("A", "T", ["A", "T"])])
    pl.DataFrame({"chrom": ["1"], "start": [500]}, schema={"chrom": pl.String, "start": pl.UInt32}).write_parquet(
        sample / restoration.FILTERED_OUT_SITES_NAME)
    (sample / compare_report.VCF_FACET_NAME).write_text(json.dumps({**_WGS_FACET, "absence_means": absence_means}), encoding="utf-8")
    got = compare_report.site_genotypes(sample, {("1", 500): "C", ("1", 600): "G"})
    assert got[("1", 500)] == SiteGenotype("none", reason="quality_filtered")
    assert got[("1", 600)] == SiteGenotype("none", reason="restoration_off")


@pytest.mark.parametrize(("rows", "words"), [
    ([{"genotype_str": "A/G"}, {"genotype_str": "G/G", "restored": True}], "Different, one inferred"),
    ([{"genotype_str": "A/G"}, {"genotype_str": "G/G", "restored": True}, {"genotype_str": "G/G", "restored": True}],
     "Different, some inferred"),
])
def test_an_inferred_difference_is_one_for_two_people_and_some_for_more(rows, words) -> None:
    """Seven people, 2026-12-22: "one inferred" read wrong where several of them were."""
    assert compare_report.compare_kind(rows, ["Anton", "Livia", "Mia"][:len(rows)]) == ("differ-inf", words)


def _calls_at_one_site(sample_dir, records: list[tuple[str, str, list[str]]]) -> None:
    """A normalized parquet holding several passing records at 1:100, each (ref, alt, genotype)."""
    sample_dir.mkdir()
    pl.DataFrame({"chrom": ["1"] * len(records), "start": [100] * len(records), "ref": [r for r, _, _ in records],
                  "alt": [a for _, a, _ in records], "GT": ["0/1"] * len(records), "genotype": [g for _, _, g in records]},
                 schema={"chrom": pl.String, "start": pl.UInt32, "ref": pl.String, "alt": pl.String, "GT": pl.String,
                         "genotype": pl.List(pl.String)}).write_parquet(sample_dir / "user_vcf_normalized.parquet")


@pytest.mark.parametrize("reverse", [False, True])
def test_two_records_at_a_position_are_read_by_the_module_s_ref_never_by_row_order(tmp_path, reverse) -> None:
    """astra's review, 2026-12-22: with two records at one position the answer was the first row's, so reversing them
    changed the genotype. The record whose ref is the module's is read; two such records that disagree are no reading."""
    snv_and_indel = [("A", "T", ["A", "T"]), ("AT", "A", ["AT", "A"])]
    _calls_at_one_site(tmp_path / "one", snv_and_indel[::-1] if reverse else snv_and_indel)
    assert compare_report.site_genotypes(tmp_path / "one", {("1", 100): "A"})[("1", 100)] == SiteGenotype("called", "A/T")
    assert compare_report.site_genotypes(tmp_path / "one", {("1", 100): "AT"})[("1", 100)] == SiteGenotype("called", "A/AT")
    disagree = [("A", "T", ["A", "T"]), ("A", "C", ["A", "C"])]
    _calls_at_one_site(tmp_path / "two", disagree[::-1] if reverse else disagree)
    got = compare_report.site_genotypes(tmp_path / "two", {("1", 100): "A"})[("1", 100)]
    assert got == SiteGenotype("none", reason="conflicting_calls")
    assert "conflicting_calls" in report_logic.COVERAGE_REASON_TEXT


@pytest.mark.parametrize(("a", "b", "kind"), [
    ("A/T", "A|T", "same"), ("A/T", "T|A", "same"), ("T/A", "A/T", "same"),
    ("A/T", "A/A", "differ"), ("A", "A/A", "differ"), ("A|T", "A|C", "differ"),
])
def test_two_genotypes_are_the_same_when_their_alleles_are_whatever_the_phase(a, b, kind) -> None:
    """astra's review, 2026-12-22: "Different, all read" for A/T beside A|T. Order and phase do not make a difference;
    the alleles and how many there are do."""
    assert compare_report.compare_kind([{"genotype_str": a}, {"genotype_str": b}], ["Anton", "Livia"])[0] == kind


def _score(pgs_id: str, trait: str, percentile: str, **more) -> dict:
    return {"pgs_id": pgs_id, "trait": trait, "status": "assessed" if percentile else "not_assessed", "percentile": percentile,
            "reason": "" if percentile else "no reference distribution for a percentile", "panel": "EUR", "reliable": True,
            "caveat": "", "matched": "10 of 10", "higher_means": "higher score = more of it", "curated": True,
            "training_ancestry": ["EUR"], "ancestry_note": "", "ancestry_mismatch": False, "tier_text": "", **more}


def test_scores_are_one_record_each_with_a_cell_per_person() -> None:
    a = [_score("PGS000002", "B trait", "40th"), _score("PGS000001", "A trait", "10th")]
    b = [_score("PGS000001", "A trait", "90th")]
    records = compare_report.compare_scores([a, b])
    assert [r["pgs_id"] for r in records] == ["PGS000001", "PGS000002"]            # by trait, then id
    assert [[c and c["percentile"] for c in r["cells"]] for r in records] == [["10th", "90th"], ["40th", None]]
    assert compare_report.compare_scores([[], []]) == [] and compare_report.compare_scores([[{"pgs_id": ""}]]) == []


def test_a_score_not_assessed_says_why_about_the_person_it_stands_under() -> None:
    """Nine exomes side by side each read "your file is not a whole genome ... is not your score" under a name."""
    reason = "your file is not a whole genome: 12 of the score's 77 positions are in it, so their sum is not your score"
    mine = _score("PGS000001", "A trait", "")
    record, = compare_report.compare_scores([[{**mine, "reason": reason}], [_score("PGS000001", "A trait", "90th")]])
    assert record["cells"][0]["reason"] == ("their file is not a whole genome: 12 of the score's 77 positions are in "
                                            "it, so their sum is not their score")
    assert record["cells"][1]["reason"] == ""


def test_a_comparison_shows_each_score_once_with_every_persons_percentile(monkeypatch, tmp_path) -> None:
    """Anton, 2026-12-22: the scores stood as one row per person, the person in the score's name; and the section of
    scores computed in the app showed the first person's alone, as "Your percentile"."""
    same = {"m": ("1.0.0", "sha256:aa")}
    builts = []
    for percentile, mismatch in (("12th", False), ("88th", True)):
        module = _module([_row("rs1", ["A", "G"])])
        module["pgs_scores"] = [_score("PGS000018", "Coronary artery disease", percentile, ancestry_mismatch=mismatch,
                                       ancestry_note="trained in people of European ancestry, not in your ancestry (East Asian)" if mismatch else "")]
        built = _built([module], same)
        built["context"]["prs_traits"] = [{"trait": "Height", "scores": [
            {"pgs_id": "PGS000297", "percentile": percentile, "panel": "EUR", "reliable": True, "caveat": "",
             "matched": "5 of 5", "higher_means": "higher score = taller", "curated": True}]}]
        builts.append(built)
    builts[1]["context"]["prs_traits"].append({"trait": "Sleep", "scores": [
        {"pgs_id": "PGS000900", "percentile": "50th", "panel": "EUR", "reliable": True, "caveat": "", "matched": "",
         "higher_means": "Not curated: read the percentile at face value", "curated": False}]})
    feed = iter(builts)
    monkeypatch.setattr(report_logic, "build_report_context", lambda *args, **kw: next(feed))
    html = _page(compare_report.write_comparison([tmp_path / "a", tmp_path / "b"], ["Anton", "Livia"], tmp_path / "out"))
    # The module's score is one block: named once, then a column per person.
    assert html.count('<figure class="score-chart"') == 1
    block = html.split('<figure class="score-chart"')[1].split("</figure>")[0]
    module_table = block.split('class="ui prs-scores module-pgs compare-scores"')[1].split("</table>")[0]
    assert block.count("PGS000018</a>") == 1 and module_table.count('<th class="score-person">') == 2
    assert "<strong>12th</strong>" in module_table and "<strong>88th</strong>" in module_table
    assert "not in their ancestry (East Asian)" in module_table and "your" not in module_table.lower()
    section = html.split('id="polygenic-scores"')[1].split("</section>")[0]
    assert "Your percentile" not in html and section.count("PGS000297</a>") == 1
    assert re.findall(r"<strong>(\w+)</strong>", section.split("PGS000297</a>")[1].split("</tr>")[0]) == ["12th", "88th"]
    assert "Not scored for Anton" in section.split("PGS000900</a>")[1].split("</tr>")[0]   # only Livia has it


def test_scores_asked_for_by_id_are_computed_for_every_person(monkeypatch, tmp_path) -> None:
    """`compare-report --pgs`: a comparison had no way to ask for a score no module declares (Anton, 2026-12-25,
    intelligence scores beside cognitive_intelligence 3.0.1, which ships none)."""
    same = {"m": ("1.0.0", "sha256:aa")}
    asked = []
    def built(*args, pgs_ids=None, **kw):
        asked.append(pgs_ids)
        b = _built([_module([_row("rs1", ["A", "G"])])], same)
        b["context"]["prs_traits"] = [{"trait": "intelligence", "scores": [
            {"pgs_id": i, "percentile": "50th", "panel": "EUR", "reliable": True, "caveat": "", "matched": "",
             "higher_means": "", "curated": False} for i in pgs_ids or []]}]
        return b
    monkeypatch.setattr(report_logic, "build_report_context", built)
    for name in ("a", "b"):
        (tmp_path / name / "modules").mkdir(parents=True)
        ran = AnnotationManifest(user_name="u", sample_name=name, source_vcf=f"{name}.vcf", modules=[])
        (tmp_path / name / "modules" / "manifest.json").write_text(ran.model_dump_json(), encoding="utf-8")
    result = CliRunner().invoke(cli_app, ["compare-report", str(tmp_path / "a"), str(tmp_path / "b"), "-l", "Anton", "-l",
                                      "Livia", "--out-dir", str(tmp_path / "out"), "--pgs", "PGS001232", "--pgs", "PGS002135"])
    assert result.exit_code == 0, result.output
    assert asked == [["PGS001232", "PGS002135"]] * 2
    section = _page(next((tmp_path / "out").glob("*.html"))).split('id="polygenic-scores"')[1].split("</section>")[0]
    assert section.count("PGS001232</a>") == section.count("PGS002135</a>") == 1
    refused = CliRunner().invoke(cli_app, ["compare-report", str(tmp_path / "a"), str(tmp_path / "b"), "--pgs", "height"])
    assert refused.exit_code == 2 and len(asked) == 2     # a wrong id stops before any work


def test_scores_each_person_s_own_run_asked_for_stand_side_by_side(monkeypatch, tmp_path) -> None:
    """Computed with `annotate --pgs` for each person, they were missing from the comparison (2027-01-02)."""
    people = []
    for name, percentile in (("a", 12.0), ("b", 88.0)):
        sample = tmp_path / name
        (sample / "modules").mkdir(parents=True)
        ran = AnnotationManifest(user_name="u", sample_name=name, source_vcf=f"{name}.vcf", modules=[])
        (sample / "modules" / "manifest.json").write_text(ran.model_dump_json(), encoding="utf-8")
        pl.DataFrame({"chrom": ["1"], "start": [1]}).write_parquet(sample / "user_vcf_normalized.parquet")
        module_prs.requested_prs_rows(sample, ["PGS001232"], "EUR", lambda n, ids, a, p=percentile: [
            {"pgs_id": i, "percentile": p, "percentile_reliable": True, "percentile_caveat": "", "match_rate": 0.95,
             "variants_matched": 950, "variants_total": 1000, "reference_panel_ancestry": "EUR",
             "trait_reported": "Height", "curation_status": "", "higher_percentile_means": ""} for i in ids])
        people.append(sample)
    monkeypatch.setattr(report_logic, "score_trait_ids", lambda ids: {})
    monkeypatch.setattr(report_logic, "sample_ancestry", lambda sample_dir: None)
    def never(*args, **kw):
        raise AssertionError("a comparison scores nothing by itself")
    monkeypatch.setattr(module_prs, "score_ids_cached", never)
    html = _page(compare_report.write_comparison(people, ["Anton", "Livia"], tmp_path / "out"))
    row = html.split('id="polygenic-scores"')[1].split("PGS001232</a>")[1].split("</tr>")[0]
    assert re.findall(r"<strong>(\w+)</strong>", row) == ["12", "88"]


def _trait_score(pgs_id: str, percentile: Optional[float], means: str = "A higher score means more of it", **more) -> dict:
    return _score(pgs_id, "Thinking", f"{percentile}" if percentile is not None else "", higher_means=means,
                  **{"scored": {"percentile": percentile}, **more})


def test_several_scores_for_one_trait_are_summed_up_per_person() -> None:
    """Anton read the first of five intelligence charts as the answer, 2026-12-25."""
    one = [_trait_score("PGS000001", 90.4), _trait_score("PGS000002", 86.9), _trait_score("PGS000003", 98.0)]
    two = [_trait_score("PGS000001", 38.1), _trait_score("PGS000002", 74.8), _trait_score("PGS000003", 99.2)]
    summary, = report_logic.score_summaries([one, two, [_trait_score("PGS000001", None)]], ["Zoe", "Adam", "Kim"])
    assert [(p["label"], p["low"], p["high"], p["count"]) for p in summary["people"]] == [
        ("Zoe", 87, 98, 3), ("Adam", 38, 99, 3), ("Kim", None, None, 0)]        # the page's order, no rank
    assert summary["count"] == 3 and summary["left_out"] == 0
    assert report_logic.score_summaries([one[:1], two[:1]], ["Zoe", "Adam"]) == []             # one score needs none


def test_a_summary_never_mixes_directions_or_counts_an_unchecked_score() -> None:
    rows = [_trait_score("PGS000001", 10.0), _trait_score("PGS000002", 20.0), _trait_score("PGS000003", 90.0, "A higher score means less of it"),
            _trait_score("PGS000004", 80.0, "A higher score means lower levels of it"), _trait_score("PGS000005", 55.0, "Not curated", curated=False)]
    more, less = report_logic.score_summaries([rows], ["You"])
    assert (more["fewer"], more["people"][0]["low"], more["people"][0]["high"], more["left_out"]) == (False, 10, 20, 1)
    assert (less["fewer"], less["people"][0]["low"], less["people"][0]["high"]) == (True, 80, 90)


def test_the_summary_opens_the_score_block_before_the_charts() -> None:
    template = report_logic.report_environment().get_template("module_pgs_scores.html.j2")
    each = [[_trait_score("PGS000001", 90.0), _trait_score("PGS000002", 80.0)], [_trait_score("PGS000001", 30.0), _trait_score("PGS000002", 95.0)]]
    summaries = report_logic.score_summaries(each, ["Zoe", "Adam"])
    html = template.render(pgs_mod={"module_name": "m", "pgs_scores": [], "pgs_compare": compare_report.compare_scores(each),
                                    "score_summaries": summaries, "people": [{"label": "Zoe"}, {"label": "Adam"}]})
    assert "30 to 95<" in html and "middle" not in html and html.index("score-summary") < html.index('class="score-chart"')


def test_the_summary_says_weak_scores_are_weak_and_agreement_is_no_certainty() -> None:
    """It read as a ranking by intelligence: a narrow range looked certain (cognitive_intelligence 3.0.2, 2026-12-25)."""
    template = report_logic.report_environment().get_template("module_pgs_scores.html.j2")
    def block(label: str) -> str:
        rows = [_trait_score(f"PGS00000{n}", 96.0 + n, scored={"percentile": 96.0 + n, "quality_label": label if n == 1 else "Low"}) for n in (1, 2)]
        page = template.render(pgs_mod={"module_name": "m", "pgs_scores": [], "pgs_compare": compare_report.compare_scores([rows, rows]),
                                        "score_summaries": report_logic.score_summaries([rows, rows], ["Zoe", "Adam"]),
                                        "people": [{"label": "Zoe"}, {"label": "Adam"}]})
        return page.split('class="score-summary"')[1].split('class="score-ranges"')[0]
    weak, strong = block("Moderate"), block("High")
    assert "weak evidence" in weak and "no certainty" in weak and "no ranking" in weak
    assert "weak evidence" not in strong and "1 of these 2 scores is rated High" in strong and "no certainty" in strong


def test_a_sample_without_results_is_refused_and_no_page_is_written(tmp_path) -> None:
    """Two of seven annotations crashed, and `compare-report` still wrote a page with nothing compared (2026-12-25)."""
    (tmp_path / "a" / "modules").mkdir(parents=True)
    (tmp_path / "a" / "modules" / "manifest.json").write_text("{}", encoding="utf-8")
    result = CliRunner().invoke(cli_app, ["compare-report", str(tmp_path / "a"), str(tmp_path / "b")])
    assert result.exit_code == 1 and "No annotation results in" in result.output
    assert not (tmp_path / "comparisons").exists()


# --- the distribution chart per trait (Anton, 2026-12-23: "proper prs charts like in old ui") -------------------

from just_dna_pipelines.annotation import score_chart
from just_dna_pipelines.annotation.hf_modules import ModuleInfo
from just_dna_pipelines.annotation.restoration import unread_sites_path


def _scored(pgs_id: str, score: Optional[float], **more) -> dict:
    return {"pgs_id": pgs_id, "score": score, "reference_panel_ancestry": "EUR", "trait_reported": "Grip", **more}


def test_scores_are_drawn_together_by_concept_then_mapped_trait_then_reported_trait() -> None:
    assert score_chart.chart_group({"concept_label": "Strength", "trait_efo": "grip", "trait_reported": "Left grip"}) == "Strength"
    assert score_chart.chart_group({"concept_label": "", "trait_efo": "grip", "trait_reported": "Left grip"}) == "grip"
    assert score_chart.chart_group({"trait_reported": "Left grip", "pgs_id": "PGS000001"}) == "Left grip"
    assert score_chart.panel_code({"reference_panel_ancestry": "European"}) == "EUR"       # a name or a code
    assert score_chart.panel_code({"ancestry": "eas"}) == "EAS" and score_chart.panel_code({}) == ""


def test_nothing_is_drawn_without_a_score_or_without_a_reference_curve() -> None:
    no_curves = pl.DataFrame({"pgs_id": ["PGS000009"], "superpopulation": ["EUR"]})
    assert score_chart.chart_spec({"Anton": [_scored("PGS000001", None)]}, no_curves) is None    # not scored
    assert score_chart.chart_spec({"Anton": [_scored("PGS000001", 1.2)]}, no_curves) is None     # no curve
    assert score_chart.chart_spec({}, no_curves) is None
    assert score_chart.score_charts({}) == {} and score_chart.score_charts({"Anton": []}) == {}


def test_a_real_score_is_drawn_as_one_picture_and_one_live_spec_with_every_person_in_them() -> None:
    """On this machine's reference distributions: two people's scores for one real score id come back as one SVG
    image and one spec, each naming both. Skipped where just-prs's distributions are not cached (nothing is
    downloaded for a test)."""
    if score_chart.vl_convert is None:
        pytest.skip("vl-convert is not installed")
    try:
        distributions = score_chart.reference_distributions()
    except Exception as exc:  # noqa: BLE001 - no cache on this machine
        pytest.skip(f"no reference distributions cached: {exc}")
    rows = distributions.filter(pl.col("superpopulation") == "EUR").head(2).rows(named=True)
    people = {name: [{"pgs_id": row["pgs_id"], "score": row["mean"] + shift * row["std"], "z_score": shift,
                      "percentile": pct, "reference_panel_ancestry": "EUR", "trait_reported": "A trait",
                      "quality_label": "Moderate"} for row in rows]
              for name, shift, pct in (("Anton", 1.0, 84.1), ("Livia", -1.0, 15.9))}
    charts = score_chart.score_charts(people)
    assert set(charts) == {row["pgs_id"] for row in rows}                 # one chart per score, never per trait
    for chart in charts.values():
        assert chart["trait"] == "A trait"
        svg = base64.b64decode(chart["image"].split("base64,")[1]).decode("utf-8")
        assert svg.lstrip().startswith("<svg") and "Anton" in svg and "Livia" in svg
        spec = json.loads(chart["spec"].replace("<\\/", "</"))
        assert spec["width"] == "container" and "</" not in chart["spec"]
        assert "Anton" in chart["spec"] and "Livia" in chart["spec"]
        assert '"text": {"field": "short_id"' not in json.dumps(spec)      # the caption names the score, not the line


def test_a_score_chart_s_axis_starts_at_zero_and_no_dot_hangs_below_it() -> None:
    """just-prs shifts the dots of a trait's scores at random by up to -0.02, so one at a tail lay under zero and the
    axis began at -0.05 (the paper's LDL picture, 2026-12-25)."""
    vl_convert = pytest.importorskip("vl_convert")
    points = [{"z": z, "density": d} for z, d in ((-3.0, -0.015), (0.0, 0.4), (2.9, -0.01))]
    spec = {"$schema": "https://vega.github.io/schema/vega-lite/v6.json", "data": {"values": points}, "layer": [
        {"mark": "line", "encoding": {"x": {"field": "z", "type": "quantitative"}, "y": {"field": "density", "type": "quantitative"}}},
        {"mark": "point", "encoding": {"x": {"field": "z", "type": "quantitative"}, "y": {"field": "density", "type": "quantitative"}}}]}
    # The axis' own labels (a dot's hidden description keeps its true value); vl-convert writes a minus as U+2212.
    labels = lambda: re.findall(r">(\u2212?0\.\d\d)</text>", vl_convert.vegalite_to_svg(spec))
    assert labels()[0] == "\u22120.05"
    score_chart.none_below_zero(spec)
    assert labels()[0] == "0.00"


def test_every_persons_label_has_its_own_row_and_leaves_the_axis_alone() -> None:
    """just-prs steps the labels down in density units: seven people drew an axis from 0.46 to -0.69."""
    label = lambda i, z: {"mark": {"type": "text", "align": "left", "dx": 5}, "data": {"values": [
        {"z_score": z, "density": 0.464 - 0.192 * i, "label": f"P{i}: 5th", "median_for": f"P{i}"}]},
        "encoding": {"x": {"field": "z_score"}, "y": {"field": "density", "type": "quantitative"}}}
    curve = {"mark": {"type": "line"}, "encoding": {"y": {"field": "density"}}, "data": {"values": [{"density": 0.4}]}}
    for people in (1, 2, 7, 30):
        spec = {"layer": [curve, {"layer": [label(i, 2.0 if i == 1 else -1.0) for i in range(people)]}]}
        score_chart.people_labels_in_rows(spec)
        score_chart.people_labels_in_rows(spec)                               # as the phone's picture does: no second edge
        drawn = spec["layer"][1]["layer"]
        assert len(drawn) == 2 * people and all(x["mark"].get("stroke") == "white" for x in drawn[:people])
        layers = drawn[people:]                                              # names last, over everyone's lines
        rows = [layer["encoding"]["y"]["value"] for layer in layers]
        assert rows == sorted(set(rows)) and rows[0] > 18 and rows[-1] < score_chart.CHART_HEIGHT
        assert spec["layer"][0]["encoding"]["y"] == {"field": "density"}     # the curve still sets the axis
        assert [layer["mark"]["align"] for layer in layers[:2]] == ["left", "right"][:people]


def test_a_live_spec_cannot_end_the_script_element_it_is_written_in() -> None:
    text = score_chart.live_spec({"width": 520, "title": "a </script><b>bold</b> trait"})
    assert "</" not in text
    assert json.loads(text)["title"] == "a </script><b>bold</b> trait" and json.loads(text)["width"] == "container"


def test_a_comparison_shows_one_block_per_score_its_chart_over_each_person_s_numbers(monkeypatch, tmp_path) -> None:
    same = {"m": ("1.0.0", "sha256:aa")}
    seen: list[dict] = []

    def fake_charts(per_person: dict) -> dict[str, dict]:
        seen.append(per_person)
        return {"PGS000018": {"trait": "grip strength", "image": "data:image/svg+xml;base64,AAAA",
                              "spec": '{"width":"container"}'}}

    monkeypatch.setattr(compare_report, "score_charts", fake_charts)
    builts = []
    for percentile in ("12th", ""):                               # Livia's is not assessed: never drawn
        module = _module([_row("rs1", ["A", "G"])])
        module["pgs_scores"] = [_score("PGS000018", "Grip", percentile, scored=_scored("PGS000018", 1.0)),
                                _score("PGS000019", "Grip", percentile, scored=_scored("PGS000019", 1.0))]
        builts.append(_built([module], same))
    feed = iter(builts)
    monkeypatch.setattr(report_logic, "build_report_context", lambda *args, **kw: next(feed))
    html = _page(compare_report.write_comparison([tmp_path / "a", tmp_path / "b"], ["Anton", "Livia"], tmp_path / "out"))
    assert [[r["pgs_id"] for r in rows] for rows in seen[0].values()] == [["PGS000018", "PGS000019"], []]
    assert list(seen[0]) == ["Anton", "Livia"]
    blocks = html.split('<figure class="score-chart"')[1:]
    assert [b.split('data-pgs-id="')[1].split('"')[0] for b in blocks] == ["PGS000018", "PGS000019"]
    drawn, bare = (b.split("</figure>")[0] for b in blocks)
    # The picture, then the spec the page draws live, then that score's own numbers.
    assert drawn.index('src="data:image/svg+xml;base64,AAAA"') < drawn.index('class="score-chart-spec">{"width":"container"}')
    assert drawn.index('class="score-chart-spec"') < drawn.index('class="ui prs-scores module-pgs compare-scores"')
    assert drawn.count('class="score-person" data-pgs-status=') == 2 and ">12th<" in drawn
    # A score with nothing to draw says so and keeps its numbers.
    assert "score-chart-spec" not in bare and "No chart" in bare and 'class="ui prs-scores module-pgs compare-scores"' in bare
    # The page says it asks for the chart library, since it draws a chart.
    assert "jsdelivr" in html.split("How to read this report")[-1] or "asks a public file server" in html


def test_an_install_without_the_chart_library_draws_nothing_and_still_imports(monkeypatch) -> None:
    """The container image has no vl-convert: every `pipelines` command failed on the import (2026-12-23)."""
    monkeypatch.setattr(score_chart, "vl_convert", None)
    assert score_chart.score_charts({"Anton": [_scored("PGS000001", 1.0)]}) == {}


# --- combined results side by side (Anton, 2026-12-23: "instead of Anton vs Livia ... I see anton only") ---------

def _pair_gene(status: str, phenotype: Optional[str], pair: tuple[str, str], responses: dict[str, str]) -> dict:
    return {"gene": "CYP2C19", "status": status, "phenotype": phenotype, "topic": "CYP2C19", "concise": "",
            "pair_lines": [{"haplotype_a": pair[0], "haplotype_b": pair[1]}] if status == "called" else [],
            "drug_rows": [{"drug": "clopidogrel", "clinical_context": context, "context_words": f"setting {context}",
                           "response": response, "recommendation_strength": "strong"}
                          for context, response in responses.items()]}


def test_gene_pairs_are_one_row_per_gene_then_per_medicine_and_setting() -> None:
    settings = {"ACS": "Lower active drug", "NVI": "Lower active drug, stroke setting"}
    anton = [{"module_name": "drugs", "display_name": "Genes and medicines · Anton", "anchor": "m-0", "person_slot": 0,
              "genes": [_pair_gene("ambiguous", None, ("", ""), settings)]}]
    livia = [{"module_name": "drugs", "display_name": "Genes and medicines · Livia", "anchor": "m-1", "person_slot": 1,
              "genes": [_pair_gene("called", "Poor Metabolizer", ("*2", "*2"), settings)]},
             {"module_name": "only_livia", "display_name": "Blood group · Livia", "anchor": "b-1", "person_slot": 1,
              "genes": [{"gene": "ABO", "status": "called", "phenotype": "Blood group O/O", "pair_lines": [
                  {"haplotype_a": "O", "haplotype_b": "O"}], "drug_rows": []}]}]
    table, blood = compare_report.compare_gene_pairs([anton, livia], ["Anton", "Livia"])
    assert table["title"] == "Genes and medicines"
    gene, acs, nvi = table["rows"]                                  # the setting stays in the row: two rows, not one
    assert [c["headline"] for c in gene["cells"]] == ["More than one result fits", "Poor Metabolizer"]
    assert [c["called"] for c in gene["cells"]] == [False, True] and gene["cells"][1]["pair"] == "*2/*2"
    assert [c["anchor"] for c in gene["cells"]] == ["phenotype-CYP2C19-0", "phenotype-CYP2C19-1"]
    assert (acs["medicine"], acs["setting"], nvi["setting"]) == ("Clopidogrel", "setting ACS", "setting NVI")
    assert [c["response"] for c in acs["cells"]] == ["", "Lower active drug"]      # no response for an undecided gene
    assert [c["response"] for c in nvi["cells"]] == ["", "Lower active drug, stroke setting"]
    # A medicine without a response shows the module's short line; one with neither text is left out.
    drug = {"clinical_context": "general", "context_words": "general", "recommendation_strength": "moderate"}
    more = [drug | {"drug": "omeprazole", "response": None, "answer": "Omeprazole cleared more slowly than usual"},
            drug | {"drug": "citalopram", "response": None, "answer": ""}]
    livia[0]["genes"][0]["drug_rows"] += more
    rows = compare_report.compare_gene_pairs([anton, livia], ["Anton", "Livia"])[0]["rows"]
    assert [r["medicine"] for r in rows] == ["", "Clopidogrel", "Clopidogrel", "Omeprazole"]
    assert rows[-1]["cells"][1]["response"] == "Omeprazole cleared more slowly than usual" and rows[-1]["cells"][0]["response"] == ""
    # A module one person did not run keeps an empty cell for them; a name holding its pair does not repeat it.
    assert blood["rows"][0]["cells"][0] is None and blood["rows"][0]["cells"][1]["pair"] == ""


def test_an_undecided_gene_s_cell_names_every_result_that_fits() -> None:
    """Only the first fitting result was shown, as if it were the answer (statin_response 0.3.3's review, 2026-12-25)."""
    gene = {"gene": "SLCO1B1", "status": "ambiguous", "phenotype": None, "concise": "Works at the usual rate", "drug_rows": [],
            "pair_lines": [{"haplotype_a": "*1", "haplotype_b": "*14", "phenotype": "Normal", "conclusion_concise": "Works at the usual rate"},
                           {"haplotype_a": "*4", "haplotype_b": "*37", "phenotype": "Indeterminate", "conclusion_concise": "Cannot be classed"}],
            "sites": [{"evidence": "called"}, {"evidence": "restored_hom_ref"}]}
    cell = compare_report._pair_cell(gene, "m-0")
    assert cell["fitting"] == ["Works at the usual rate", "Cannot be classed"] and cell["concise"] == "" and not cell["called"]
    assert (cell["assumed"], cell["positions"]) == (1, 2)
    # A pair's rows for medicines carry no plain line: the pair's own row still names it (statin_response 0.3.4).
    medicines = [{**x, "conclusion_concise": None} for x in gene["pair_lines"]]
    several = compare_report._pair_cell({**gene, "candidates": gene["pair_lines"] + medicines, "pair_lines": medicines}, "m-0")
    assert several["fitting"] == ["Works at the usual rate", "Cannot be classed"]
    # Two pairs with one result between them stay one line.
    one = compare_report._pair_cell({**gene, "pair_lines": gene["pair_lines"][:1] * 2}, "m-0")
    assert one["fitting"] == [] and one["concise"] == "Works at the usual rate"


def test_a_gene_result_s_cell_carries_its_plain_line_and_how_much_was_assumed() -> None:
    gene = {**_pair_gene("called", "Poor Metabolizer", ("*2", "*2"), {}), "plain": "Switched on much less",
            "concise": "Switched on much less.", "sites": [{"evidence": e} for e in ("called", "restored_hom_ref", "no_call")]}
    cell = compare_report._pair_cell(gene, "m-0")
    assert (cell["headline"], cell["term"], cell["concise"]) == ("Switched on much less", "Poor Metabolizer", "")
    assert (cell["assumed"], cell["unread"], cell["positions"]) == (1, 1, 3)


def test_a_setting_no_one_has_a_response_for_is_left_out() -> None:
    mods = [[{"module_name": "statins", "display_name": f"Statins · {n}", "anchor": f"s-{i}", "person_slot": i,
              "genes": [_pair_gene("called", "Normal Function", ("*1", "*1"), {"general": None})]}]
            for i, n in enumerate(["Anton", "Livia"])]
    table, = compare_report.compare_gene_pairs(mods, ["Anton", "Livia"])
    assert [r["kind"] for r in table["rows"]] == ["gene"]


# --- the first page's heat map (Anton, 2026-12-23: "an advanced heatmap ... instead of hard to read table") ------

def _heat_module(directional: bool) -> dict:
    a = [_row("rs1", ["A", "G"]), _row("rs2", ["A", "G"]), _row("rs3", ["C", "C"], restored=True)]
    a[0]["higher_risk"] = True
    b = [_row("rs1", ["G", "G"]), _row("rs2", ["A", "G"])]
    merged = compare_report.merge_module([_module(a), _module(b)], ["Anton", "Livia"])
    merged["summary"] = {**merged["summary"], "directional": directional}
    return merged


def test_a_heat_cell_counts_higher_risk_among_the_results_read_never_the_inferred() -> None:
    cells = compare_report.section_heat(_heat_module(True), 2)
    assert [(c["read"], c["risk"], c["share"]) for c in cells] == [(2, 1, 0.5), (2, 0, 0.0)]
    assert [c["colour"] for c in cells] == [compare_report.heat_colour(0.5, compare_report.RISK_SCALE)["colour"],
                                            compare_report.RISK_SCALE[0]]
    plain = compare_report.section_heat(_heat_module(False), 2)     # a trait module marks no risk: no count, no colour
    assert [(c["read"], c["risk"], c["colour"]) for c in plain] == [(2, None, None), (2, None, None)]
    empty = {"positions": [], "summary": {"directional": True}}
    # nothing read from a file is not "0 higher risk": no colour (Livia, 2026-12-24)
    assert [(c["read"], c["risk"], c["colour"]) for c in compare_report.section_heat(empty, 2)] == [(0, 0, None)] * 2


def test_two_people_differ_where_both_files_were_read_and_the_genotypes_are_not_the_same() -> None:
    matrix = compare_report.pairwise_differences([_heat_module(True)], 2)
    assert matrix[0][0] is None and matrix[1][1] is None and matrix[0][1] is matrix[1][0]
    # rs1 differs, rs2 is the same; rs3 is inferred for Anton and absent for Livia, so it is not counted.
    # one pair: no range to shade, so the scale's first colour
    assert matrix[0][1] == {"both": 2, "differ": 1, "share": 0.5, "tone": 0.0,
                            "colour": compare_report.DIFFERENCE_SCALE[0], "dark": False}
    assert compare_report.pairwise_differences([], 2)[0][1] == {"both": 0, "differ": 0, "share": 0.0, "tone": 0.0,
                                                                "colour": None, "dark": False}


def test_the_pair_map_is_shaded_from_the_least_to_the_most_different_pair() -> None:
    def person(genotypes: list[list[str]]) -> dict:
        return _module([_row(f"rs{i}", g) for i, g in enumerate(genotypes)])
    same, other = ["A", "A"], ["G", "G"]
    merged = compare_report.merge_module([person([same] * 4), person([same] * 3 + [other]), person([other] * 4)],
                                         ["Anton", "Livia", "Mia"])
    matrix = compare_report.pairwise_differences([merged], 3)
    assert [matrix[0][1]["share"], matrix[1][2]["share"], matrix[0][2]["share"]] == [0.25, 0.75, 1.0]
    assert [matrix[0][1]["tone"], matrix[0][2]["tone"]] == [0.0, 1.0] and 0 < matrix[1][2]["tone"] < 1


def test_the_overview_draws_both_heat_maps_on_many_colour_scales(monkeypatch, tmp_path) -> None:
    same = {"m": ("1.0.0", "sha256:aa"), "n": ("1.0.0", "sha256:bb")}   # two modules: one section has no overview
    rows = [_row("rs1", ["A", "G"])]
    rows[0]["higher_risk"] = True

    def person(first: list[dict]) -> dict:
        trait = _module([_row("rs9", ["T", "T"])], "n")
        trait["summary"]["directional"] = False
        return _built([_module(first), trait], same)

    builts = iter([person(rows), person([_row("rs1", ["G", "G"])]), person([_row("rs1", ["G", "G"])])])
    monkeypatch.setattr(report_logic, "build_report_context", lambda *args, **kw: next(builts))
    labels = ["Anton", "Livia", "Mia"]
    html = _page(compare_report.write_comparison([tmp_path / n for n in labels], labels, tmp_path / "out"))
    heat = html.split('<table class="heatmap keep-first">')[1].split("</table>")[0]
    assert heat.count('class="heat-cell') == 6 and heat.count("heat-plain") == 3       # the trait module is grey
    assert 'title="Anton: 1 results read from the file, 1 of them higher risk"' in heat
    pairs = html.split('<table class="heatmap heat-pairs keep-first">')[1].split("</table>")[0]      # three people: the matrix
    assert pairs.count('class="heat-self"') == 3 and "Livia and Mia: 0 of 2 positions read from both files differ" in pairs
    # each scale runs over several hues from its first stop to its last, and says which text colour reads on it
    for scale in (compare_report.RISK_SCALE, compare_report.DIFFERENCE_SCALE):
        assert compare_report.heat_colour(0, scale)["colour"] == scale[0]
        assert compare_report.heat_colour(1, scale)["colour"] == scale[-1]
        assert not compare_report.heat_colour(0, scale)["dark"] and compare_report.heat_colour(1, scale)["dark"]
        assert len(set(compare_report.heat_key(scale))) == 11
    assert f'style="background: {compare_report.RISK_SCALE[-1]}"' in heat          # Anton: 1 of 1 higher risk
    assert f'style="background: {compare_report.RISK_SCALE[0]}"' in heat           # Livia and Mia: 0 of 1
    assert "rgba(198, 40, 40" not in html and "numbers-fold" not in html


def test_at_a_glance_in_a_comparison_links_each_result_to_the_shared_row_and_names_who_else_has_it() -> None:
    """Livia and Anton, 2026-12-24: each variant in At a glance opens its own row and says who else has it; a drug
    leads to its row in the one drug table. The ids are the comparison's, never a person's own report's."""
    def person(rsids: list[str]) -> dict:
        rows = [_row(r, ["A", "G"]) for r in rsids]
        report_logic.set_row_anchors(rows, "m")
        return _module(rows)

    mods = [person(["rs1", "rs2"]), person(["rs1"]), person(["rs2"])]
    merged = compare_report.merge_module(mods, ["Anton", "Livia", "Mia"])
    by_rsid = {pos["lead"]["rsid"]: pos["row_target"] for pos in merged["positions"]}
    assert len(set(by_rsid.values())) == 2 and all(by_rsid.values())

    def entry(mod: dict, rsid: str) -> dict:
        v = next(v for v in mod["variants"] if v["rsid"] == rsid)
        return {"rsid": rsid, "gene": "G", "genotype_str": v["genotype_str"], "row": "their-own-report-id",
                "row_ref": ("m", v["row_anchor"])}

    summaries = [{"label": "Anton", "s": {"clinvar": [entry(mods[0], "rs1")], "strong": [entry(mods[0], "rs2")],
                                          "drugs": [{"drug": "Warfarin", "anchor": "module-pgx", "drug_anchor": "drug-pgx-3"}]}},
                 {"label": "Livia", "s": {"clinvar": [entry(mods[1], "rs1")]}},
                 {"label": "Mia", "s": {"clinvar": [entry(mods[2], "rs2")]}}]
    drugs = {"module_name": "pgx", "positions": [{"lead": {"trait_label": "Clopidogrel"}, "row_target": "row-pgx-c"},
                                                 {"lead": {"trait_label": "Warfarin"}, "row_target": "row-pgx-w"},
                                                 {"lead": {"trait_label": "Warfarin"}, "row_target": "row-pgx-w2"}]}
    # a module drawn as one table per category builds its positions again from the rows: each keeps its id
    again = compare_report.compare_positions(merged["variants"], 3, ["Anton", "Livia", "Mia"])
    assert {pos["lead"]["rsid"]: pos["row_target"] for pos in again} == by_rsid
    compare_report.link_glance_to_rows(summaries, [merged], [drugs])
    anton, livia, mia = (s["s"] for s in summaries)
    assert anton["clinvar"][0]["row"] == livia["clinvar"][0]["row"] == by_rsid["rs1"]
    assert anton["clinvar"][0]["also"] == [{"label": "Livia", "row": by_rsid["rs1"], "genotype_str": "A/G"}]
    assert livia["clinvar"][0]["also"][0]["label"] == "Anton"
    # the same variant under another kind of result is not "also": Mia's rs2 is a ClinVar entry, Anton's a top-tier one
    assert mia["clinvar"][0]["also"] == [] and anton["strong"][0]["also"] == []
    assert mia["clinvar"][0]["row"] == anton["strong"][0]["row"] == by_rsid["rs2"]
    # a drug opens its first row in the shared table; its single-report block id is dropped (no such block here)
    assert anton["drugs"][0]["drug_row"] == "row-pgx-w" and anton["drugs"][0]["drug_anchor"] is None


def test_a_section_of_a_comparison_counts_its_positions_not_every_persons_rows() -> None:
    """The module seat's reviewer, 2026-12-24: "40 variants" stood over 6 positions on the seven-person page, the
    rows of every person added up. One trait with two positions (one of them only Anton's), another with one."""
    def person(rsids: list[str]) -> dict:
        rows = [_row(r, ["A", "G"]) for r in rsids]
        for v in rows:
            v["category"] = "Schooling" if v["rsid"] in ("rs1", "rs2") else "Memory"
        mod = _module(rows)
        mod["groups"] = report_logic.group_by_category(rows)
        return mod

    merged = compare_report.merge_module([person(["rs1", "rs2", "rs3"]), person(["rs1", "rs3"]), person(["rs1", "rs3"])],
                                         ["Anton", "Livia", "Mia"])
    by_title = {g["title"]: g for g in merged["groups"]}
    assert (len(by_title["Schooling"]["positions"]), len(by_title["Schooling"]["variants"])) == (2, 4)
    html = report_logic.report_environment().get_template("longevity_report.html.j2").render(
        **{**_built([merged], {})["context"], "preview_row_limit": 10})
    heads = dict(re.findall(r'<h3 class="module-group" id="[^"]*">([^·<]+) · (\d+ positions?)</h3>', html))
    assert {k.strip(): v for k, v in heads.items()} == {"Schooling": "2 positions", "Memory": "1 position"}


def _sample_folder(path: Path, *, depth: float = 29.0, dropped: int = 300, total: int = 1000, facet: dict | None = None,
                   scope: str = "wgs") -> Path:
    path.mkdir()
    (path / compare_report.SAMPLE_QC_NAME).write_text(json.dumps({"qc": {
        "depth": {"median": depth, "p10": depth - 10, "p90": depth + 12}, "records_in_vcf": total,
        "records_dropped": dropped, "callset_scope": scope, "callset_scope_reason": "clustered calls"}}), encoding="utf-8")
    if facet is not None:
        (path / compare_report.VCF_FACET_NAME).write_text(json.dumps(facet), encoding="utf-8")
    return path


_WGS_FACET = {"assembly_label": "GRCh38", "absence_means": "weak_reference", "caller": "DeepVariant", "caller_version": "1.1.0"}


def test_a_persons_file_is_described_from_the_records_beside_it(tmp_path: Path) -> None:
    """Anton through the lead, 2026-12-24: sample facts in each person's column head, a warning sign where needed."""
    fine = compare_report.sample_facts(_sample_folder(tmp_path / "fine", facet=_WGS_FACET))
    assert fine["short"] == "typical depth 29 · 30% of records set aside" and fine["warn"] == []
    assert any("DeepVariant 1.1.0" in line for line in fine["lines"]) and any("300 of 1,000" in line for line in fine["lines"])
    low = compare_report.sample_facts(_sample_folder(tmp_path / "low", depth=compare_report.LOW_TYPICAL_DEPTH - 1, facet=_WGS_FACET))
    at = compare_report.sample_facts(_sample_folder(tmp_path / "at", depth=compare_report.LOW_TYPICAL_DEPTH, facet=_WGS_FACET))
    assert len(low["warn"]) == 1 and "low typical depth" in low["warn"][0] and at["warn"] == []
    lifted = compare_report.sample_facts(_sample_folder(tmp_path / "lifted", facet={**_WGS_FACET, "absence_means": "unknown", "lifted_from": "GRCh37"}))
    assert "lifted from GRCh37" in lifted["short"] and "no inferred results" in lifted["short"]
    assert [w.split(":")[0] for w in lifted["warn"]] == ["lifted from GRCh37 to GRCh38", "inferred results are switched off"]
    blocks = compare_report.sample_facts(_sample_folder(tmp_path / "gvcf", facet={**_WGS_FACET, "absence_means": "blocks"}))
    assert "no inferred results" in blocks["short"] and "lifted" not in blocks["short"]
    panel = compare_report.sample_facts(_sample_folder(tmp_path / "panel", facet=_WGS_FACET, scope="targeted"))
    assert "not a whole genome (clustered calls)" in panel["warn"][0]


@pytest.mark.parametrize(("callset_type", "kind"), [("wes", "an exome"), ("panel", "a gene panel or a region"),
                                                     ("imputed", "an imputed file"), ("wgs", None), (None, None)])
def test_a_file_that_is_not_a_whole_genome_is_named_first_in_its_column_head(tmp_path: Path, callset_type, kind) -> None:
    """Nine public exomes were compared with nothing in a column head saying they were exomes (docs/EXOMES.md)."""
    facet = {"assembly_label": "GRCh38", "absence_means": "unknown" if kind else "weak_reference",
             "callset_type": callset_type}
    facts = compare_report.sample_facts(_sample_folder(tmp_path / "s", facet=facet, scope="targeted" if kind else "wgs"))
    if kind is None:
        assert facts["short"] == "typical depth 29 · 30% of records set aside"
        assert not any(line.startswith("The file is") for line in facts["lines"])
    else:
        assert facts["short"] == f"{kind} · typical depth 29 · 30% of records set aside · no inferred results"
        holds = "many of its genotypes may have been calculated" if callset_type == "imputed" else "it holds results only where it was sequenced"
        assert facts["lines"][0].startswith(f"The file is {kind}: {holds}") and facts["imputed"] is (callset_type == "imputed")


def test_a_file_with_no_quality_record_states_no_depth_and_never_a_guess(tmp_path: Path) -> None:
    folder = tmp_path / "bare"
    folder.mkdir()
    (folder / compare_report.VCF_FACET_NAME).write_text(json.dumps(_WGS_FACET), encoding="utf-8")
    facts = compare_report.sample_facts(folder)
    assert facts["short"] == "" and facts["warn"] == [] and facts["lines"] == ["Variant caller: DeepVariant 1.1.0"]


def test_a_modules_difference_count_agrees_with_the_pairs_table_and_no_shared_reading_is_unknown() -> None:
    """The module seat's reviewer, 2026-12-24: "They differ at 0 of 9" stood over a pairs table of 50 % and 100 %,
    and a pair with nothing read from both printed "0% 0 of 0". One way of counting, and unknown where there is none."""
    def person(genotypes: dict[str, tuple[list[str], bool]]) -> dict:
        return _module([_row(rsid, gt, restored) for rsid, (gt, restored) in genotypes.items()])

    # rs1: all three read, Mia differs. rs2: Anton and Livia read and differ, Mia inferred. rs3: only Anton read.
    mods = [person({"rs1": (["A", "G"], False), "rs2": (["A", "A"], False), "rs3": (["C", "T"], False)}),
            person({"rs1": (["A", "G"], False), "rs2": (["A", "G"], False), "rs3": (["C", "C"], True)}),
            person({"rs1": (["G", "G"], False), "rs2": (["A", "A"], True)})]
    merged = compare_report.merge_module(mods, ["Anton", "Livia", "Mia"])
    row = compare_report.read_differences(merged, 3)
    assert row == {"differ": 2, "comparable": 2}
    pairs = compare_report.pairwise_differences([merged], 3)
    assert (pairs[0][1]["differ"], pairs[0][1]["both"]) == (1, 2) and (pairs[0][2]["differ"], pairs[0][2]["both"]) == (1, 1)
    # the module row never counts fewer differing positions than its most different pair
    assert row["differ"] >= max(c["differ"] for r in pairs for c in r if c)
    alone = compare_report.merge_module([person({"rs1": (["A", "G"], False)}), person({"rs1": (["A", "A"], True)})], ["Anton", "Livia"])
    assert compare_report.read_differences(alone, 2) == {"differ": 0, "comparable": 0}
    none = compare_report.pairwise_differences([alone], 2)[0][1]
    assert none["both"] == 0 and none["colour"] is None


@pytest.fixture
def installed_trio(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    """A simulated father, mother, their child and a stranger as samples of user `fam` in an installation of
    its own, so their family labels can be saved as the sample details save them."""
    for name, folder in (("JUST_DNA_PIPELINES_OUTPUT_DIR", "output"), ("JUST_DNA_PIPELINES_INTERIM_DIR", "interim"),
                         ("JUST_DNA_PIPELINES_INPUT_DIR", "input"), ("DAGSTER_HOME", "dagster"),
                         ("JUST_DNA_PIPELINES_CACHE_DIR", "cache")):   # its own cache: no hard-region mask in it
        (tmp_path / folder).mkdir()
        monkeypatch.setenv(name, str(tmp_path / folder))
    monkeypatch.setattr(restoration, "MIN_WGS_SITES", 5_000)           # whole genomes at the simulation's scale
    rng = np.random.default_rng(11)
    genome = make_genome(rng, 20_000)
    people = {name: founder(rng, genome) for name in ("dad", "mum", "stranger")}
    people["kid"] = child(rng, genome, people["dad"], people["mum"])
    return {name: write_sample(tmp_path / "output" / "fam" / name, genome, person) for name, person in people.items()}


def _estimated(dirs: list[Path]) -> None:
    """The pairs estimated and stored, as a cohort's Relatedness run or `pipelines kinship pairs` leaves them."""
    kinship.cohort_kinship(dirs, mask=NO_HARD_REGIONS)


def _trio_page(monkeypatch, tmp_path: Path, dirs: list[Path]) -> str:
    same = {"m": ("1.0.0", "sha256:aa"), "n": ("1.0.0", "sha256:bb")}   # two modules: one section has no overview
    builts = iter([_built([_module([_row("rs1", ["A", "G"])]), _module([_row("rs9", ["T", "T"])], "n")], same)
                   for _ in dirs])
    monkeypatch.setattr(report_logic, "build_report_context", lambda *args, **kw: next(builts))
    return _page(compare_report.write_comparison(dirs, ["Dad", "Mum", "Kid"], tmp_path / "out"))


def test_the_overview_says_how_the_people_are_related_by_their_dna(monkeypatch, tmp_path, installed_trio) -> None:
    dirs = [installed_trio[n] for n in ("dad", "mum", "kid")]
    assert compare_report.relatedness(dirs, ["Dad", "Mum", "Kid"]) is None      # nothing stored, nothing labelled
    _estimated(dirs)
    shown = compare_report.relatedness(dirs, ["Dad", "Mum", "Kid"])
    assert [(p["a"], p["b"], p["estimated_relation"], p["agreement"]) for p in shown["pairs"]] == [
        ("Dad", "Mum", "unrelated", "no_label"), ("Dad", "Kid", "parent_child", "no_label"),
        ("Mum", "Kid", "parent_child", "no_label")]
    assert shown["labelled"] is False and shown["disagreements"] == []
    html = _trio_page(monkeypatch, tmp_path, dirs)
    assert "How the people are related, by their DNA" in html and "It is not a paternity test, and people of different ancestry read lower" in html
    table = html[html.index('id="relatedness"'):html.index("</table>", html.index('id="relatedness"'))]
    assert table.count("<tr") == 1 + 3                               # a head row and one row per pair
    assert "<td>Dad and Kid</td>" in table and table.count("<td>parent and child</td>") == 2
    assert "Labels say" not in table and "relatedness-warning" not in html.split("<body", 1)[1]
    # People with no prepared file show no relatedness at all, never a table of dashes.
    assert compare_report.relatedness([tmp_path / "x", tmp_path / "y"], ["X", "Y"]) is None


def test_a_report_never_estimates_relatedness_and_never_fails_for_it(monkeypatch, tmp_path, installed_trio) -> None:
    """The review: the report estimated missing pairs itself (about ten seconds a genome) and failed with a stored
    pair it could not read. It reads what is stored; anything else is a pair not estimated, or no table."""
    dirs = [installed_trio[n] for n in ("dad", "mum", "kid")]
    _estimated(dirs[:2])                                             # Dad and Mum only

    def never(*args: object, **kwargs: object) -> None:
        raise AssertionError("the report read a genome for relatedness")

    monkeypatch.setattr(kinship, "prepare_sample", never)
    monkeypatch.setattr(kinship, "cohort_kinship", never)
    html = _trio_page(monkeypatch, tmp_path, dirs)
    table = html[html.index('id="relatedness"'):html.index("</table>", html.index('id="relatedness"'))]
    assert table.count("<em>not estimated yet</em>") == 2 and table.count("<td>unrelated</td>") == 1
    # A stored pair cut short is one more pair not estimated.
    stored = kinship.pair_cache_path(dirs[0], dirs[1])
    stored.write_text(stored.read_text(encoding="utf-8")[:30], encoding="utf-8")
    assert compare_report.relatedness(dirs, ["Dad", "Mum", "Kid"]) is None

    # Whatever else goes wrong in it, the comparison is still written, without the table.
    def broken(*args: object, **kwargs: object) -> None:
        raise RuntimeError("the labels could not be read")

    monkeypatch.setattr(compare_report, "relatedness", broken)
    (tmp_path / "again").mkdir()
    page = _trio_page(monkeypatch, tmp_path / "again", dirs)
    assert "Who is compared" in page and 'id="relatedness"' not in page


def test_labels_that_the_dna_contradicts_are_a_warning_at_the_top_of_the_overview(monkeypatch, tmp_path,
                                                                                  installed_trio) -> None:
    """The three samples are labelled a trio; the file under the child's name is the stranger's."""
    for sample, labels in (("dad", {"family_id": "F", "family_role": "father"}),
                           ("mum", {"family_id": "F", "family_role": "mother"}),
                           ("stranger", {"family_id": "F", "family_role": "child", "father": "fam/dad",
                                         "mother": "fam/mum"})):
        sample_details.write_details(f"fam/{sample}", sample_details.SampleDetailsChange(**labels))
    dirs = [installed_trio[n] for n in ("dad", "mum", "stranger")]
    _estimated(dirs)
    shown = compare_report.relatedness(dirs, ["Dad", "Mum", "Kid"])
    assert shown["labelled"] is True
    assert [(p["expected_relation"], p["estimated_relation"], p["agreement"]) for p in shown["pairs"]] == [
        ("unrelated", "unrelated", "agrees"), ("parent_child", "unrelated", "disagrees"),
        ("parent_child", "unrelated", "disagrees")]
    assert shown["disagreements"] == ["Dad and Kid: labelled parent and child, DNA says unrelated",
                                      "Mum and Kid: labelled parent and child, DNA says unrelated"]
    html = _trio_page(monkeypatch, tmp_path, dirs)
    body = html.split("<body", 1)[1]
    warning = body.index('id="relatedness-warning"')
    assert warning < body.index('id="comparison-overview"')          # said before anything is compared
    assert "The family labels and the DNA disagree." in body
    assert body.count("<li>Dad and Kid: labelled parent and child, DNA says unrelated</li>") == 1
    table = body[body.index('id="relatedness"'):body.index("</table>", body.index('id="relatedness"'))]
    assert "<th>Labels say</th>" in table and table.count('class="relatedness-disagrees"') == 2
    assert table.count("disagrees with the DNA") == 2

    # The child's own file under that name: the same labels, and nothing to warn of.
    kid_labels = sample_details.read_details("fam/stranger").family()
    sample_details.write_details("fam/kid", sample_details.SampleDetailsChange(**kid_labels.model_dump()))
    _estimated([installed_trio[n] for n in ("dad", "mum", "kid")])
    honest = compare_report.relatedness([installed_trio[n] for n in ("dad", "mum", "kid")], ["Dad", "Mum", "Kid"])
    assert [p["agreement"] for p in honest["pairs"]] == ["agrees", "agrees", "agrees"] and honest["disagreements"] == []


def test_a_shared_drug_table_keeps_its_id_so_drug_links_are_not_dead() -> None:
    ctx = {"pgx_modules": [{"module_name": "pgx"}, {"module_name": "own"}], "phenotype_modules": []}
    assert compare_report._person_renames(ctx, 2) == {"module-pgx": "module-pgx-2", "module-own": "module-own-2"}
    assert compare_report._person_renames(ctx, 2, frozenset({"pgx"})) == {"module-own": "module-own-2"}


def _lead_module(folder: Path, more: tuple = ()) -> ModuleInfo:
    """A module on disk with four positions in two traits, as `module_places` reads it."""
    folder.mkdir()
    rows = [("rs1", 100, "Naps", "tier:B", "GA"), ("rs2", 200, "Naps", "tier:A", "GB"),
            ("rs3", 300, "Naps", "tier:S", "GC"), ("rs4", 400, "Snoring", "tier:C", "GD"), *more]
    pl.DataFrame([{"rsid": r, "chrom": "1", "start": s, "ref": "A", "genotype": g, "flags": [t]}
                  for r, s, _, t, _ in rows for g in (["A", "A"], ["A", "G"])]).write_parquet(folder / "weights.parquet")
    pl.DataFrame([{"rsid": r, "gene": gene, "category": c, "phenotype": "p", "conclusion": "c"}
                  for r, _, c, _, gene in rows]).write_parquet(folder / "annotations.parquet")
    return ModuleInfo(name="m", repo_id="local", path=str(folder), weights_url=str(folder / "weights.parquet"),
                      annotations_url=str(folder / "annotations.parquet"))


def test_a_position_no_one_has_a_row_at_is_listed_with_why_for_each_person(monkeypatch, tmp_path) -> None:
    """The lead, 2026-12-25: Bones' rs4988321, rs2696531 and rs12260159 stood nowhere on the seven-person page, and a
    reviewer took them for dropped. A trait with no result at all keeps its heading and its place in the index."""
    info = _lead_module(tmp_path / "module")
    labels = ["Anton", "Livia", "Mia"]

    def person(rows: list[dict]) -> dict:
        return {**_built([_module(rows)], {"m": ("1.0.0", "sha256:aa")}), "module_infos": {"m": info}}

    row = {**_row("rs1", ["A", "G"]), "chrom": "1", "start": 100, "category": "Naps"}
    builts = iter([person([row]), person([dict(row)]), person([dict(row)])])
    monkeypatch.setattr(report_logic, "build_report_context", lambda *args, **kw: next(builts))
    # rs3 was read by Mia's run (its row stands elsewhere), so it is not claimed as unread by everyone.
    unread = {"Anton": {200: "hard_region", 300: "hard_region", 400: "no_nearby_call"},
              "Livia": {200: "hard_region", 300: "hard_region", 400: "no_nearby_call"},
              "Mia": {200: "quality_filtered", 400: "no_nearby_call"}}
    for label, sites in unread.items():
        path = unread_sites_path(tmp_path / label / "modules", "m")
        path.parent.mkdir(parents=True)
        pl.DataFrame([{"chrom": "1", "start": s, "reason": r} for s, r in sites.items()]).write_parquet(path)
    page = compare_report.write_comparison([tmp_path / n for n in labels], labels, tmp_path / "out")
    html = _page(page)
    folds = re.findall(r'<details class="appendix unread-by-all" data-count="(\d+)">(.*?)</details>', html, re.S)
    assert [n for n, _ in folds] == ["1", "1"]
    naps, snoring = folds[0][1], folds[1][1]
    assert "rs2" in naps and "GB" in naps and "rs3" not in html and "rs4" in snoring
    hard = report_logic.coverage_reason_text("hard_region", person=True)
    assert f"<strong>Anton, Livia</strong>: {hard}." in naps and "<strong>Mia</strong>: their DNA was read here" in naps
    assert "<strong>Everyone</strong>" in snoring and "your" not in naps + snoring
    assert "Naps · 2 positions, 1 with no result for anyone</h3>" in html
    assert "Snoring · 1 position, 1 with no result for anyone</h3>" in html
    recorded = json.loads(page.with_suffix(".manifest.json").read_text())["unread_by_everyone"]["m"]
    assert recorded["count"] == 2 and [p["rsid"] for p in recorded["listed"]] == ["rs2", "rs4"]   # tier A, then C


def test_the_trait_index_folds_the_traits_that_gave_nobody_a_result(monkeypatch, tmp_path) -> None:
    """45 dog traits in one running line were a wall of links, 20 of them without a result for any dog (2026-12-30)."""
    info = _lead_module(tmp_path / "module", (("rs5", 500, "Dreams", "tier:C", "GE"),))
    rows = [{**_row(r, ["A", "G"]), "chrom": "1", "start": s, "category": c} for r, s, c in (("rs1", 100, "Naps"), ("rs5", 500, "Dreams"))]
    monkeypatch.setattr(report_logic, "build_report_context", lambda *args, **kw: {
        **_built([_module([dict(r) for r in rows])], {"m": ("1.0.0", "sha256:aa")}), "module_infos": {"m": info}})
    html = _page(compare_report.write_comparison([tmp_path / "A", tmp_path / "B"], ["Anton", "Livia"], tmp_path / "out"))
    index = re.search(r'<nav class="trait-index".*?</nav>', html, re.S)[0]
    shown, fold = index.split("<details>")
    assert "1 trait with no result for anyone" in fold and re.findall(r'href="#module-m-([a-z]+)"', fold) == ["snoring"]
    assert sorted(re.findall(r'href="#module-m-([a-z]+)"', shown)) == ["dreams", "naps"]


def test_a_run_without_the_unread_record_says_so_and_a_long_list_is_cut_to_the_strongest(monkeypatch) -> None:
    places = [{"chrom": "1", "start": n, "rsid": f"rs{n}", "gene": "", "tier": "C" if n else "S", "category": ""}
              for n in range(5)]
    mods = [_module([]), _module([])]
    found = compare_report.unread_for_everyone(mods, ["Anton", "Livia"], [None, {("1", n): "hard_region" for n in range(5)}], places)
    assert len(found) == 5 and found[0]["tier"] == "S"
    assert {"people": ["Anton"], "text": "not recorded why"} in found[0]["why"]
    monkeypatch.setattr(compare_report, "UNREAD_LISTED", 2)
    monkeypatch.setattr(report_logic, "module_places", lambda name, info: [dict(p) for p in places])
    merged = compare_report.merge_module(mods, ["Anton", "Livia"])
    assert merged["unread_count"] == 5 and [p["tier"] for p in merged["unread"]] == ["S", "C"]


def test_a_chart_label_rounds_as_the_table_does_and_its_titles_are_plain_words() -> None:
    from just_dna_pipelines.annotation import score_chart

    spec = {"layer": [{"encoding": {"x": {"title": "Z-Score (each model independently normalized)"}},
                       "data": {"values": [{"median_for": "Livia", "label": "Livia: 94th"},
                                           {"median_for": "Anton", "label": "Anton: 2nd"}, {"label": "50th"}]}}]}
    score_chart._plain_titles(spec)
    score_chart._same_rounding(spec, {"Livia": 94.6, "Anton": None})
    layer = spec["layer"][0]
    assert "average" in layer["encoding"]["x"]["title"] and "Z-Score" not in layer["encoding"]["x"]["title"]
    assert [v["label"] for v in layer["data"]["values"]] == ["Livia: 95th", "Anton: 2nd", "50th"]
    assert [score_chart._ordinal(n) for n in (1, 2.4, 3, 11, 12.6, 21, 92)] == ["1st", "2nd", "3rd", "11th", "13th", "21st", "92nd"]


def test_a_comparison_explains_its_evidence_letters_once_above_the_tables(monkeypatch, tmp_path) -> None:
    """The key stood two folds deep, once per person (thrombophilia 3.0.7's review, 2026-12-25)."""
    same = {"m": ("1.0.0", "sha256:aa")}
    people = [_module([{**_row("rs1", g), "tier": "A"}]) for g in (["A", "G"], ["G", "G"])]
    builts = iter([_built([m], same) for m in people])
    monkeypatch.setattr(report_logic, "build_report_context", lambda *args, **kw: next(builts))
    html = _page(compare_report.write_comparison([tmp_path / "a", tmp_path / "b"], ["Anton", "Livia"], tmp_path / "out"))
    assert html.count("Tier is the module's own evidence grade") == 1
    fold = html.index("<summary>What the evidence letters mean</summary>")
    assert fold < html.index("Tier is the module's own evidence grade") < html.index('class="tier-badge')
    assert html.rindex('data-person="Livia"', 0, fold) < fold and "person-col" not in html[fold:fold + 600]


def _gene_row(rsid: str, gene: str, genotype: list[str], start: int, **extra) -> dict:
    return {**_row(rsid, genotype), "gene": gene, "chrom": "1", "start": start, **extra}


def test_a_gene_two_modules_read_is_gathered_once_with_every_line_of_both(monkeypatch, tmp_path) -> None:
    """Livia, 2026-12-24, opened the tab of genes read from several positions and expected what every module says of a
    gene. The lines are the modules' own rows: set equality with the rows they come from, no gene of one module only."""
    def person(alleles, only_b=True):
        a = _module([_gene_row("rs1", "APOE", alleles, 100), _gene_row("rs2", "APOE", ["C", "C"], 50),
                     _gene_row("rs3", "ALONE", ["C", "C"], 900), _gene_row("rs9", "", ["C", "C"], 901)], "a")
        b = _module([_gene_row("rs1", "APOE", alleles, 100)]
                    + ([_gene_row("rs5", "APOE", ["T", "T"], 200)] if only_b else [_gene_row("rs6", "ELSE", ["T", "T"], 300)]), "b")
        return _built([a, b], {"a": ("1.0.0", "sha256:aa"), "b": ("1.0.0", "sha256:bb")})
    builts = iter([person(["A", "G"]), person(["G", "G"], only_b=False)])
    monkeypatch.setattr(report_logic, "build_report_context", lambda *args, **kw: next(builts))
    path = compare_report.write_comparison([tmp_path / "a", tmp_path / "b"], ["Anton", "Livia"], tmp_path / "out")
    html, manifest = _page(path), json.loads(path.with_suffix(".manifest.json").read_text())
    [gene] = manifest["by_gene"]
    assert (gene["gene"], gene["modules"]) == ("APOE", ["a", "b"])
    assert sorted(gene["rows"]) == sorted(r["row_target"] for r in manifest["rows"]
                                          if next(p for p in r["people"].values() if p)["gene"] == "APOE")
    section = html.split('id="by-gene"')[1].split("</section>")[0]
    assert 'data-tab-label="By gene"' in section and "ALONE" not in section and "ELSE" not in section
    assert 'class="module-icon"' in section.split("</h2>")[0]           # an icon like every other tab's
    assert "<strong>2</strong>: A · B" in section                      # a module's own name may hold commas
    # Every line leads to a row that is on the page, once.
    assert re.findall(r"revealRow\(event, '([^']+)'\)", section) and all(
        html.count(f'id="{t}"') == 1 for t in re.findall(r"revealRow\(event, '([^']+)'\)", section))
    lines = section.split("<tbody>")[1].split("</tbody>")[0].split("<tr>")[1:]
    # By position; the one position both modules read says so on both lines and the others do not.
    assert [re.search(r">(rs\d)</a>", x).group(1) for x in lines] == ["rs2", "rs1", "rs1", "rs5"]
    assert ["the same position in 2 modules" in x for x in lines] == [False, True, True, False]
    assert "<strong>A/G</strong>" in lines[1] and "<strong>G/G</strong>" in lines[1]
    assert "no result" in lines[3]                                     # Livia has no row at rs5: said, not left blank


def test_a_gene_pair_without_a_genotype_opens_on_its_result_not_on_an_empty_line() -> None:
    line = {"kind": "pair", "module": "Longevity", "trait": "", "row": None, "shared": 0, "tier": "", "rsid": "", "site": None,
            "cells": [{"genotype": "", "finding": "APOE e2/e4", "anchor": "phenotype-APOE-0"},
                      {"genotype": "*1/*2", "finding": "Slower", "anchor": "phenotype-APOE-1"}]}
    source = "{% from 'longevity_report.html.j2' import module_icon_svg, table_controls with context %}{% include 'by_gene_section.html.j2' %}"
    gene = {"gene": "APOE", "modules": {"a": "A", "b": "B"}, "module_titles": ["A", "B"], "positions": 0, "lines": [line]}
    html = report_logic.report_environment().from_string(source).render(
        by_gene=[gene], comparison_labels=["Anton", "Livia"], preview_row_limit=10, section_icons={})
    assert re.search(r'<td><a href="#phenotype-APOE-0">APOE e2/e4</a>', html)
    assert re.search(r"<strong>\*1/\*2</strong><br><a", html)


def test_a_comparison_of_one_module_has_no_by_gene_tab(monkeypatch, tmp_path) -> None:
    path = _two_person_page(monkeypatch, tmp_path)
    assert 'id="by-gene"' not in _page(path)
    assert json.loads(path.with_suffix(".manifest.json").read_text())["by_gene"] == []


def test_a_gene_pair_is_one_module_s_line_beside_another_module_s_position() -> None:
    pair = {"module_name": "drugs", "title": "Drugs", "rows": [
        {"gene": "CYP2C9", "kind": "gene", "cells": [{"pair": "*1/*2", "headline": "Slower", "anchor": "phenotype-CYP2C9-0"}, None]},
        {"gene": "CYP2C9", "kind": "medicine", "medicine": "Warfarin", "cells": [None, None]}]}
    lead = {**_gene_row("rs1", "CYP2C9", ["C", "T"], 5), "tier": "A", "trait_label": "Clots"}
    module = {"module_name": "clots", "display_name": "Clots", "groups": None, "positions": [
        {"lead": lead, "cells": [lead, None], "filled": {1: {"genotype_str": "C/C", "restored": True}}, "row_target": "row-1"}]}
    [gene] = compare_report.genes_across_modules([module], [pair], 2)
    assert [(x["kind"], x["module"]) for x in gene["lines"]] == [("pair", "Drugs"), ("position", "Clots")]
    assert gene["lines"][0]["cells"][1] is None and gene["lines"][0]["cells"][0]["finding"] == "Slower"
    assert gene["lines"][1]["cells"][1] == {"genotype": "C/C", "finding": "", "restored": True, "no_entry": True}
    assert gene["lines"][1]["trait"] == ""                             # the module's own name is not said twice
    assert compare_report.genes_across_modules([module], [], 2) == []  # one module alone is no synthesis


# --- another change at a tested place is named as that --------------------------------------------------------------

def _deletion_module(tmp_path: Path) -> ModuleInfo:
    """Bones 0.1.11 at 12:108758324: a letter removed, AT>A, with all three pairs written."""
    lead = tmp_path / "weights.parquet"
    pl.DataFrame({"chrom": ["chr12"] * 3 + ["7"] * 2, "start": [100] * 3 + [200] * 2, "ref": ["AT"] * 3 + ["T"] * 2,
                  "genotype": [["A", "A"], ["A", "AT"], ["AT", "AT"], ["G", "T"], ["G", "G"]]},
                 schema_overrides={"start": pl.UInt32}).write_parquet(lead)
    return ModuleInfo(name="m", repo_id="local", path=str(tmp_path), lead_url=str(lead))


@pytest.mark.parametrize(("site", "ref", "fill", "file", "module"), [
    (("12", 100), "AT", SiteGenotype("called", "A/AT", other_ref="A"), "one letter added (A to AT)", "one letter removed (AT to A)"),
    (("7", 200), "T", SiteGenotype("called", "C/T"), "T changed to C", "T changed to G"),
    (("7", 200), "T", SiteGenotype("called", "C/G"), "T changed to C", "T changed to G"),  # one of two is tested
    # The tested change in a pair the module has no row for, written over longer letters, and the usual version.
    (("12", 100), "AT", SiteGenotype("called", "AT/ATT", other_ref="ATT"), None, None),
    (("7", 200), "T", SiteGenotype("called", "T/T"), None, None),
    (("7", 200), "T", SiteGenotype("inferred", "T/T"), None, None),
])
def test_another_change_at_a_tested_place_is_named_beside_the_tested_one(tmp_path, site, ref, fill, file, module) -> None:
    """A letter added was shown as "A/AT, no result in the module" where the module lists A/AT for a letter removed
    (the model reviewer, 2027-01-02)."""
    anton = _module([_placed("rs1", [ref, ref], *site, ref)])
    pos = compare_report.merge_module([anton, _module([])], ["Anton", "Livia"], None, [{}, {site: fill}],
                                      _deletion_module(tmp_path))["positions"][0]
    named = pos["filled"][1].get("other_change")
    assert (named and (named["file"], named["module"])) == (file and (file, module))


def test_the_page_says_which_change_the_file_shows_and_which_the_module_tests(monkeypatch, tmp_path) -> None:
    def page(fill: SiteGenotype, folder: str) -> str:
        info = _deletion_module(tmp_path)
        builts = iter([{**_built([_module(rows)], {"m": ("1.0.0", "sha256:aa")}), "module_infos": {"m": info}}
                       for rows in ([_placed("rs1", ["AT", "AT"], "12", 100, "AT")], [])])
        fills = iter([{}, {("12", 100): fill}])
        monkeypatch.setattr(report_logic, "build_report_context", lambda *args, **kw: next(builts))
        monkeypatch.setattr(compare_report, "site_genotypes", lambda *args, **kw: next(fills))
        return _page(compare_report.write_comparison([tmp_path / "a", tmp_path / "b"], ["Anton", "Livia"], tmp_path / folder))

    html = page(SiteGenotype("called", "A/AT", other_ref="A"), "added")
    assert "Another change here: one letter added (A to AT). The module tests one letter removed (AT to A)." in html
    assert "The module tests a different change, one letter removed (AT to A), so it gives no result." in html
    assert "no result in the module" not in html
    # The change the module does test keeps the plain words.
    assert "no result in the module" in page(SiteGenotype("called", "AT/ATT", other_ref="ATT"), "same")
