"""A module's own polygenic scores (`pgs.parquet`), scored for the sample and shown in its section (RM16).

Anton, 2026-12-16: "do we already have support to show PRS results in the modules together with SNP-s?". The
scorer is injected: just-prs's own scoring is exercised by just-prs and by the web UI's PRS tab; what is ours is
which ids are scored, the cache, and what the module's floor, training ancestry and research tier do to a row.
"""

from pathlib import Path

import polars as pl
import pytest

from just_dna_pipelines.annotation import module_prs
from just_dna_pipelines.annotation.module_prs import (
    MODULE_PRS_DIRNAME,
    REQUESTED_PRS_FILENAME,
    declared_scores,
    module_prs_for_report,
    module_prs_view,
    requested_prs_rows,
    requested_score_views,
    scored_rows,
)
from just_dna_pipelines.annotation.hf_modules import ModuleInfo
from just_dna_pipelines.annotation.report_logic import build_prs_section, merge_prs_rows, place_requested_scores
from just_dna_pipelines.prs_files import normalize_pgs_ids


def _pgs(rows: list[dict]) -> pl.DataFrame:
    return pl.DataFrame(rows, schema={"pgs_id": pl.String, "trait_efo_id": pl.String, "training_ancestry": pl.String,
                                      "match_rate_floor": pl.Float64, "research_tier": pl.String})


CAD = {"pgs_id": "PGS000018", "trait_efo_id": "EFO_0001645", "training_ancestry": "EUR",
       "match_rate_floor": 0.8, "research_tier": "research_only"}


def _sample(tmp_path: Path) -> Path:
    sample = tmp_path / "sample"
    sample.mkdir()
    pl.DataFrame({"chrom": ["1"], "start": [1]}).write_parquet(sample / "user_vcf_normalized.parquet")
    return sample


def _scored(pgs_id: str, *, match: float = 0.95, percentile: float | None = 82.4, status: str = "resolved",
            means: str = "Higher risk of coronary artery disease") -> dict:
    return {"pgs_id": pgs_id, "percentile": percentile, "percentile_reliable": True, "percentile_caveat": "",
            "match_rate": match, "variants_matched": 950, "variants_total": 1000, "reference_panel_ancestry": "EUR",
            "trait_reported": "Coronary artery disease", "curation_status": status, "higher_percentile_means": means}


def test_declared_scores_join_a_pleiotropic_scores_traits_and_split_multi_valued_cells() -> None:
    declared = declared_scores(_pgs([
        CAD, {**CAD, "trait_efo_id": "EFO_0000378", "training_ancestry": "EUR|EAS"},
        {**CAD, "pgs_id": " pgs000337 ", "training_ancestry": "EAS;SAS"}, {**CAD, "pgs_id": ""},
    ]))
    assert [d["pgs_id"] for d in declared] == ["PGS000018", "PGS000337"]
    assert declared[0]["trait_efo_ids"] == ["EFO_0001645", "EFO_0000378"]
    assert declared[0]["training_ancestry"] == ["EUR"]   # the first row's, as declared
    assert declared[1]["training_ancestry"] == ["EAS", "SAS"]
    assert declared_scores(pl.DataFrame()) == []


@pytest.mark.parametrize(("match", "status", "words"), [
    (0.95, "assessed", ""),
    (0.79, "not_assessed", "79% of the score's variants were found in your file, under the module's floor of 80%"),
    (0.80, "assessed", ""),                                                        # the floor itself passes
], ids=["above", "under", "at"])
def test_the_modules_match_rate_floor_decides_whether_a_percentile_is_shown(match, status, words) -> None:
    row = module_prs_view(declared_scores(_pgs([CAD])), [_scored("PGS000018", match=match)], "EUR")[0]
    assert (row["status"], row["reason"]) == (status, words)
    assert row["percentile"] == ("82" if status == "assessed" else "")


