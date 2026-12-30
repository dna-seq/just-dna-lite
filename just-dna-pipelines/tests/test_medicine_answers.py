"""One answer per medicine and gene for a module that reads single places (`medicine_answers`), as the lead asked on
2026-12-30: in Medicines 0.3.5 a person with two changed DPYD copies read the same sentence as a person with none.

The module here is invented and small: three places of one gene, two medicines, texts shaped like the module's own. The
people's files are written as the engine writes them, with its record of why a place gave no result."""

from __future__ import annotations

import json
from pathlib import Path

import polars as pl
import pytest

from just_dna_pipelines.annotation import compare_report, report_logic
from just_dna_pipelines.annotation.action_steps import group_steps, place_advice, place_steps
from just_dna_pipelines.annotation.glance_findings import glance_findings, glance_table
from just_dna_pipelines.annotation.hf_modules import ModuleInfo
from just_dna_pipelines.annotation.medicine_answers import glance_words, medicine_answers, short_result

PLACES = {"rs1": (100, "C", "T"), "rs2": (200, "A", "C"), "rs3": (300, "T", "A")}
DRUGS = ("capecitabine", "fluorouracil")
GUIDELINE = frozenset({"1A", "1B"})
ONE = ("{drug} is a cancer medicine. At this place one of your two copies carries the changed letter. A copy with this change "
       "makes no working enzyme, so your body breaks it down more slowly. A second change may make the risk higher. CPIC's advice goes by the combined result of all places. Where another "
       "place changes too the advice is to avoid it. In 2026, where this is the only change found, the advice is to start at half "
       "the usual dose, advice it calls strong. The dose is then adjusted: raised when tolerated. Ask the team.")
TWO = ("{drug} is a cancer medicine. At this place both of your copies carry the changed letter. No enzyme is left. In 2026, the "
       "advice for this result is to avoid capecitabine and fluorouracil, advice it calls strong. Ask the team.")
NONE = "{drug} is a cancer medicine. At this place neither of your copies has this change. This cannot tell you that the usual dose is safe."


def _lead() -> list[dict]:
    rows = []
    for drug in DRUGS:
        for rsid, (start, ref, alt) in PLACES.items():
            for pair, text, line in (([ref, ref], NONE, "No change at this place"),
                                     (sorted([ref, alt]), ONE, f"{drug.capitalize()}: reduced breakdown expected"),
                                     ([alt, alt], TWO, f"{drug.capitalize()}: no working breakdown expected")):
                rows.append({"module": "med", "rsid": rsid, "chrom": "1", "start": start, "ref": ref, "alts": alt, "gene": "DPYD",
                             "genotype": pair, "drug": drug, "phenotype_category": "toxicity", "evidence_level": "1A",
                             "conclusion": text.format(drug=drug.capitalize()), "conclusion_concise": line})
    return rows


def _person(tmp_path: Path, name: str, read: dict[str, list[str]], unread: dict[str, str]) -> dict:
    """The section of someone whose file reads ``read``, gives no result at ``unread`` and lists nothing elsewhere."""
    module, out = tmp_path / "module", tmp_path / name / "modules"
    module.mkdir(exist_ok=True)
    out.mkdir(parents=True)
    lead = pl.DataFrame(_lead())
    lead.write_parquet(module / "pharm_variants.parquet")
    info = ModuleInfo(name="med", repo_id=str(module), source_url=str(module), path=str(module), weights_url=str(module / "pharm_variants.parquet"),
                      lead_table="pharm_variants", lead_url=str(module / "pharm_variants.parquet"))
    has = {rs: sorted(read.get(rs) or [ref, ref]) for rs, (_s, ref, _a) in PLACES.items() if rs not in unread}
    rows = [{**r, "rsid_med": r["rsid"], "genotype_evidence": "called" if r["rsid"] in read else "restored_hom_ref"}
            for r in _lead() if has.get(r["rsid"]) == sorted(r["genotype"])]
    schema = {**lead.schema, "rsid_med": pl.String, "genotype_evidence": pl.String}
    pl.DataFrame(rows, schema=schema).write_parquet(out / "med_weights.parquet")
    pl.DataFrame([{"chrom": "1", "start": PLACES[rs][0], "reason": why} for rs, why in unread.items()],
                 schema={"chrom": pl.String, "start": pl.Int64, "reason": pl.String}).write_parquet(out / "med_unread_sites.parquet")
    made = report_logic.build_pharmacogenomics_report_data(out / "med_weights.parquet", "med", info)
    return {**made, "display_name": "Medicines"}


