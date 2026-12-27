"""The ancestry models' stored answers in a report (`annotation/ancestry_report.py`, `ancestry_section.html.j2`;
Anton, 2026-12-24: "Do you also add ancestry to the report html?"). Answers are written with the store's own
`write_record`, keyed on a normalized file made for the test, and read back through the API's reader."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path

import pytest
from markupsafe import escape

from just_dna_pipelines.ancestry import results
from just_dna_pipelines.annotation import ancestry_report
from just_dna_pipelines.ancestry.models import (
    FINE_POPULATION,
    GNOMAD_MIXTURE,
    MIXTURE_READING,
    MODELS,
    NEANDERTHAL_COMPARISON,
    NEANDERTHAL_READING,
    NEANDERTHAL_SHARE,
    SUPERPOPULATION,
)
from just_dna_pipelines.ancestry.results import ModelRecord, normalized_key, write_record
from just_dna_pipelines.annotation.ancestry_report import (
    PALETTE,
    RING_AROUND,
    ancestry_models_view,
    distance_gauge,
    distance_words,
    NOT_CLOSE_NOTE,
    percent_words,
    short_name,
)
from just_dna_pipelines.annotation.report_logic import report_environment
from just_dna_pipelines.sample_ancestry import NORMALIZED_PARQUET_NAME


def _sample(root: Path, name: str) -> Path:
    folder = root / name
    folder.mkdir(parents=True)
    (folder / NORMALIZED_PARQUET_NAME).write_bytes(b"PAR1" + name.encode() + b"PAR1")
    return folder


def _store(folder: Path, model_id: str, result: dict) -> None:
    key = normalized_key(folder)
    assert key is not None
    write_record(folder, ModelRecord(model=model_id, model_version=MODELS[model_id].version, status="computed",
                                     computed_at=datetime(2026, 12, 24, 14, tzinfo=timezone.utc).isoformat(),
                                     normalized_file=key, result=result))


def _fine(ranked: list[tuple[str, float]], close: bool) -> dict:
    name = {g.id: g.name for g in FINE_POPULATION.groups}
    return {"ranked": [{"label": label, "name": name[label], "probability": p} for label, p in ranked],
            "broad_group": "EUR", "broad_group_name": "European",
            "broad_groups": [{"group": "EUR", "name": "European", "probability": 0.95}],
            "distance": 9.3, "distance_threshold": 7.7, "close_to_panel": close,
            "note": "" if close else "This genome is not close to any population in the panel: far.",
            "sites": {"panel": 100, "used": 90, "observed": 50, "absent_read_as_reference": 40, "unusable": 10}}


def _mixture(shares: dict[str, float]) -> dict:
    name = {g.id: g.name for g in GNOMAD_MIXTURE.groups}
    return {"shares": [{"group": g, "name": name[g], "share": s, "low": None, "high": None} for g, s in shares.items()],
            "markers": {"in_table": 100, "used": 95, "called": 60, "restored": 35, "absent": 5, "unreadable": 0},
            "converged": True, "reading": "A share is like a group, never evidence of that ancestry."}


@pytest.fixture()
def two_people(tmp_path: Path) -> list[tuple[str, Path, None]]:
    anton, livia = _sample(tmp_path, "anton"), _sample(tmp_path, "livia")
    eur = [g.id for g in FINE_POPULATION.groups if g.region == "EUR"]
    _store(anton, FINE_POPULATION.id, _fine([(eur[0], 0.92), (eur[1], 0.05)], close=False))
    _store(livia, FINE_POPULATION.id, _fine([(eur[2], 0.89), (eur[0], 0.06)], close=True))
    _store(anton, GNOMAD_MIXTURE.id, _mixture({"nfe": 0.78, "fin": 0.17, "asj": 0.05, "eas": 0.0}))
    _store(livia, GNOMAD_MIXTURE.id, _mixture({"nfe": 0.62, "asj": 0.24, "fin": 0.14, "eas": 0.0}))
    return [("Anton", anton, None), ("Livia", livia, None)]


def test_nothing_computed_shows_nothing(tmp_path: Path) -> None:
    assert ancestry_models_view([("Anton", _sample(tmp_path, "a"), None)]) == []


def test_every_model_is_listed_and_one_not_computed_says_so(two_people) -> None:
    view = ancestry_models_view(two_people)
    # No continental call is stored for either, so their default population model is the one for every continent,
    # and it has an answer: it leads (D14), the others follow in the registry's order.
    assert [m["id"] for m in view] == [FINE_POPULATION.id, *(m for m in MODELS if m != FINE_POPULATION.id)]
    superpop = next(m for m in view if m["id"] == SUPERPOPULATION.id)
    assert {p["status"] for p in superpop["people"]} <= {"not_computed", "not_installed"}
    assert [p["label"] for p in superpop["people"]] == ["Anton", "Livia"]


def test_a_group_has_one_colour_for_everyone_assigned_as_the_answers_rank_them(two_people) -> None:
    # Both close to the panel here: a genome that is not names no population, so it has no row to compare.
    eur = [g.id for g in FINE_POPULATION.groups if g.region == "EUR"]
    _store(two_people[0][1], FINE_POPULATION.id, _fine([(eur[0], 0.92), (eur[1], 0.05)], close=True))
    view = {m["id"]: m for m in ancestry_models_view(two_people)}
    mixture = view[GNOMAD_MIXTURE.id]["people"]
    colour = [{r["label"]: r["colour"] for r in p["answer"]["rows"] + p["answer"]["small"]} for p in mixture]
    # The three European groups are one row, first in the ranking; a share of nothing is grey.
    assert colour[0]["eur"] == colour[1]["eur"] == PALETTE[0]
    assert colour[0]["eas"] == colour[1]["eas"] != PALETTE[1]
    # The ring holds the shares there are, in the rows' colours.
    ring = mixture[1]["answer"]["ring"]
    assert [r["label"] for r in ring] == ["eur"] and ring[0]["length"] == pytest.approx(RING_AROUND)
    fine = view[FINE_POPULATION.id]["people"]
    by_label = [{r["label"]: r["colour"] for g in p["answer"]["regions"] for r in g["rows"]} for p in fine]
    shared = set(by_label[0]) & set(by_label[1])
    assert shared and all(by_label[0][x] == by_label[1][x] for x in shared)


def test_a_mixtures_groups_stand_in_one_order_for_everyone(two_people) -> None:
    """Anton, 2026-12-25, of the ancient mixture: "why red is first in livia and second in anton"."""
    _store(two_people[0][1], GNOMAD_MIXTURE.id, _mixture({"nfe": 0.40, "eas": 0.44, "afr": 0.16}))
    _store(two_people[1][1], GNOMAD_MIXTURE.id, _mixture({"nfe": 0.50, "eas": 0.42, "afr": 0.08}))
    people = next(m for m in ancestry_models_view(two_people) if m["id"] == GNOMAD_MIXTURE.id)["people"]
    for person in people:
        a = person["answer"]
        assert [r["label"] for r in a["ring"]] == [r["label"] for r in a["rows"]] == ["eur", "eas", "afr"]
        assert [r["colour"] for r in a["ring"]] == list(PALETTE[:3])
        ends = [r["start"] + r["length"] for r in a["ring"]]
        assert a["ring"][0]["start"] == 0 and ends[-1] == pytest.approx(RING_AROUND, abs=1.01)
        assert all(end < after["start"] for end, after in zip(ends, a["ring"][1:]))        # no share runs into the next


def test_a_fine_answer_leads_with_the_broad_group_and_says_when_a_genome_is_not_close(two_people) -> None:
    fine = next(m for m in ancestry_models_view(two_people) if m["id"] == FINE_POPULATION.id)["people"]
    anton, livia = fine[0]["answer"], fine[1]["answer"]
    assert (anton["lead"], anton["muted"]) == ("not_close", True)
    assert (livia["lead"], livia["muted"]) == ("closest", False)
    assert anton["broad"] == "European" and anton["note"] == NOT_CLOSE_NOTE
    assert anton["fine"] and livia["fine"] and anton["panel_size"] == len(FINE_POPULATION.groups)
    assert [g["name"] for g in livia["regions"]] == ["European"] and livia["regions"][0]["words"] == "95 %"


def test_a_close_genome_with_one_listed_population_still_has_it_in_the_details(two_people) -> None:
    only = next(g.id for g in FINE_POPULATION.groups if g.region == "EUR")
    _store(two_people[1][1], FINE_POPULATION.id, _fine([(only, 0.97)], close=True))
    fine = next(m for m in ancestry_models_view(two_people) if m["id"] == FINE_POPULATION.id)["people"]
    assert fine[1]["answer"]["show_list"] and [r["label"] for g in fine[1]["answer"]["regions"] for r in g["rows"]] == [only]


def test_a_share_under_one_percent_is_set_apart_and_every_share_is_kept(two_people) -> None:
    mixture = next(m for m in ancestry_models_view(two_people) if m["id"] == GNOMAD_MIXTURE.id)["people"]
    for person, stored in zip(mixture, ({"nfe": 0.78, "fin": 0.17, "asj": 0.05, "eas": 0.0},
                                        {"nfe": 0.62, "asj": 0.24, "fin": 0.14, "eas": 0.0})):
        a = person["answer"]
        assert {r["label"] for r in a["rows"] + a["small"]} == {"eur", "eas"}
        assert {r["label"]: r["share"] for r in a["parts"]} == {g: x for g, x in stored.items() if g != "eas"}
        assert all(r["share"] >= 0.01 for r in a["rows"]) and all(r["share"] < 0.01 for r in a["small"])
        assert [r["label"] for r in a["small"]] == ["eas"]


def test_the_european_groups_are_one_share_with_the_three_folded_and_other_shares_untouched() -> None:
    """The fit read a Romanian as 24 % "Ashkenazi" and a Ukrainian as 17 % "Finnish" (Anton, 2026-12-25)."""
    row = lambda group, share: {"group": group, "name": group, "share": share, "low": 0.1, "high": 0.2}
    merged, parts = ancestry_report.merged_shares([row("mid", 0.09), row("asj", 0.24), row("nfe", 0.62), row("fin", 0.05)])
    assert [r["group"] for r in merged] == ["eur", "mid"] and merged[0]["share"] == pytest.approx(0.91)
    assert merged[0]["low"] is None and merged[1]["low"] == 0.1          # the parts' ranges do not add up to one
    assert [r["group"] for r in parts] == ["nfe", "asj", "fin"]
    ancient = [row("steppe", 0.4), row("farmer", 0.6)]                    # a model without these groups is left alone
    assert ancestry_report.merged_shares(ancient) == (ancient[::-1], [])
    assert set(ancestry_report.EUROPEAN_GROUPS) == {g.id for g in GNOMAD_MIXTURE.groups if g.region == "EUR"} == {"nfe", "fin", "asj"}


def test_the_european_share_and_its_range_are_the_result_s_own_coarse_shares_when_it_has_them(tmp_path: Path) -> None:
    """One source of the sum: the backend's `coarse_shares`, whose range comes from the bootstrap draws summed per
    draw. The numbers here are made so that the page's own summing would say otherwise (0.91 with no range), which is
    what a result stored without the field still gets."""
    row = lambda group, share, low, high: {"group": group, "name": f"like gnomAD's {group} group", "share": share, "low": low, "high": high}
    shares = [row("nfe", 0.62, 0.55, 0.70), row("asj", 0.24, 0.17, 0.30), row("mid", 0.09, 0.05, 0.13), row("fin", 0.05, 0.01, 0.09)]
    coarse = [{"id": "EUR", "name": "the backend's long name", "short_name": "European", "share": 0.9, "low": 0.88,
               "high": 0.93, "members": ["asj", "fin", "nfe"]},
              {"id": "mid", "name": "like gnomAD's mid group", "short_name": "Middle Eastern", "share": 0.09, "low": 0.05,
               "high": 0.13, "members": ["mid"]}]
    merged, parts = ancestry_report.merged_shares(shares, coarse)
    assert [(r["group"], r["share"], r["low"], r["high"]) for r in merged] == [("eur", 0.9, 0.88, 0.93), ("mid", 0.09, 0.05, 0.13)]
    assert merged[0]["name"] == "like gnomAD's European groups together" and merged[0]["short"] == "European"
    assert merged[1] is shares[2] and [r["group"] for r in parts] == ["nfe", "asj", "fin"]  # the parts are the result's rows
    alone, _ = ancestry_report.merged_shares(shares)  # stored before the field existed: summed here, no range
    assert (alone[0]["group"], alone[0]["low"]) == ("eur", None) and alone[0]["share"] == pytest.approx(0.91)

    with_field, without = _sample(tmp_path, "new"), _sample(tmp_path, "old")
    stored = {**_mixture({}), "shares": shares, "reading": MIXTURE_READING}
    _store(with_field, GNOMAD_MIXTURE.id, {**stored, "coarse_shares": coarse})
    _store(without, GNOMAD_MIXTURE.id, stored)
    people = {p["label"]: p["answer"] for p in next(
        m for m in ancestry_models_view([("New", with_field, None), ("Old", without, None)]) if m["id"] == GNOMAD_MIXTURE.id)["people"]}
    new, old = people["New"]["rows"][0], people["Old"]["rows"][0]
    assert (new["label"], new["share"], new["interval"]) == ("eur", 0.9, "88 % to 93 %")
    assert (old["label"], old["interval"]) == ("eur", "") and old["share"] == pytest.approx(0.91)
    assert new["colour"] == old["colour"] == PALETTE[0]  # one row, one colour, whichever way it was summed
    assert [r["label"] for r in people["New"]["parts"]] == [r["label"] for r in people["Old"]["parts"]] == ["nfe", "asj", "fin"]
    html = _page(ancestry_models=ancestry_models_view([("New", with_field, None)]))
    assert "(88 % to 93 %)" in html and "How the European share was fitted" in html


@pytest.mark.parametrize(("name", "short"), [
    ("North-western European (Utah residents of northern and western European ancestry)", "North-western European"),
    ("Tuscan in Italy (1000 Genomes and HGDP)", "Tuscan in Italy"),
    ("like gnomAD's Finnish group", "like gnomAD's Finnish group"),
    ("(bracket first)", "(bracket first)"),
    ("Ōkinawan in Japan (HGDP)", "Ōkinawan in Japan"),
])
def test_a_long_name_is_shortened_before_its_bracket(name: str, short: str) -> None:
    assert short_name(FINE_POPULATION, "not-a-listed-group", name) == short


@pytest.mark.parametrize(("distance", "words"), [
    (6.0, "within the panel's range"), (7.6, "just within the panel's range"), (7.7, "just within the panel's range"),
    (7.9, "just beyond the panel's range"), (9.3, "beyond the panel's range"),
])
def test_a_near_distance_reads_as_near(distance: float, words: str) -> None:
    assert distance_words(distance, 7.7) == words


def test_the_gauge_marks_the_limit_and_clamps_a_far_dot() -> None:
    near, far = distance_gauge(7.6, 7.7), distance_gauge(30.0, 7.7)
    assert near["limit_at"] == far["limit_at"] == round(100 / 1.5, 1)
    assert near["dot_at"] < near["limit_at"] and not near["beyond"]
    assert far["dot_at"] == 100.0 and far["beyond"]
    assert distance_gauge(None, 7.7) is None and distance_gauge(5.0, None) is None


def test_a_model_s_text_folds_under_one_visible_sentence(two_people) -> None:
    for m in ancestry_models_view(two_people):
        model = MODELS[m["id"]]
        assert m["headline"] == model.headline
        assert m["other_caveats"] == [c for c in model.caveats if c != model.headline]
    html = _page(ancestry_models=ancestry_models_view(two_people))
    section = html[html.index('id="ancestry"'):]
    for model in MODELS.values():
        visible = f'<p class="anc-headline">{escape(model.headline)}</p>'
        assert section.count(visible) == 1
        # Every caveat that is not the headline sits after the visible line, inside the fold.
        start = section.index(visible)
        fold = section[start:section.index("</details>", start)]
        assert "How this model works and its limits" in fold
        assert all(str(escape(c)) in fold for c in model.caveats if c != model.headline)


def test_a_mixture_s_reading_stands_beside_every_person_s_shares_and_is_not_folded(tmp_path: Path) -> None:
    """The sentence that says what a share is not, and why, is in sight wherever shares are: once for each
    person, outside the fold, whatever the headline says; the fold does not repeat it."""
    anton, livia = _sample(tmp_path, "anton"), _sample(tmp_path, "livia")
    for folder, shares in ((anton, {"nfe": 0.8, "fin": 0.2}), (livia, {"nfe": 0.6, "asj": 0.4})):
        _store(folder, GNOMAD_MIXTURE.id, {**_mixture(shares), "reading": MIXTURE_READING})
    assert GNOMAD_MIXTURE.headline != MIXTURE_READING and "eight coarse groups" in MIXTURE_READING
    view = {m["id"]: m for m in ancestry_models_view([("Anton", anton, None), ("Livia", livia, None)])}[GNOMAD_MIXTURE.id]
    assert [p["answer"]["reading"] for p in view["people"]] == [MIXTURE_READING, MIXTURE_READING]
    assert MIXTURE_READING not in view["other_caveats"] and view["other_caveats"] == list(GNOMAD_MIXTURE.caveats[1:])
    html = _page(ancestry_models=ancestry_models_view([("Anton", anton, None), ("Livia", livia, None)]))
    section = html[html.index('id="ancestry"'):]
    mixture = section[section.index(f'<p class="anc-headline">{escape(GNOMAD_MIXTURE.headline)}</p>'):]
    fold, people = mixture[:mixture.index("</details>")], mixture[mixture.index("</details>"):]
    assert people.count(str(escape(MIXTURE_READING))) == 2
    assert f"<li>{escape(MIXTURE_READING)}</li>" not in fold and "<li>" in fold  # not among the folded caveats


def test_a_stale_answer_says_whether_the_file_or_the_model_changed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    folder = _sample(tmp_path, "anton")
    _store(folder, GNOMAD_MIXTURE.id, _mixture({"nfe": 1.0}))
    people = [("Anton", folder, None)]
    assert "anc-stale" not in _page(ancestry_models=ancestry_models_view(people)).split('id="ancestry"')[1]
    monkeypatch.setitem(MODELS, GNOMAD_MIXTURE.id, GNOMAD_MIXTURE.model_copy(update={"version": GNOMAD_MIXTURE.version + 1}))
    newer_model = _page(ancestry_models=ancestry_models_view(people))
    assert "The model has changed since this was computed" in newer_model and "this file last changed" not in newer_model
    (folder / NORMALIZED_PARQUET_NAME).write_bytes(b"PAR1 normalized again PAR1")
    newer_file = _page(ancestry_models=ancestry_models_view(people))  # a new file is said first, whatever the model
    assert "Computed before this file last changed" in newer_file and "The model has changed" not in newer_file


class _Text(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.inside, self.depth, self.text = False, 0, []

    def handle_starttag(self, tag, attrs):
        if tag == "section" and ("id", "ancestry") in attrs:
            self.inside = True
        if self.inside and tag == "section":
            self.depth += 1

    def handle_endtag(self, tag):
        if self.inside and tag == "section":
            self.depth -= 1
            self.inside = self.depth > 0

    def handle_data(self, data):
        if self.inside:
            self.text.append(data)


def _page(**context) -> str:
    ctx = {"report_title": "R", "report_description": "", "preview_row_limit": 10, "user_name": "t", "sample_name": "s",
           "longevity": None, "other_modules": [], "pgx_modules": [], "credits": [], "module_provenance": [],
           "module_exclusions": [], "module_display_names": {}, "umami_script_tag": ""}
    ctx.update(context)
    return report_environment().get_template("longevity_report.html.j2").render(**ctx)


def test_the_page_shows_each_person_s_answer_in_its_colours(two_people) -> None:
    html = _page(ancestry_models=ancestry_models_view(two_people))
    parser = _Text()
    parser.feed(html)
    text = " ".join(" ".join(parser.text).split())
    assert 'data-tab-label="Ancestry"' in html
    assert "Good enough for polygenic scores." in text and "Not a match for commercial ancestry services" in text
    assert "Broad group: European . This model cannot say more" in text.replace("European.", "European .")
    # No population stands outside the closed Technical details, for the close genome as for the other.
    # (Looked for in the fine model's own block: another model's details may quote the same percentage.)
    fine_block = next(block for block in html.split('<div class="anc-model">')[1:]
                      if block.lstrip().startswith(f"<h3>{FINE_POPULATION.title}</h3>"))
    outside = re.sub(r"<summary>Technical details</summary>.*?Positions read", "", fine_block, flags=re.S)
    assert html.count("<summary>Technical details</summary>") == fine_block.count("<summary>Technical details</summary>") == 2
    for share in (0.92, 0.89):
        assert percent_words(share) in html and percent_words(share) not in outside
    assert "Closest in the panel:" not in text and f"Nearest of the panel's {len(FINE_POPULATION.groups)} populations" in text.replace("&#39;", "'")
    assert text.count("A share is like a group, never evidence of that ancestry.") == 2
    assert percent_words(0.78) in text and percent_words(0.24) in text
    assert f"background: {PALETTE[0]}" in html and 'class="anc-ring"' in html and "anc-stack" not in html
    assert "Not computed for this file yet" in text
    for name in ("Anton", "Livia"):
        assert f'data-person="{name}"' in html


def test_a_page_without_answers_has_no_ancestry_section() -> None:
    assert 'id="ancestry"' not in _page(ancestry_models=[])
    assert 'id="ancestry"' not in _page()


def test_a_sample_of_another_species_is_said_to_be_not_assessed(two_people) -> None:
    people = [two_people[0], ("Rex", two_people[1][1], "Dog (Canis lupus familiaris)")]
    rex = [m["people"][1] for m in ancestry_models_view(people)]
    assert {p["status"] for p in rex} == {"not_assessed"} and all(p["reason"] for p in rex)


def _share(share: float, low: float, high: float) -> dict:
    return {"share": share, "low": low, "high": high, "error": round((high - low) / 3.92, 4),
            "comparison": [{"name": n, "people": k, "share": s} for n, k, s in NEANDERTHAL_COMPARISON],
            "markers": {"in_table": 100, "used": 95, "called": 60, "restored": 35, "absent": 5, "unreadable": 0},
            "reading": NEANDERTHAL_READING, "note": ""}


def _share_section(people: list[tuple[str, Path, None]]) -> tuple[dict, str]:
    """The Neanderthal model's view, and its block of the rendered page."""
    view = ancestry_models_view(people)
    html = _page(ancestry_models=view)
    return (next(m for m in view if m["id"] == NEANDERTHAL_SHARE.id),
            html[html.index("<h3>Neanderthal share</h3>"):html.index("</section>", html.index("<h3>Neanderthal share</h3>"))])