@pytest.mark.parametrize(("training", "reader", "mismatch", "note"), [
    ("EUR", "EUR", False, "trained in populations including yours (European)"),
    ("EUR", "AFR", True, "trained in people of European ancestry, not in your ancestry (African): the percentile may be miscalibrated for you"),
    ("multi", "AFR", False, "trained in populations including yours (African)"),
    ("EUR", None, False, ""),                                                      # ancestry not inferred: silent
    (None, "AFR", False, ""),                                                      # not declared: silent
], ids=["same", "other", "multi", "reader-unknown", "undeclared"])
def test_training_ancestry_is_set_against_the_readers(training, reader, mismatch, note) -> None:
    row = module_prs_view(declared_scores(_pgs([{**CAD, "training_ancestry": training}])),
                          [_scored("PGS000018")], reader)[0]
    assert (row["ancestry_mismatch"], row["ancestry_note"]) == (mismatch, note)


def test_a_direction_is_shown_only_when_just_prs_resolved_it_and_unscored_ids_say_so() -> None:
    declared = declared_scores(_pgs([CAD, {**CAD, "pgs_id": "PGS000337"}, {**CAD, "pgs_id": "PGS000999"}]))
    rows = module_prs_view(declared, [_scored("PGS000018"), _scored("PGS000337", status="in_review")], "EUR")
    assert (rows[0]["curated"], rows[0]["higher_means"]) == (True, "Higher risk of coronary artery disease")
    assert (rows[1]["curated"], rows[1]["higher_means"]) == (False, "Direction in review: read the percentile at face value")
    assert (rows[2]["status"], rows[2]["reason"]) == ("not_assessed", "not scored for this file")
    assert rows[0]["tier_text"].startswith("A research comparison")


def test_scores_are_cached_per_file_ids_and_ancestry(tmp_path: Path) -> None:
    sample = _sample(tmp_path)
    calls: list[tuple] = []

    def scorer(normalized: Path, ids: list[str], ancestry: str) -> list[dict]:
        calls.append((tuple(ids), ancestry))
        return [_scored(i) for i in ids]

    declared = declared_scores(_pgs([CAD]))
    first = scored_rows(sample, "coronary", declared, "EUR", scorer)
    assert scored_rows(sample, "coronary", declared, "EUR", scorer) == first
    assert calls == [(("PGS000018",), "EUR")]
    assert (sample / MODULE_PRS_DIRNAME / "coronary.json").exists()
    scored_rows(sample, "coronary", declared, "AFR", scorer)                      # another reference: scored again
    scored_rows(sample, "coronary", declared_scores(_pgs([CAD, {**CAD, "pgs_id": "PGS000337"}])), "AFR", scorer)
    assert len(calls) == 3
    (sample / "user_vcf_normalized.parquet").write_bytes(b"changed")              # another file: scored again
    scored_rows(sample, "coronary", declared, "EUR", scorer)
    assert len(calls) == 4
    assert scored_rows(tmp_path, "coronary", declared, "EUR", scorer) is None     # no normalized file: nothing


def test_a_scoring_failure_leaves_the_rows_not_assessed_and_no_declaration_shows_nothing(tmp_path: Path) -> None:
    sample = _sample(tmp_path)

    def broken(normalized: Path, ids: list[str], ancestry: str) -> list[dict]:
        raise OSError("scoring file unreachable")

    rows = module_prs_for_report(sample, "coronary", _pgs([CAD]), "EUR", broken)
    assert [(r["pgs_id"], r["status"]) for r in rows] == [("PGS000018", "not_assessed")]
    assert rows[0]["reason"] == "scoring failed: the score files or reference distributions could not be read"
    assert not (sample / MODULE_PRS_DIRNAME / "coronary.json").exists()           # a failure is not cached
    assert module_prs_for_report(sample, "coronary", None, "EUR", broken) == []