PEOPLE = {
    "one": ({"rs1": ["C", "T"]}, {}), "two copies": ({"rs1": ["T", "T"]}, {}), "two places": ({"rs1": ["C", "T"], "rs3": ["A", "T"]}, {}),
    "none": ({}, {}), "some read": ({"rs3": ["T", "T"]}, {}), "other letter": ({}, {"rs1": "other_genotype"}), "rejected": ({}, {"rs1": "quality_filtered"}),
}


@pytest.fixture
def people(tmp_path: Path) -> dict[str, dict]:
    return {name: _person(tmp_path, name, read, unread) for name, (read, unread) in PEOPLE.items()}


def test_each_person_reads_their_own_result(people) -> None:
    said = {name: mod["answers"][0]["headline"] for name, mod in people.items()}
    assert said == {"one": "Reduced breakdown expected", "two copies": "No working breakdown expected",
                    "two places": "Reduced breakdown expected, at each of 2 places", "none": "No direct reading at any of the 3 places", "some read": "No change at the one place read",
                    "other letter": "Not decided", "rejected": "Not decided"}
    for name, mod in people.items():
        assert [(a["drug"], a["gene"]) for a in mod["answers"]] == [(d, "DPYD") for d in DRUGS]
        for a in mod["answers"]:
            # Every place of the module is in the answer once, whatever the file says of it.
            assert sorted(p["rsid"] for p in a["places"]) == sorted(PLACES)
            assert len(a["found"]) + len(a["unread"]) + a["quiet"] == len(PLACES)
            assert all(p["restored"] for p in a["assumed_places"]) and not (a["rest"] and a["quiet"] == a["assumed"])
        rows = [v for d in mod["drugs"] for v in d["variants"]]
        assert rows and not any("cancer medicine" in v["phenotype"] for v in rows)


def test_a_place_without_a_result_says_the_run_s_reason(people) -> None:
    for name, reason in (("other letter", "other_genotype"), ("rejected", "quality_filtered")):
        (place,) = people[name]["answers"][0]["unread"]
        assert place["rsid"] == "rs1" and place["why"] == report_logic.COVERAGE_REASON_TEXT[reason]


def _summaries(people: dict[str, dict]) -> list[dict]:
    return [{"label": name, "s": report_logic.build_opening_summary(None, [], [mod], [], {}, {})} for name, mod in people.items()]


def test_a_changed_reading_with_guideline_advice_is_worth_confirming(people) -> None:
    lines = group_steps(_summaries(people))["steps"]
    of = {p["label"]: line for line in lines for p in line["people"]}
    assert set(of) == {"one", "two copies", "two places"}
    assert "half the usual dose" in of["one"]["step"] and "is then adjusted" in of["one"]["step"]
    assert of["one"]["advice"][0]["word"] == "Less" and of["two copies"]["advice"][0]["word"] == "Avoid it"
    # Advice for "the only change found" would be wrong for someone with a second one.
    assert "only change found" not in of["two places"]["step"] and "half the usual dose" not in of["two places"]["step"]
    assert "A second change may make the risk higher." in of["two places"]["step"]
    assert of["two places"]["step"].count("advice goes by the combined result") == 1 and "combined result" not in of["one"]["step"]
    assert of["two places"]["consequence"].count("breaks it down more slowly") == 1     # the same sentence once
    assert "their body" in of["one"]["consequence"] and "your" not in of["one"]["consequence"]
    alone = group_steps([{"label": "", "s": _summaries(people)[0]["s"]}])["steps"]
    assert "your body" in alone[0]["consequence"]


