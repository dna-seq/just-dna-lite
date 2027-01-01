"""Prediction models on a page for several people (`compare_report.compare_models`, `model_compare.html.j2`).

A page of seven people showed the first person's prediction alone, as "you", and check-report passed it (the lead,
2027-01-01). The modules are the synthetic fixtures of ``test_model_caller.py`` (invented coefficients).
"""

import json
from pathlib import Path

import pytest

from just_dna_pipelines.annotation import compare_report, report_logic
from just_dna_pipelines.annotation.hf_modules import ModuleInfo
from just_dna_pipelines.annotation.report_check import check_report, parse_html
from just_dna_pipelines.annotation.run_manifest import run_manifest_path
from test_compare_report import _built, _module, _page, _row
from test_model_caller_review import SCORE_FULL, SITE_1, SITE_2, _compile, _entries

PEOPLE = ["Anton", "Livia", "Dad"]
#: Two people's own letters, and one whose second position was not read.
COLOUR = [[(*SITE_1, "0/1"), (*SITE_2, "0/1")], [(*SITE_1, "1/1"), (*SITE_2, "0/0")], [(*SITE_1, "0/1")]]


@pytest.fixture(scope="module")
def colour_info(tmp_path_factory) -> ModuleInfo:
    return _compile("toy_colour", tmp_path_factory.mktemp("models"))


@pytest.fixture(scope="module")
def score_info(tmp_path_factory) -> ModuleInfo:
    return _compile("toy_score", tmp_path_factory.mktemp("models"))


def _each(tmp_path: Path, name: str, info: ModuleInfo, files: list) -> list[list[dict]]:
    return [_entries(tmp_path / f"p{i}", name, info, records) if records else [] for i, records in enumerate(files)]


def _write(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, entries: list[list[dict]]) -> Path:
    builts = []
    for own in entries:
        built = _built([_module([_row("rs1", ["A", "G"])])], {"m": ("1.0.0", "sha256:aa")})
        built["context"]["model_modules"] = own
        builts.append(built)
    feed = iter(builts)
    monkeypatch.setattr(report_logic, "build_report_context", lambda *args, **kw: next(feed))
    return compare_report.write_comparison([tmp_path / f"s{i}" for i in range(len(entries))], PEOPLE[:len(entries)], tmp_path / "out")


def _predictions(path: Path) -> list:
    return [f for f in check_report(path, layout=False) if f.check == "prediction"]


def test_everyone_has_a_column_with_their_own_probabilities(colour_info, tmp_path, monkeypatch) -> None:
    entries = _each(tmp_path, "toy_colour", colour_info, COLOUR)
    path = _write(tmp_path, monkeypatch, entries)
    html = _page(path)
    (block,) = parse_html(html).find_all("article", "model-compare")
    assert [th.attrs["data-person"] for th in block.find_all("th", "score-person") if "data-person" in th.attrs] == PEOPLE
    shown = {(c.attrs["data-person"], c.attrs["data-outcome"]): float(c.attrs["data-probability"])
             for c in block.find_all("td", "model-cell") if "data-probability" in c.attrs}
    own = {(who, o["label"]): o["probability"] for who, e in zip(PEOPLE, entries) for m in e[0]["models"] for o in m["outcomes"]}
    assert shown == pytest.approx(own) and {who for who, _ in shown} == {"Anton", "Livia"}
    assert shown[("Anton", "blue")] != pytest.approx(shown[("Livia", "blue")])
    # Rows in the module's order, not by anyone's probability; no outcome is a heading.
    assert [o["label"] for o in compare_report.compare_models(entries, PEOPLE)[0]["models"][0]["rows"]] == entries[0][0]["models"][0]["outcome_order"]
    assert "Most likely" not in html and "most likely outcome for you" not in html
    assert not parse_html(html).find_all("article", "model-prediction")
    assert [f.outcome for f in _predictions(path)] == ["passed"]


def test_a_person_without_a_result_keeps_the_column_and_the_reason_names_the_position(colour_info, tmp_path, monkeypatch) -> None:
    path = _write(tmp_path, monkeypatch, _each(tmp_path, "toy_colour", colour_info, COLOUR))
    (block,) = parse_html(_page(path)).find_all("article", "model-compare")
    dads = [c.text().strip() for c in block.find_all("td", "model-cell") if c.attrs["data-person"] == "Dad"]
    assert len(dads) == 3 and set(dads) == {"no result"}
    (why,) = block.find_all("p", "model-no-result")
    assert why.attrs["data-person"] == "Dad" and "rs900000002" in why.text()