@pytest.mark.parametrize(("asked", "expected"), [
    ([" pgs000018", "PGS000018", "PGS005296"], ["PGS000018", "PGS005296"]),        # upper-cased, de-duplicated
    ([], []),
], ids=["normalized", "none"])
def test_score_ids_a_run_asks_for_are_normalized(asked, expected) -> None:
    assert normalize_pgs_ids(asked) == expected


@pytest.mark.parametrize("bad", ["PGS18", "EFO_0001645", "", "PGS0000189", "ПГС000018"])
def test_a_malformed_score_id_is_refused(bad: str) -> None:
    with pytest.raises(ValueError, match="not a PGS Catalog score id"):
        normalize_pgs_ids(["PGS000018", bad])


def test_requested_scores_are_scored_cached_and_reach_the_prs_section(tmp_path: Path) -> None:
    sample = _sample(tmp_path)
    calls: list[tuple] = []

    def scorer(normalized: Path, ids: list[str], ancestry: str) -> list[dict]:
        calls.append((tuple(ids), ancestry))
        return [_scored(i, percentile=43.14) for i in ids if i != "PGS000999"]   # one id the scorer cannot score

    rows = requested_prs_rows(sample, ["PGS000018", "pgs000999"], None, scorer)
    assert calls == [(("PGS000018", "PGS000999"), "EUR")]                        # no confident ancestry: EUR panel
    assert (sample / REQUESTED_PRS_FILENAME).exists()
    assert requested_prs_rows(sample, ["PGS000018", "PGS000999"], None, scorer) == rows and len(calls) == 1
    assert [(r["pgs_id"], r["percentile"]) for r in rows] == [("PGS000018", "43"), ("PGS000999", "")]
    assert rows[1]["percentile_caveat"] == "not scored for this file"
    # A requested score replaces the web UI checkpoint's row for the same id; the checkpoint's others stay.
    checkpoint = [{"pgs_id": "PGS000018", "percentile": "99", "trait": "Old"},
                  {"pgs_id": "PGS000337", "percentile": "12", "trait": "Other trait"}]
    merged = merge_prs_rows(checkpoint, rows)
    assert {r["pgs_id"]: r["percentile"] for r in merged} == {"PGS000018": "43", "PGS000337": "12", "PGS000999": ""}
    section = {s["pgs_id"]: s for t in build_prs_section(merged) for s in t["scores"]}
    assert section["PGS000018"]["percentile"] == "43" and section["PGS000018"]["curated"] is True
    assert section["PGS000999"]["reliable"] is False and section["PGS000999"]["caveat"] == "not scored for this file"


def test_a_requested_score_stands_in_the_section_of_the_module_about_its_trait(tmp_path: Path, monkeypatch) -> None:
    """Anton, 2026-12-25, of intelligence scores in a tab of their own: "Why do not i see prses in intelligence report?" """
    traits = {"thinking": ["EFO_0004337"] * 3 + ["EFO_0011015"], "sleep": ["EFO_0004337", "EFO_1"], "plain": [None]}
    infos = {}
    for name, ids in traits.items():
        lead = tmp_path / f"{name}.parquet"
        pl.DataFrame({"variant_key": [f"rs{i}" for i in range(len(ids))], "trait_efo_id": ids},
                     schema={"variant_key": pl.String, "trait_efo_id": pl.String}).write_parquet(lead)
        infos[name] = ModuleInfo(name=name, repo_id="local", path=str(tmp_path), lead_url=str(lead))
    sections = [{"module_name": n, "pgs_scores": [], "groups": None} for n in ("sleep", "thinking", "plain")]
    sections[1]["pgs_scores"] = [{"pgs_id": "PGS000002", "trait": "declared"}]
    sample = _sample(tmp_path)
    rows = requested_prs_rows(sample, ["PGS000001", "PGS000002", "PGS000003", "PGS000999"], "EUR",
                              lambda n, ids, a: [_scored(i, percentile=43.14) for i in ids if i != "PGS000999"])
    views = requested_score_views(rows, {"PGS000001": ["EFO_0004337"], "PGS000002": ["EFO_0004337"],
                                         "PGS000003": ["EFO_height"], "PGS000999": ["EFO_0004337"]}, "EUR")
    assert place_requested_scores(sections, infos, views) == {"PGS000001", "PGS000002", "PGS000999"}
    assert [s["pgs_id"] for s in sections[1]["pgs_scores"]] == ["PGS000002", "PGS000001", "PGS000999"]
    assert sections[0]["pgs_scores"] == sections[2]["pgs_scores"] == []          # three positions beat one; no trait, no scores
    declared, shown, unscored = sections[1]["pgs_scores"]
    assert declared["trait"] == "declared"                                        # the module's own row is kept
    assert (shown["status"], shown["percentile"], shown["requested"]) == ("assessed", "43", True) and shown["scored"]
    assert (unscored["status"], unscored["reason"]) == ("not_assessed", "not scored for this file")
    assert place_requested_scores(sections, infos, []) == set()


