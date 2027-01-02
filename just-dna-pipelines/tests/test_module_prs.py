"""A module's own polygenic scores (`pgs.parquet`), scored for the sample and shown in its section (RM16).

Anton, 2026-12-16: "do we already have support to show PRS results in the modules together with SNP-s?". The
scorer is injected: just-prs's own scoring is exercised by just-prs and by the web UI's PRS tab; what is ours is
which ids are scored, the cache, and what the module's floor, training ancestry and research tier do to a row.
"""

import json
from pathlib import Path
from types import SimpleNamespace

import polars as pl
import pytest

from just_prs.models import PercentileResult
from just_prs.prs import prepare_reference_universe

from just_dna_pipelines.annotation import module_prs, restoration
from just_dna_pipelines.annotation.module_prs import (
    MODULE_PRS_DIRNAME,
    REQUESTED_PRS_FILENAME,
    declared_scores,
    module_prs_for_report,
    module_prs_view,
    requested_prs_rows,
    requested_score_views,
    saved_requested_rows,
    scored_rows,
)
from just_dna_pipelines.annotation.hf_modules import ModuleInfo
from just_dna_pipelines.annotation.report_logic import build_prs_section, merge_prs_rows, place_requested_scores
from just_dna_pipelines.prs_files import PRS_CHUNK_SIZE_ENV, PRS_SCORES_DIRNAME, SUPERPOPULATIONS, ScoreBasis, normalize_pgs_ids, prs_chunk_size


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


def test_a_comparison_reads_the_scores_a_run_asked_for_as_saved(tmp_path: Path) -> None:
    """69 scores asked for with `--pgs` stood in each person's report and in no column of the comparison (2027-01-02)."""
    sample = _sample(tmp_path)
    assert saved_requested_rows(sample) == []
    asked = ["PGS000018", "PGS000020", "PGS000999"]
    rows = requested_prs_rows(sample, asked, "EUR", lambda n, ids, a: [_scored(i) for i in ids if i != "PGS000999"])
    before = (sample / REQUESTED_PRS_FILENAME).read_bytes()
    assert saved_requested_rows(sample) == [r for r in rows if r["pgs_id"] != "PGS000999"]
    assert (sample / REQUESTED_PRS_FILENAME).read_bytes() == before
    next(sample.rglob("PGS000020.json")).unlink()                                 # removed by the person: stays out
    assert [r["pgs_id"] for r in saved_requested_rows(sample)] == ["PGS000018"]
    pl.DataFrame({"chrom": ["1", "2"], "start": [1, 2]}).write_parquet(sample / "user_vcf_normalized.parquet")
    again: list[list[str]] = []                                                   # the genome was read again since
    def scorer(normalized: Path, ids: list[str], ancestry: str) -> list[dict]:
        again.append(list(ids))
        return [_scored(i) for i in ids]
    assert [r["pgs_id"] for r in saved_requested_rows(sample, "EUR", scorer)] == ["PGS000018"]
    assert [r["pgs_id"] for r in saved_requested_rows(sample, "EUR", scorer)] == ["PGS000018"]
    assert again == [["PGS000018"]]                                               # once, and never the removed one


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


@pytest.mark.parametrize("name", [module_prs.REFERENCE_DISTRIBUTIONS, module_prs.PANEL_ROWS])
def test_new_reference_tables_are_scored_again(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: Path) -> None:
    """just-prs withdrew PGS000018's distribution on 2026-12-16 without a release; a cached percentile must not
    outlive the distributions it was placed in, nor the list of rows they counted."""
    cache_dir = tmp_path / "prs_cache"
    monkeypatch.setattr(module_prs, "resolve_cache_dir", lambda: cache_dir)
    sample = _sample(tmp_path)
    calls: list[int] = []
    distributions = cache_dir / name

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
    ("higher score = more fluid intelligence score",
     'A higher score went with a higher reasoning test score ("fluid intelligence") in the people studied'),
    ("higher score = more fluid intelligence score (number of correct answers)",
     'A higher score went with a higher reasoning test score (number of correct answers) in the people studied'),
    ("higher score = less pain score", "A higher score went with a lower pain score in the people studied"),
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


# --- a file that is not a whole genome (docs/EXOMES.md) --------------------------------------------------------