def test_a_person_the_module_was_not_run_for_is_said_so_even_when_first(colour_info, tmp_path, monkeypatch) -> None:
    path = _write(tmp_path, monkeypatch, _each(tmp_path, "toy_colour", colour_info, [None, COLOUR[0]]))
    text = " ".join(_page(path).split())
    assert "Anton: no result.</strong> The reason: this module was not run for this file." in text
    assert [f.outcome for f in _predictions(path)] == ["passed"]


def test_a_score_is_shown_for_each_person_and_a_partial_one_says_so(score_info, tmp_path, monkeypatch) -> None:
    path = _write(tmp_path, monkeypatch, _each(tmp_path, "toy_score", score_info, [SCORE_FULL, SCORE_FULL[:2]]))
    text = " ".join(_page(path).split())
    assert "Livia:</strong> the score comes from part of the model, without rs900000013." in text
    assert "your score" not in text.lower()
    assert [f.outcome for f in _predictions(path)] == ["passed"]


def _row_of(block, label: str) -> list[str]:
    (row,) = [tr for tr in block.find_all("tr", "model-read") if label in tr.text()]
    return [" ".join(td.text().split()) for td in row.find_all("td")][1:]


def test_a_reading_that_failed_the_quality_check_is_told_from_an_assumed_position(colour_info, tmp_path, monkeypatch) -> None:
    """The module's reviewer, 2027-01-01: both stay in sight, and a weak reading is never said to be assumed."""
    entries = _each(tmp_path, "toy_colour", colour_info, COLOUR)
    (weak,) = [p for p in entries[2][0]["models"][0]["positions"] if not p["observed"]]
    # The engine wrote why it is unread (this small file allows no assumption at all).
    assert weak["unread_reason"] == "restoration_off"
    weak["unread_reason"] = "quality_filtered"
    (assumed,) = [p for p in entries[1][0]["models"][0]["positions"] if p["rsid"] == "rs900000002"]
    assumed["evidence"] = "restored_hom_ref"
    entries[1][0]["models"][0].update(sites_called=1, sites_inferred=1)
    path = _write(tmp_path, monkeypatch, entries)
    (block,) = parse_html(_page(path)).find_all("article", "model-compare")
    failed = _row_of(block, "failed the quality check")
    assert failed[:2] == ["0", "0"] and "rs900000002" in failed[2]
    listed = _row_of(block, "Positions assumed")
    assert "rs900000002" in listed[1] and "rs900000002" not in listed[0] + listed[2]
    (why,) = block.find_all("p", "model-no-result")
    assert "it failed the quality check, so it is not used and no letter is assumed there" in " ".join(why.text().split())


@pytest.mark.parametrize(("change", "said"), [
    (lambda h: h.replace('<th class="score-person" data-person="Livia"', '<th data-person="Livia"', 1), "2 of the page's 3 people"),
    (lambda h: h.replace("The reason: the model", "The reason: your model", 1), "says 'your'"),
    (lambda h: h.replace('model-no-result" data-person="Dad"', 'model-no-result" data-person="Mom"', 1), "no reason is given"),
    (lambda h: h.replace('class="model-pct">', 'class="model-pct">1', 1), "shows '1"),
    (lambda h: h.replace("model-compare", "model-prediction", 1), "one person's prediction"),
])
def test_check_report_fails_a_page_that_loses_or_misstates_someone(colour_info, tmp_path, monkeypatch, change, said) -> None:
    path = _write(tmp_path, monkeypatch, _each(tmp_path, "toy_colour", colour_info, COLOUR))
    html = path.read_text(encoding="utf-8")
    start = html.index('<article class="trait-result model-compare"')
    changed = html[:start] + change(html[start:])
    assert changed != html
    path.write_text(changed, encoding="utf-8")
    failed = [f.detail for f in _predictions(path) if f.outcome == "failed"]
    assert failed and any(said in d for d in failed), failed


def test_check_report_holds_each_column_to_that_persons_record(colour_info, tmp_path, monkeypatch) -> None:
    path = _write(tmp_path, monkeypatch, _each(tmp_path, "toy_colour", colour_info, COLOUR))
    manifest_path = run_manifest_path(path)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    people = manifest["predictions"][0]["people"]
    people["Anton"], people["Livia"] = people["Livia"], people["Anton"]
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    (finding,) = _predictions(path)
    assert finding.outcome == "failed" and "Anton: the probabilities shown differ" in finding.detail