def test_everyone_s_share_stands_on_one_scale_in_the_page_s_order_with_its_range(tmp_path: Path) -> None:
    """The lead's 655436319: the number with its range, one scale, the groups' means as marks, no ranking."""
    stored = {"Livia": _share(0.0209, 0.0144, 0.0274), "Anton": _share(0.0177, 0.0109, 0.0245), "Dad": _share(0.0194, 0.0128, 0.0261)}
    people = []
    for label, result in stored.items():
        folder = _sample(tmp_path, label)
        _store(folder, NEANDERTHAL_SHARE.id, result)
        people.append((label, folder, None))
    model, html = _share_section(people)
    assert re.findall(r'class="anc-share-row" data-person="(\w+)"', html) == list(stored)      # given order, not by share
    assert "<strong>1.8 %</strong> <small>(1.1 to 2.5 %)</small>" in html
    # A place on the scale is the number over the scale's end, the same for people and groups.
    end = 0.04
    for person, result in zip(model["people"], stored.values()):
        a = person["answer"]
        assert a["at"] == pytest.approx(result["share"] / end * 100, abs=0.01)
        assert (a["low_at"], a["low_at"] + a["width"]) == pytest.approx((result["low"] / end * 100, result["high"] / end * 100), abs=0.02)
    assert {g["name"]: g["at"] for g in model["share_scale"]["groups"]} == pytest.approx(
        {name: mean / end * 100 for name, _, mean in NEANDERTHAL_COMPARISON}, abs=0.01)
    assert html.count('class="anc-share-mean"') == len(stored) * len(NEANDERTHAL_COMPARISON)
    assert "All these ranges overlap" in html and "anc-ring" not in html
    # The reading stands once, above the rows and outside every fold; the near-same headline makes way for it.
    reading = str(escape(NEANDERTHAL_READING))
    shown = re.sub(r"<details.*?</details>", "", html, flags=re.S)
    assert shown.count(reading) == 1 and shown.index(reading) < shown.index("anc-share-row")
    assert str(escape(NEANDERTHAL_SHARE.headline)) not in html