class _JustPrs:
    """just-prs as it answered nine public exomes (2026-12-24): asked to read missing positions as the reference
    it reports nearly every variant of a score matched and gives a confident percentile; asked not to, it
    reports the share the file really holds. Records how it was asked."""

    def __init__(self, held: float) -> None:
        self.held = held
        self.restored: list[object] = []

    def __call__(self, cache_dir: object = None) -> "_JustPrs":
        return self

    def compute_prs_batch(self, path: Path, ids: list[str], **how: object) -> SimpleNamespace:
        self.restored.append(how["reference_restoration"])
        rate = 0.9994 if how["reference_restoration"] else self.held
        return SimpleNamespace(outcomes=[], results=[
            SimpleNamespace(pgs_id=i, match_rate=rate, variants_matched=round(rate * 1_000_000),
                            variants_total=1_000_000, score=-0.38) for i in ids])

    def prepare_reference_universe(self, genome_build: str) -> None:
        return None     # just-prs without its reference table

    def best_performance(self) -> pl.LazyFrame:
        return pl.LazyFrame()

    def score_direction(self, pgs_id: str) -> dict:
        return {}

    def enrich(self, result: SimpleNamespace, catalog: object, best: object, **how: object) -> SimpleNamespace:
        return SimpleNamespace(
            percentile=98.55, percentile_reliable=True, percentile_caveat="", reference_panel_ancestry="EUR",
            trait_reported="Trait", trait="", z_score=2.2, quality_label="High", synthetic_quality=None,
            weight_mass_coverage=result.match_rate, concept_label="", trait_efo="",
            **{f"pct_{code}": 90.0 for code in SUPERPOPULATIONS})


def _callset(folder: Path, sites: int, spacing: int) -> Path:
    """A normalized file of `sites` calls, `spacing` bases apart, over chromosomes 1 to 4."""
    folder.mkdir(parents=True)
    per = sites // 4
    pl.DataFrame({"chrom": [str(c) for c in range(1, 5) for _ in range(per)],
                  "start": [1 + i * spacing for _ in range(4) for i in range(per)]},
                 schema={"chrom": pl.String, "start": pl.UInt32}).write_parquet(folder / "user_vcf_normalized.parquet")
    return folder / "user_vcf_normalized.parquet"


@pytest.fixture
def just_prs(monkeypatch: pytest.MonkeyPatch) -> _JustPrs:
    fake = _JustPrs(held=0.013)
    monkeypatch.setattr(module_prs, "PRSCatalog", fake)
    monkeypatch.setattr(module_prs, "enrich_prs_result", fake.enrich)
    # A whole genome at the test's scale: 8,000 calls a kilobase apart (the real floor is a million).
    monkeypatch.setattr(restoration, "MIN_WGS_SITES", 5_000)
    return fake


def test_an_exome_is_scored_on_the_positions_it_has_and_gets_no_percentile(tmp_path: Path, just_prs: _JustPrs) -> None:
    """Nine public exomes were each told where they sit among a reference group on genome-wide scores, 99.9 % of
    a score 'matched', because every position the exome never sequenced was read as the reference genome's."""
    exome = _callset(tmp_path / "exome", sites=800, spacing=1_000)
    scope, why = module_prs.callset_scope(exome)
    assert str(scope) == "targeted" and "800" in why
    assert module_prs.partial_file(exome) == "targeted" and not module_prs.restores_reference(exome)
    row, = module_prs.just_prs_scorer(exome, ["PGS000018"], "EUR")
    assert just_prs.restored == [False]                     # a missing position was not read as the reference
    assert row["match_rate"] == 0.013
    assert (row["percentile"], row["z_score"], row["score"], row["percentile_reliable"]) == (None, None, None, False)
    assert row[module_prs.PARTIAL_SCORE_KEY] == -0.38 and all(row[f"pct_{c}"] is None for c in SUPERPOPULATIONS)
    assert row["percentile_caveat"].startswith(
        "This file is not a whole genome (an exome or a panel), and holds 1% of this score's variants.")
    assert "no percentile is given under 90%" in row["percentile_caveat"]
    # Every view says why instead of a number: the module's own table, and the report's score section.
    view, = module_prs_view(declared_scores(_pgs([{**CAD, "match_rate_floor": None}])), [row], "EUR")
    assert (view["status"], view["percentile"]) == ("not_assessed", "")
    assert "not a whole genome" in view["reason"]
    # Rows saved before the rule (the PRS tab's, an older cache) are judged where they are read, by the same rule.
    saved = {"pgs_id": "PGS000018", "percentile": 98.55, "score": -0.38, "match_rate": 0.9994,
             "variants_matched": 13_000, "variants_total": 1_000_000}
    read, = module_prs.chip_rows(exome.parent, [saved])
    assert read["percentile"] is None and "not a whole genome" in read["percentile_caveat"]