def test_a_failed_request_keeps_its_rows_with_the_reason(tmp_path: Path) -> None:
    def broken(normalized: Path, ids: list[str], ancestry: str) -> list[dict]:
        raise OSError("reference distributions unreachable")

    sample = _sample(tmp_path)
    rows = requested_prs_rows(sample, ["PGS000018"], "AFR", broken)
    assert [(r["pgs_id"], r["percentile"], r["percentile_caveat"]) for r in rows] == [
        ("PGS000018", "", "scoring failed: the score files or reference distributions could not be read")]
    assert not (sample / REQUESTED_PRS_FILENAME).exists()                         # a failure is not cached
    assert requested_prs_rows(sample, [], "AFR", broken) == []


def test_new_reference_distributions_are_scored_again(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """just-prs withdrew PGS000018's distribution on 2026-12-16 without a release; a cached percentile must not
    outlive the distributions it was placed in."""
    cache_dir = tmp_path / "prs_cache"
    monkeypatch.setattr(module_prs, "resolve_cache_dir", lambda: cache_dir)
    sample = _sample(tmp_path)
    calls: list[int] = []
    distributions = cache_dir / module_prs.REFERENCE_DISTRIBUTIONS

    def scorer(normalized: Path, ids: list[str], ancestry: str) -> list[dict]:
        calls.append(1)
        distributions.parent.mkdir(parents=True, exist_ok=True)
        distributions.write_bytes(b"v1")                                          # the first scoring pulls them
        return [_scored(i) for i in ids]

    declared = declared_scores(_pgs([CAD]))
    scored_rows(sample, "coronary", declared, "EUR", scorer)
    scored_rows(sample, "coronary", declared, "EUR", scorer)
    assert len(calls) == 1                                                       # the pull itself is no change
    distributions.write_bytes(b"version two")                                    # just-prs publishes new ones
    scored_rows(sample, "coronary", declared, "EUR", scorer)
    assert len(calls) == 2


@pytest.mark.parametrize("codes, words", [
    ("EUR", "people of European ancestry"), (["EUR"], "people of European ancestry"),
    (["EUR", "AFR", "EAS"], "people of European, African and East Asian ancestry"),
    (["multi"], "people of several ancestries"), ([], ""), (None, ""), ("Finnish", "people of Finnish ancestry"),
])
def test_a_reference_group_is_named_in_words(codes, words) -> None:
    assert module_prs.ancestry_people(codes) == words


def test_a_score_carries_the_modules_note_and_its_rating_only_when_assessed() -> None:
    declared = module_prs.declared_scores(pl.DataFrame({
        "pgs_id": ["PGS000001", "PGS000002"], "trait_efo_id": ["EFO_1", "EFO_2"],
        "note": ["Tested in 9,320 Europeans", None]}))
    scored = [{"pgs_id": "PGS000001", "percentile": 94.6, "quality_label": "Moderate"},
              {"pgs_id": "PGS000002", "percentile": None, "quality_label": "Moderate"}]
    first, second = module_prs.module_prs_view(declared, scored, "EUR")
    assert first["note"] == "Tested in 9,320 Europeans" and first["trait_efo_ids"] == ["EFO_1"]
    assert first["quality_text"].startswith("Moderate: ") and second["note"] == "" == second["quality_text"]
    assert module_prs.quality_text("Untold") == "Untold" and module_prs.quality_text(None) == ""


@pytest.mark.parametrize("written, said", [
    ("higher score = more LDL cholesterol level", 'A higher score means a higher LDL ("bad") cholesterol level'),
    ("higher score = less HDL cholesterol level (as the deposited weights are oriented)",
     'A higher score means a lower HDL ("good") cholesterol level (as the deposited weights are oriented)'),
    ("higher score = more risk of type 2 diabetes", "A higher score means a higher risk of type 2 diabetes"),
    ("higher score = less likelihood of thinness", "A higher score means a lower chance of thinness"),
    ("higher score = more standing height (adult)", "A higher score means more standing height (adult)"),
    ("happier", "happier"),
])
def test_a_curated_reading_is_a_sentence_and_keeps_its_direction(written: str, said: str) -> None:
    assert module_prs.score_meaning(written) == said


@pytest.mark.parametrize("covariates, opens, says", [
    ("age, sex, UKB array type, Genotype PCs", "Not known for the score alone", "each person's age and sex"),
    ("Sex,birthYear,genotyping.array,PC1", "Not known for the score alone", "each person's age and sex"),
    ("sex", "Not known for the score alone", "each person's sex."),
    ("PC1-10", "Not known for the score alone", "other facts about each person"),       # "PC1-10" is neither
    (None, "High: ", "does not say whether"), ("0", "High: ", "does not say whether"), ("-", "High: ", "does not say whether"),
])
def test_a_high_rating_says_what_else_the_published_test_used(tmp_path, monkeypatch, covariates, opens, says) -> None:
    """Glaucoma's PGS001322 read "a published test shows it separates people well" on a test that also used age and
    sex (0.70; 0.60 without them): the module seat, 2026-12-25."""
    monkeypatch.setattr(module_prs, "resolve_cache_dir", lambda: tmp_path)
    assert module_prs.published_tests() is None                                  # no table: not a failure
    table = tmp_path / module_prs.BEST_PERFORMANCE
    table.parent.mkdir(parents=True)
    pl.DataFrame({"pgs_id": ["PGS000001"], "covariates": [covariates], "auroc_estimate": [0.7]},
                 schema={"pgs_id": pl.String, "covariates": pl.String, "auroc_estimate": pl.Float64}
                 ).write_parquet(table)
    declared = module_prs.declared_scores(pl.DataFrame({"pgs_id": ["PGS000001"], "trait_efo_id": ["EFO_1"]}))
    [row] = module_prs.module_prs_view(declared, [{"pgs_id": "PGS000001", "percentile": 60.0, "quality_label": "High"}],
                                       "EUR", tests=module_prs.published_tests())
    assert row["quality_text"].startswith(opens) and says in row["quality_text"]


@pytest.mark.parametrize("test, opens", [
    (None, "Moderate: a middle rating"),                                  # no table on this machine: every reason named
    ({}, "Not rated: "), ({"auroc": None, "covariates": "age, sex"}, "Not rated: "),
    ({"auroc": 0.55}, "Weak: "), ({"auroc": 0.65}, "Moderate: enough"), ({"auroc": 0.8}, "Moderate: a published test"),
])
def test_a_moderate_rating_says_which_of_its_reasons_holds(test, opens) -> None:
    """The five intelligence scores have a published test whose record gives no AUROC: "Moderate" read as fairly good
    (just-dna-curation's lead, 2026-12-25)."""
    assert module_prs.quality_text("Moderate", test).startswith(opens)