def test_two_places_that_act_differently_are_told_apart(people) -> None:
    answers = json.loads(json.dumps(people["two places"]["answers"]))
    for a in answers:
        a["found"][1]["conclusion"] = a["found"][1]["conclusion"].replace("no working enzyme", "a weaker enzyme")
    (step,) = place_steps(answers, "med", "Medicines", "a", GUIDELINE)
    first, second = (p["rsid"] for p in answers[0]["found"])
    assert step["consequence"].startswith(f"{first}: ") and f" {second}: " in step["consequence"]


def test_advice_is_only_the_sentence_the_guideline_grades() -> None:
    read = place_advice(ONE.format(drug="X"))
    assert read["only_change"] and "avoid" not in read["advice"]
    assert not place_advice(NONE.format(drug="X"))["advice"]


@pytest.mark.parametrize("change", ["level", "assumed"])
def test_a_weak_level_or_an_assumed_change_calls_for_no_step(people, change) -> None:
    answers = json.loads(json.dumps(people["one"]["answers"]))
    assert place_steps(answers, "med", "Medicines", "a", GUIDELINE)
    for a in answers:
        if change == "level":
            a["level"] = "3"
        for p in a["found"]:
            p["restored"] = p["restored"] or change == "assumed"
    assert place_steps(answers, "med", "Medicines", "a", GUIDELINE) == []


def test_at_a_glance_says_what_was_found(people) -> None:
    table = glance_table(glance_findings(_summaries(people)))
    (group,) = [g for g in table if g["kind"] == "medicines"]
    assert len(group["rows"]) == len(DRUGS)
    cells = dict(zip(people, group["rows"][0]["cells"]))
    assert cells["one"]["main"] == "Reduced breakdown expected" and cells["one"]["sub"] == "1 of 3 places changed"
    # "No change" is said of places the file has a reading at; assumed ones are told as assumed.
    assert (cells["none"]["main"], cells["none"]["sub"]) == ("Not read directly", "usual letters assumed") and cells["none"]["inferred"]
    assert (cells["some read"]["main"], cells["some read"]["sub"]) == ("No change found", "1 of 3 places read")
    for name in ("other letter", "rejected"):
        assert cells[name]["main"] == "Not decided" and not cells[name]["inferred"]


def test_the_comparison_has_one_row_per_medicine_and_its_places_have_reasons(people, tmp_path) -> None:
    labels = list(people)
    merged = compare_report.merge_drug_response(
        list(people.values()), labels, [compare_report.read_unread_sites(tmp_path / n / "modules", "med") for n in labels])
    assert [a["drug"] for a in merged["answers"]] == list(DRUGS) and merged["single"] == []
    assert len(merged["places"]) == len(DRUGS) * len(PLACES)
    ids = {p["row_target"] for p in merged["positions"]}
    for answer in merged["answers"]:
        assert all(c is not None and all(p["row"] in ids for p in c["places"]) for c in answer["cells"])
        assert not any("your" in p["why"] for c in answer["cells"] for p in c["unread"])
    missing = [text for pos in merged["positions"] for text in pos["missing"].values()]
    assert missing and not any("not recorded why" in text for text in missing)


def test_a_module_without_short_texts_keeps_its_rows(people) -> None:
    rows = [{**v, "conclusion_concise": ""} for d in people["one"]["drugs"] for v in d["variants"]]
    assert medicine_answers([], rows, str, lambda r: (r["chrom"], r["start"])) == [] and glance_words([]) is None


@pytest.mark.parametrize(("line", "said"), [("Capecitabine: reduced breakdown expected", "Reduced breakdown expected"),
                                            ("Capecitabine cleared slowly.", "Cleared slowly"), ("No change here", "No change here"),
                                            (None, ""), ("Capecitabines differ", "Capecitabines differ")])
def test_the_short_line_drops_the_medicine_s_name(line, said) -> None:
    assert short_result(line, "capecitabine") == said


@pytest.mark.parametrize("labels", [["A/T at rs1", "B"], ["..\\up", "a:b*?"], ["Ж" * 200, "Ω" * 200], ["x\ny", "ok"]])
def test_a_name_never_changes_where_the_comparison_is_written(labels) -> None:
    words = compare_report._file_words(labels)
    assert words and not set(words) & set('/\\:*?"<>|\n') and len(f"comparison_{words}_20261230_000000.manifest.json".encode()) <= 255