def test_a_whole_genome_is_scored_as_before(tmp_path: Path, just_prs: _JustPrs) -> None:
    genome = _callset(tmp_path / "genome", sites=8_000, spacing=1_000)
    assert str(module_prs.callset_scope(genome)[0]) == "wgs"
    assert module_prs.partial_file(genome) == "" and module_prs.restores_reference(genome)
    row, = module_prs.just_prs_scorer(genome, ["PGS000018"], "EUR")
    assert just_prs.restored == [True]
    assert (row["percentile"], row["score"], row["z_score"]) == (98.55, -0.38, 2.2)
    assert module_prs.PARTIAL_SCORE_KEY not in row and row["percentile_caveat"] == ""
    assert module_prs.chip_rows(genome.parent, [row]) == [row]


class _OwnFrequencies(_JustPrs):
    """just-prs on a scoring file that carries allele frequencies: it answers from those, whatever group was asked
    for (PGS000056 on Anton's genome: 48.62, where its own curve of the Europeans and PLINK2 both say 91.6)."""

    def __init__(self, curve: bool) -> None:
        super().__init__(held=0.013)
        self.curve = curve

    def compute_prs_batch(self, path: Path, ids: list[str], **how: object) -> SimpleNamespace:
        batch = super().compute_prs_batch(path, ids, **how)
        for result in batch.results:
            result.__dict__.update(percentile=48.62, percentile_method="theoretical", weight_mass_coverage=1.0,
                                   karyotype=None, x_coding=None, panel_score=0.21)
        return batch

    def percentile_full(self, score: float, pgs_id: str, ancestry: str, **how: object) -> PercentileResult:
        assert how["panel_score"] == 0.21     # the sum over the rows the curve counted, never the whole score
        if not self.curve:
            return PercentileResult(method="unavailable")
        return PercentileResult(percentile={"EUR": 91.6, "AFR": 100.0}[ancestry], method="reference_panel",
                                z_score=1.38, ancestry=ancestry)

    def enrich(self, result: SimpleNamespace, catalog: object, best: object, **how: object) -> SimpleNamespace:
        row = super().enrich(result, catalog, best, **how)
        row.__dict__.update(percentile=48.62, z_score=-0.03, reference_panel_ancestry=None)
        return row


@pytest.mark.parametrize(("curve", "ancestry", "percentile", "z"), [
    (True, "EUR", 91.6, 1.38), (True, "AFR", 100.0, 1.38),
    (False, "EUR", 48.62, -0.03),       # no curve: just-prs's own answer stays
])
def test_a_percentile_is_among_the_group_the_row_names(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, curve: bool,
                                                       ancestry: str, percentile: float, z: float) -> None:
    fake = _OwnFrequencies(curve)
    monkeypatch.setattr(module_prs, "PRSCatalog", fake)
    monkeypatch.setattr(module_prs, "enrich_prs_result", fake.enrich)
    monkeypatch.setattr(module_prs, "partial_file", lambda normalized: "")
    row, = module_prs.just_prs_scorer(_callset(tmp_path / "genome", sites=8, spacing=1_000), ["PGS000056"], ancestry)
    assert (row["percentile"], row["z_score"]) == (percentile, z)
    assert row["reference_panel_ancestry"] == (ancestry if curve else "")
    assert ("allele frequencies" in row["percentile_caveat"]) is not curve


_READINGS = {"chrom": pl.String, "start": pl.UInt32, "end": pl.UInt32, "ref": pl.String, "alt": pl.String, "GT": pl.String}
_ASIDE = [  # position, FILTER, GT, and how a score counts it (None: absent, so read as the reference)
    (100, "PASS", "0/1", "0/1"), (200, "PASS", "1/1", "1/1"), (300, ".", "1|2", "1|2"), (400, "RefCall", "./.", None),
    (500, "RefCall", "0/0", None), (600, "LowQual", "0/1", None), (700, "PASS", None, None),
    (900, "PASS", "0/1", None),    # the normalized file holds a reading here
]
_HELD = {900: "1/1", 950: "0/1"}


def _sample_with_set_aside_calls(folder: Path) -> Path:
    normalized = folder / "user_vcf_normalized.parquet"
    pl.DataFrame([("1", at, at, "A", "G", gt) for at, gt in _HELD.items()], orient="row", schema=_READINGS
                 ).write_parquet(normalized)
    pl.DataFrame([("1", at, at, "A", "G", gt, 12.0, word) for at, word, gt, _ in _ASIDE], orient="row",
                 schema=_READINGS | {"qual": pl.Float64, "filter": pl.String}
                 ).write_parquet(folder / restoration.FILTERED_OUT_CALLS_NAME)
    return normalized


def _read(lf: pl.LazyFrame) -> dict[int, str]:
    frame = lf.collect()
    assert frame["pos"].is_unique().all()
    return dict(frame.select("pos", "GT").iter_rows())