def test_ranges_apart_are_not_said_to_overlap_and_a_high_one_stretches_everyone_s_scale(tmp_path: Path) -> None:
    low, high = _sample(tmp_path, "low"), _sample(tmp_path, "high")
    _store(low, NEANDERTHAL_SHARE.id, _share(0.0, 0.0, 0.004))
    _store(high, NEANDERTHAL_SHARE.id, _share(0.0602, 0.0465, 0.0739))        # Oase 1's
    model, html = _share_section([("Low", low, None), ("High", high, None)])
    assert "All these ranges overlap" not in html and "0.0 %" in html
    scale = model["share_scale"]
    assert [t["words"] for t in scale["ticks"]] == ["0 %", "2 %", "4 %", "6 %", "8 %"] and scale["ticks"][-1]["at"] == 100
    assert model["people"][1]["answer"]["at"] == pytest.approx(0.0602 / 0.08 * 100, abs=0.01)


@pytest.mark.parametrize(("installed", "reason"), [(True, "Not computed for this file yet"), (False, "not installed on this machine")])
def test_one_person_has_no_word_on_overlap_and_one_without_an_answer_keeps_the_reason(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, installed: bool, reason: str
) -> None:
    # The test's own word on whether the model's file is here, never this machine's cache.
    monkeypatch.setattr(results, "is_installed", lambda model: installed)
    monkeypatch.setattr(results, "not_installed_reason", lambda model: f"{model.title} is not installed on this machine")
    anton, livia = _sample(tmp_path, "anton"), _sample(tmp_path, "livia")
    _store(anton, NEANDERTHAL_SHARE.id, _share(0.0177, 0.0109, 0.0245))
    assert "All these ranges overlap" not in _share_section([("Anton", anton, None)])[1]
    _, html = _share_section([("Anton", anton, None), ("Livia", livia, None)])
    row = html[html.index('data-person="Livia"'):html.index("anc-share-axis")]
    assert "anc-share-other" in row and reason in row and "anc-share-dot" not in row


@pytest.mark.parametrize(("x", "words"), [(0.0177, "1.8"), (0.0125, "1.3"), (0.0009, "0.1"), (0.0, "0.0"), (0.0739, "7.4")])
def test_a_small_share_is_rounded_as_the_tab_rounds_it(x: float, words: str) -> None:
    assert ancestry_report.tenths_words(x) == words