def test_the_calls_the_quality_filter_set_aside_are_scored_as_the_caller_wrote_them(tmp_path: Path) -> None:
    normalized = _sample_with_set_aside_calls(tmp_path)
    assert _read(module_prs._genotypes(normalized)) == _HELD | {at: gt for at, _, _, gt in _ASIDE if gt}
    (tmp_path / restoration.FILTERED_OUT_CALLS_NAME).unlink()       # a sample from before the record
    assert _read(module_prs._genotypes(normalized)) == _HELD


def test_a_score_runs_over_the_places_the_comparison_group_has(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """PGS000081 on the maintainer's public genome: two of 14 places are not in the 1000 Genomes panel, so its curve
    leaves them out; counted for the reader alone they moved the 62nd percentile to the 99th."""
    monkeypatch.setenv("JUST_DNA_PIPELINES_CACHE_DIR", str(tmp_path / "cache"))
    table = tmp_path / "reference_allele_universe.parquet"
    pl.DataFrame([("GRCh38", "1", 100, "A", "panel"), ("GRCh38", "1", 200, "A", "fasta"),
                  ("GRCh38", "1", 950, "A", "unresolved"), ("GRCh38", "1", 990, "A", "panel")], orient="row",
                 schema=["genome_build", "chrom", "pos", "ref", "ref_source"]).write_parquet(table)
    catalog = SimpleNamespace(prepare_reference_universe=lambda build: prepare_reference_universe(table, genome_build=build))
    for _ in range(2):      # cut once, then read
        assert module_prs.panel_places(catalog).frame.collect()["pos"].to_list() == [100, 990]
    assert len(list((tmp_path / "cache").rglob("*.parquet"))) == 1 and not list((tmp_path / "cache").rglob("*.tmp"))
    kept = _read(module_prs._genotypes(_sample_with_set_aside_calls(tmp_path), module_prs._off_panel(catalog)))
    assert kept == {100: "0/1", 300: "1|2", 900: "1/1"}


def _reference_tables(folder: Path) -> SimpleNamespace:
    """just-prs's table of reference letters: two places of the panel, two it lacks; and the catalog that reads it."""
    table = folder / "reference_allele_universe.parquet"
    pl.DataFrame([("GRCh38", "1", 100, "A", "panel"), ("GRCh38", "1", 200, "A", "fasta"),
                  ("GRCh38", "1", 950, "A", "unresolved"), ("GRCh38", "1", 990, "A", "panel")], orient="row",
                 schema=["genome_build", "chrom", "pos", "ref", "ref_source"]).write_parquet(table)
    return SimpleNamespace(prepare_reference_universe=lambda build: prepare_reference_universe(table, genome_build=build))


@pytest.mark.parametrize("restores", [True, False])
@pytest.mark.parametrize("published", [True, False])
def test_the_places_the_panel_lacks_are_left_out_unless_just_prs_does_it(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, published: bool, restores: bool) -> None:
    """`panel_score` needs both the table of counted rows and reference restoration. Where either is missing the whole
    sum is placed, so the places the curve never counted must be out of it (PGS000081: the 62nd, else the 99th)."""
    monkeypatch.setenv("JUST_DNA_PIPELINES_CACHE_DIR", str(tmp_path / "cache"))
    catalog = _reference_tables(tmp_path)
    if published:
        pl.DataFrame({"pgs_id": ["PGS000081"]}).write_parquet(tmp_path / module_prs.PANEL_ROWS.name)
    universe, off_panel = module_prs.rows_the_curve_counted(catalog, restores)
    places = None if universe is None else universe.frame.collect()["pos"].to_list()
    read = set(_read(module_prs._genotypes(_sample_with_set_aside_calls(tmp_path), off_panel)))
    if published and restores:
        assert universe.panel_rows_path is not None and places == [100, 200, 950, 990] and {200, 950} & read
    else:
        assert places == ([100, 990] if restores else None) and not {200, 950} & read


def test_the_table_of_counted_rows_is_fetched_before_saved_scores_are_read(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Only scoring fetched it, so a person whose scores were all saved kept the percentiles from before it."""
    cache_dir = tmp_path / "prs_cache"
    monkeypatch.setattr(module_prs, "resolve_cache_dir", lambda: cache_dir)
    monkeypatch.setattr(module_prs, "_panel_rows_asked", {})
    published: list[int] = []
    asked: list[int] = []

    def ensure(folder: Path, build: str) -> None:
        asked.append(1)
        if published:
            (folder / module_prs.PANEL_ROWS.name).write_bytes(b"rows")

    monkeypatch.setattr(module_prs, "ensure_panel_rows", ensure)
    sample, scored = _sample(tmp_path), []

    def scorer(normalized: Path, ids: list[str], ancestry: str) -> list[dict]:
        scored.extend(ids)
        return [_scored(i) for i in ids]

    ids = ["PGS000018"]
    for _ in range(2):
        module_prs.score_ids_cached(sample, ids, "EUR", scorer)
    assert scored == ids and len(asked) == 1     # saved, and a missing table is not asked for at every read
    published.append(1)
    module_prs._panel_rows_asked.clear()         # the next process, or an hour later
    module_prs.score_ids_cached(sample, ids, "EUR", scorer)
    assert scored == ids * 2
    module_prs.score_ids_cached(sample, ids, "EUR", scorer)
    assert scored == ids * 2


def _facet_beside(normalized: Path, **record: object) -> None:
    (normalized.parent / restoration.VCF_FACET_NAME).write_text(json.dumps({"assembly_label": "GRCh38", **record}), encoding="utf-8")


def test_a_lifted_whole_genome_keeps_its_percentile_and_says_it_is_approximate(tmp_path: Path, just_prs: _JustPrs) -> None:
    """A whole genome lifted from GRCh37 is still scored with missing positions read as the reference, though a
    position the lift could not carry is absent without being reference (the app's own restoration refuses such
    a file). Measured on one person's GRCh37 and GRCh38 files, the percentile moved by a median of 5.6 points:
    withholding it would leave every GRCh37 file without one, so it is kept and marked. Before, the row said
    nothing: `percentile_reliable` True and no caveat."""
    genome = _callset(tmp_path / "genome", sites=8_000, spacing=1_000)
    _facet_beside(genome, lifted_from="GRCh37")
    assert module_prs.partial_file(genome) == "" and module_prs.restores_reference(genome), "the one verdict is unchanged"
    assert module_prs.lifted_from(genome) == "GRCh37"
    row, = module_prs.just_prs_scorer(genome, ["PGS000018"], "EUR")
    assert just_prs.restored == [True]
    assert (row["percentile"], row["score"], row["z_score"]) == (98.55, -0.38, 2.2), "nothing is withheld"
    assert row["percentile_reliable"] is False
    assert row["percentile_caveat"].startswith("Approximate: this file was converted from the older reference genome (GRCh37)")
    assert "read as the reference" in row["percentile_caveat"]
    # The report's views show the sentence beside the number.
    view, = module_prs_view(declared_scores(_pgs([{**CAD, "match_rate_floor": None}])), [row], "EUR")
    assert view["status"] == "assessed" and view["percentile"] and "converted from the older reference" in view["caveat"]
    # Rows saved before the rule are marked where they are read, once.
    saved = {"pgs_id": "PGS000018", "percentile": 98.55, "score": -0.38, "match_rate": 0.9994, "percentile_reliable": True,
             "percentile_caveat": "", "variants_matched": 999_400, "variants_total": 1_000_000}
    read, = module_prs.chip_rows(genome.parent, [saved])
    assert read["percentile"] == 98.55 and read["percentile_caveat"].count("converted from the older reference") == 1
    assert module_prs.chip_rows(genome.parent, [read]) == [read]
    # A row with no percentile gets no sentence about one, and its own reason stays.
    bare, = module_prs.chip_rows(genome.parent, [{**saved, "percentile": None, "percentile_caveat": "no reference distribution"}])
    assert bare["percentile_caveat"] == "no reference distribution"


@pytest.mark.parametrize("record", [{}, {"lifted_from": None}, {"lifted_from": ""}])
def test_a_genome_that_was_not_lifted_carries_no_such_caveat(tmp_path: Path, just_prs: _JustPrs, record: dict) -> None:
    genome = _callset(tmp_path / "genome", sites=8_000, spacing=1_000)
    _facet_beside(genome, **record)
    row, = module_prs.just_prs_scorer(genome, ["PGS000018"], "EUR")
    assert module_prs.lifted_from(genome) == "" and row["percentile_caveat"] == "" and row["percentile_reliable"] is True


@pytest.mark.parametrize(("held", "shown"), [(0.013, False), (0.49, False), (0.89, False), (0.9, True), (0.93, True)])
def test_an_exome_and_a_chip_are_judged_by_one_rule(tmp_path: Path, just_prs: _JustPrs, held: float,
                                                    shown: bool) -> None:
    """One verdict per sample and one bound for the percentile (`CHIP_PERCENTILE_MIN_MATCH`), whichever kind of
    partial file it is: the same scored row gets the same answer as an exome and as a chip, in its own words."""
    just_prs.held = held
    exome = _callset(tmp_path / "exome", sites=800, spacing=1_000)
    row, = module_prs.just_prs_scorer(exome, ["PGS000001"], "EUR")
    assert just_prs.restored == [False]
    assert (row["percentile"] == 98.55) is shown and (row["score"] == -0.38) is shown
    assert row["percentile_reliable"] is False and "not a whole genome" in row["percentile_caveat"]
    raw = {"pgs_id": "PGS000001", "percentile": 98.55, "score": -0.38, "z_score": 2.2, "percentile_reliable": True,
           "percentile_caveat": "", "variants_matched": round(held * 1_000_000), "variants_total": 1_000_000}
    as_chip, as_exome = module_prs.chip_percentile(raw), module_prs.chip_percentile(raw, "targeted")
    assert (as_chip["percentile"], as_chip["score"]) == (as_exome["percentile"], as_exome["score"])
    assert (as_chip["percentile"] == 98.55) is shown
    assert "genotyping chip" in as_chip["percentile_caveat"] and "genotyping chip" not in as_exome["percentile_caveat"]



# --- Scoring in bounded chunks (Anton, 2026-12-25: never "hundreds of PRS-es together") -----------------------


def _ids(count: int) -> list[str]:
    return [f"PGS{n:06d}" for n in range(1, count + 1)]


def _sample_named(tmp_path: Path, name: str) -> Path:
    (tmp_path / name).mkdir()
    return _sample(tmp_path / name)


class _Recording:
    """Scores every id it is given, remembering each call; `fail_on` (1-based call numbers) raise instead."""

    def __init__(self, fail_on: tuple[int, ...] = (), error: BaseException | None = None) -> None:
        self.calls: list[list[str]] = []
        self.fail_on = fail_on
        self.error = error or OSError("scoring file unreachable")

    def __call__(self, normalized: Path, ids: list[str], ancestry: str) -> list[dict]:
        self.calls.append(list(ids))
        if len(self.calls) in self.fail_on:
            raise self.error
        return [_scored(i) for i in ids]


def test_ids_are_scored_in_chunks_of_the_set_size_and_progress_follows_each(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    sample, ids, scorer = _sample(tmp_path), _ids(45), _Recording()
    progress: list[tuple[int, int]] = []
    scored = module_prs.score_ids_cached(sample, ids, "EUR", scorer, on_progress=lambda d, t: progress.append((d, t)))
    assert scorer.calls == [ids[:20], ids[20:40], ids[40:]]                      # the default: 20 a chunk
    assert [i for call in scorer.calls for i in call] == ids                     # every id once, in order
    assert progress == [(0, 45), (20, 45), (40, 45), (45, 45)]
    assert list(scored.rows) == ids and scored.unscored == {}

    monkeypatch.setenv(PRS_CHUNK_SIZE_ENV, "7")
    other = _Recording()
    (sample / "user_vcf_normalized.parquet").write_bytes(b"another file")        # nothing cached for it
    module_prs.score_ids_cached(sample, ids, "EUR", other)
    assert [len(call) for call in other.calls] == [7, 7, 7, 7, 7, 7, 3]
    assert prs_chunk_size() == 7


@pytest.mark.parametrize("raw, size", [("", 20), ("1", 1), ("0", 1), ("-3", 20), ("big", 20), (" 50 ", 50)])
def test_the_chunk_size_is_read_from_the_setting(monkeypatch: pytest.MonkeyPatch, raw: str, size: int) -> None:
    monkeypatch.setenv(PRS_CHUNK_SIZE_ENV, raw)
    assert prs_chunk_size() == size


def test_a_chunk_that_fails_costs_only_its_own_ids_and_the_next_run_scores_just_those(tmp_path: Path) -> None:
    sample, ids = _sample(tmp_path), _ids(45)
    scorer = _Recording(fail_on=(2,))
    progress: list[tuple[int, int]] = []
    scored = module_prs.score_ids_cached(sample, ids, "EUR", scorer, on_progress=lambda d, t: progress.append((d, t)))
    assert len(scorer.calls) == 3                                                # the chunk after the failure ran
    assert list(scored.rows) == ids[:20] + ids[40:]
    assert scored.failed == {i: "OSError: scoring file unreachable" for i in ids[20:40]}
    assert scored.unscored == {}                                                 # the scorer refused none of them
    assert progress[-1] == (45, 45)                                              # every id is settled, scored or not
    cached = {p.stem for p in (sample / PRS_SCORES_DIRNAME).glob("*.json")}
    assert cached == set(ids[:20] + ids[40:])                                    # a failure is never cached

    again = _Recording()
    resumed = module_prs.score_ids_cached(sample, ids, "EUR", again)
    assert again.calls == [ids[20:40]]                                           # only what was lost
    assert list(resumed.rows) == ids and resumed.unscored == {} == resumed.failed


def test_a_run_stopped_between_chunks_keeps_the_chunks_it_finished(tmp_path: Path) -> None:
    """The worker killed mid-job (a cancel, the machine going down): `SystemExit` stands in for it."""
    sample, ids = _sample(tmp_path), _ids(45)
    with pytest.raises(SystemExit):
        module_prs.score_ids_cached(sample, ids, "EUR", _Recording(fail_on=(3,), error=SystemExit(1)))
    assert {p.stem for p in (sample / PRS_SCORES_DIRNAME).glob("*.json")} == set(ids[:40])
    again = _Recording()
    assert list(module_prs.score_ids_cached(sample, ids, "EUR", again).rows) == ids
    assert again.calls == [ids[40:]]


def test_when_the_first_chunk_fails_the_rest_are_not_tried_and_cached_scores_are_kept(tmp_path: Path) -> None:
    sample, ids = _sample(tmp_path), _ids(45)
    module_prs.score_ids_cached(sample, ids[:3], "EUR", _Recording())            # three scored on an earlier day
    scorer = _Recording(fail_on=(1,))
    progress: list[tuple[int, int]] = []
    scored = module_prs.score_ids_cached(sample, ids, "EUR", scorer, on_progress=lambda d, t: progress.append((d, t)))
    assert scorer.calls == [ids[3:23]]                                           # nothing works: do not go on
    assert list(scored.rows) == ids[:3]                                          # what was cached is not lost
    assert scored.failed == {i: "OSError: scoring file unreachable" for i in ids[3:]} and scored.unscored == {}
    assert progress == [(3, 45), (45, 45)]


def test_a_score_lost_to_a_failed_chunk_says_scoring_failed_never_that_the_file_lacks_it(tmp_path: Path) -> None:
    """The review of 2026-12-25: with chunk 2 raising ConnectionError its ids read "not scored for this file", the
    words that once sent a reviewer looking at the sample."""
    sample, ids = _sample(tmp_path), _ids(45)
    lost = "scoring failed: the score files or reference distributions could not be read"
    pgs = _pgs([{**CAD, "pgs_id": i} for i in ids])
    shown = module_prs_for_report(sample, "big_panel", pgs, "EUR",
                                  _Recording(fail_on=(2,), error=ConnectionError("reset by peer")))
    assert [r["reason"] for r in shown] == [""] * 20 + [lost] * 20 + [""] * 5
    assert [r["status"] for r in shown] == ["assessed"] * 20 + ["not_assessed"] * 20 + ["assessed"] * 5

    asked = _sample_named(tmp_path, "asked")
    rows = requested_prs_rows(asked, ids, "EUR", _Recording(fail_on=(2,), error=ConnectionError("reset by peer")))
    assert [r["percentile_caveat"] for r in rows[20:40]] == [lost] * 20
    assert all(r["percentile"] == "82" for r in rows[:20] + rows[40:])
    assert not (asked / REQUESTED_PRS_FILENAME).exists()

    # The scorer's own refusal is another thing, and keeps its words.
    refused = _sample_named(tmp_path, "refused")
    rows = requested_prs_rows(refused, ids[:2], "EUR", lambda path, asked_ids, ancestry: [
        _scored(ids[0]), {"pgs_id": ids[1], module_prs.UNSCORED_KEY: "no scoring file"}])
    assert [r["percentile_caveat"] for r in rows] == ["", "not scored for this file"]

    # A first chunk that fails does not make failures of the scores already cached.
    again = requested_prs_rows(asked, ids, "EUR", _Recording(fail_on=(1,)))
    assert [r["percentile"] for r in again[:20] + again[40:]] == ["82"] * 25
    assert [r["percentile_caveat"] for r in again[20:40]] == [lost] * 20


def test_a_modules_own_scores_and_a_runs_requested_ones_take_the_chunked_path(tmp_path: Path) -> None:
    sample, ids = _sample(tmp_path), _ids(45)
    declared = declared_scores(_pgs([{**CAD, "pgs_id": i} for i in ids]))
    scorer = _Recording()
    rows = scored_rows(sample, "big_panel", declared, "EUR", scorer)
    assert [len(call) for call in scorer.calls] == [20, 20, 5]
    assert rows == [_scored(i) for i in ids]                                     # the rows the scorer gave, unchanged
    assert scored_rows(sample, "big_panel", declared, "EUR", scorer) == rows and len(scorer.calls) == 3

    requested = _Recording()
    asked = _ids(50)                                                             # 45 of them scored just above
    shown = requested_prs_rows(sample, asked, "EUR", requested)
    assert requested.calls == [asked[45:]]                                       # one cache for every path
    assert [r["pgs_id"] for r in shown] == asked

    (tmp_path / "second").mkdir()
    interrupted = _sample(tmp_path / "second")
    stopped = module_prs_for_report(interrupted, "big_panel", _pgs([{**CAD, "pgs_id": i} for i in ids]), "EUR",
                                    _Recording(fail_on=(2,)))
    assert [r["status"] for r in stopped] == ["assessed"] * 20 + ["not_assessed"] * 20 + ["assessed"] * 5
    assert {r["reason"] for r in stopped[20:40]} == {
        "scoring failed: the score files or reference distributions could not be read"}
    assert not (interrupted / MODULE_PRS_DIRNAME / "big_panel.json").exists()    # an error is not the last word
    retry = _Recording()
    whole = module_prs_for_report(interrupted, "big_panel", _pgs([{**CAD, "pgs_id": i} for i in ids]), "EUR", retry)
    assert retry.calls == [ids[20:40]] and [r["status"] for r in whole] == ["assessed"] * 45
    assert (interrupted / MODULE_PRS_DIRNAME / "big_panel.json").exists()


def test_the_partial_file_verdict_is_measured_once_per_file_however_often_it_is_asked(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The measurement reads every distinct position of the parquet; chunked scoring asks once per chunk."""
    sample = _sample(tmp_path)
    normalized = sample / "user_vcf_normalized.parquet"
    measured: list[Path] = []
    real = module_prs.callset_scope
    monkeypatch.setattr(module_prs, "callset_scope", lambda path: measured.append(path) or real(path))
    module_prs._measured_partial_file.cache_clear()
    answers = {module_prs.partial_file(normalized) for _ in range(5)}
    assert answers == {"targeted"} and measured == [normalized]                  # one position is no whole genome
    assert not module_prs.restores_reference(normalized) and len(measured) == 1
    pl.DataFrame({"chrom": ["1", "2"], "start": [1, 2]}).write_parquet(normalized)   # the file changed: measured again
    assert module_prs.partial_file(normalized) == "targeted" and len(measured) == 2


def test_another_reading_of_the_scores_has_a_folder_of_its_own_and_never_touches_the_default(tmp_path: Path) -> None:
    """The old PRS tab's two choices: the reference group, and whether a whole genome's missing positions count."""
    sample, ids, scorer = _sample(tmp_path), _ids(2), _Recording()
    module_prs.score_ids_cached(sample, ids, "EUR", scorer)
    before = {p.name: p.read_bytes() for p in (sample / PRS_SCORES_DIRNAME).glob("*.json")}
    african, as_read = ScoreBasis(against="afr"), ScoreBasis(as_read=True)
    assert african.against == "AFR" and ScoreBasis().is_default and not african.is_default

    assert module_prs.cached_score(sample, ids[0], african) is None               # nothing scored against it yet
    assert module_prs.cached_score(sample, ids[0], ScoreBasis(against="EUR")) is not None  # the person's own group
    assert module_prs.cached_score(sample, ids[0], as_read) is None
    module_prs.score_ids_cached(sample, ids[:1], "AFR", scorer, basis=african)
    module_prs.score_ids_cached(sample, ids[:1], "EUR", scorer, basis=as_read)
    assert module_prs.cached_score(sample, ids[0], african)["ancestry"] == "AFR"
    assert module_prs.cached_score(sample, ids[0], as_read)["ancestry"] == "EUR"
    assert {p.name: p.read_bytes() for p in (sample / PRS_SCORES_DIRNAME).glob("*.json")} == before
    calls = len(scorer.calls)
    module_prs.score_ids_cached(sample, ids[:1], "AFR", scorer, basis=african)    # cached in its own folder
    assert len(scorer.calls) == calls


def test_counting_only_listed_positions_reaches_the_scorer(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[bool] = []

    def scorer(normalized: Path, ids: list[str], ancestry: str, restore: bool = True) -> list[dict]:
        asked.append(restore)
        return [_scored(i) for i in ids]

    monkeypatch.setattr(module_prs, "just_prs_scorer", scorer)
    sample = _sample(tmp_path)
    module_prs.score_ids_cached(sample, _ids(1), "EUR")
    module_prs.score_ids_cached(sample, _ids(1), "EUR", basis=ScoreBasis(as_read=True))
    assert asked == [True, False]


@pytest.mark.parametrize("group", ["FIN", "European", "../x"])
def test_a_reference_group_there_is_none_of_is_refused(group: str) -> None:
    with pytest.raises(ValueError, match="no reference group"):
        ScoreBasis(against=group)
