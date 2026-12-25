"""V8 (RM17): a report's result against what a person says about themselves.

Three layers: the mapping file against the modules installed at test time; the comparison on run folders written
here (every outcome, the two counts kept apart, the sensitivity analysis); and a synthetic cohort annotated through
the real path (`validation.instance`, the worker, `run_annotation`) with planted disagreements that must be found.
"""

import gzip
import json
import random
from pathlib import Path

import polars as pl
import pytest

from just_dna_pipelines.annotation.resources import get_registered_modules_dir, get_workspace_root
from just_dna_pipelines.validation import cohorts
from just_dna_pipelines.validation import phenotype_concordance as v8
from just_dna_pipelines.validation.instance import Instance, RunRecord
from just_dna_pipelines.validation.phenotype_concordance import (
    AlleleCountResult,
    GenotypeResult,
    ModuleFiles,
    Person,
    SurveyAnswer,
    Trait,
    TraitTable,
    genotype_text,
    local_module_name,
    survey_answer,
)

SEED = 20261224
TABLE = v8.load_traits()


def _installed_modules_dir() -> Path | None:
    """The folder of modules installed where the tests run: the one in force, else the checkout's own."""
    wanted = set(TABLE.modules())
    for folder in (get_registered_modules_dir(), get_workspace_root() / "data" / "interim" / "registered_modules"):
        if folder.is_dir() and wanted & {p.name for p in folder.iterdir()}:
            return folder
    return None


# --- the mapping file against the installed modules -----------------------------------------------------------------


def test_the_mapping_file_names_each_trait_once_and_compares_like_with_like() -> None:
    ids = [t.id for t in TABLE.traits] + [n.id for n in TABLE.not_testable]
    assert len(ids) == len(set(ids)) and len(TABLE.traits) >= 3
    for trait in TABLE.traits:
        result = trait.result
        if isinstance(result, GenotypeResult):
            stated = {c for c in result.categories.values() if c is not None}
        elif isinstance(result, AlleleCountResult):
            stated = {result.met, result.unmet}
        else:
            stated = {result.below.category, result.above.category}
            assert result.below.value < result.above.value
        assert set(trait.survey) <= {cohort.survey_key for cohort, _ in cohorts.COHORTS.values()}, trait.id
        for key, survey in trait.survey.items():
            asked = set(survey.answers.values())
            # A category the survey states and the result never does could never agree. A cohort whose words cover
            # one end only (an Austrian heading naming brown hair, never red) may state fewer, never others.
            assert asked <= stated, f"{trait.id}/{key}: the survey states {sorted(asked)}, the result {sorted(stated)}"
            if key == "pgp_hms":
                assert asked == stated, f"{trait.id}: the survey states {sorted(asked)}, the result {sorted(stated)}"
        assert trait.rule.strip() and trait.limits.strip()


@pytest.mark.parametrize("trait", [t for t in TABLE.traits if not isinstance(t.result, v8.SampleQcResult)], ids=lambda t: t.id)
def test_each_trait_reads_rows_the_installed_module_really_has(trait: Trait) -> None:
    folder = _installed_modules_dir()
    module = local_module_name(trait.result.module)
    if folder is None or not (folder / module).is_dir():
        pytest.skip(f"{module} is not installed here")
    modules = ModuleFiles(folder)
    if isinstance(trait.result, GenotypeResult):
        site = modules.site(module, trait.result.rsid)
        assert site is not None, f"{module} places no row for {trait.result.rsid}"
        # Set equality: a genotype the module has a row for and the mapping leaves out would read as
        # "not in the trait's mapping" for everyone who carries it.
        assert set(trait.result.categories) == set(site["genotypes"]), (trait.id, site["genotypes"])
        assert all(modules.phenotype(module, trait.result.rsid, g) for g in site["genotypes"]), "each genotype has a report label"
        assert genotype_text([site["ref"], site["ref"]]) in trait.result.categories, "the reference genotype is mapped"
    else:
        lead = modules.table(module, "weights")
        for counted in trait.result.sites:
            site = modules.site(module, counted.rsid)
            assert site is not None, f"{module} places no row for {counted.rsid}"
            alts = lead.filter(pl.col("rsid") == counted.rsid)["alts"][0].to_list()
            assert counted.allele in alts and counted.allele != site["ref"], (counted.rsid, site["ref"], alts)
            # "Fewer than two copies" needs every count readable: 0, 1 and 2 copies each have a row.
            copies = {g.split("/").count(counted.allele) for g in site["genotypes"]}
            assert copies == {0, 1, 2}, (counted.rsid, site["genotypes"])


def test_the_registry_id_becomes_the_name_the_store_installs_under() -> None:
    assert local_module_name("just-dna-seq/lactose_tolerance") == "just_dna_seq__lactose_tolerance"
    assert local_module_name("local_module") == "local_module"
    assert TABLE.modules() == sorted(set(TABLE.modules())) and all("__" in m for m in TABLE.modules())


# --- the survey -----------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(("row", "category", "reason"), [
    ({"eye": "blue"}, "light", ""),
    ({"eye": "blue+gray"}, "light", ""),
    ({"eye": " brown "}, "dark", ""),
    ({"eye": "blue+brown"}, None, "survey answer names more than one compared category"),
    ({"eye": "blue+green"}, None, "survey answer outside the compared categories"),
    ({"eye": "Blau"}, None, "survey answer outside the compared categories"),
    ({"eye": ""}, None, "no survey answer"),
    ({"eye": "   "}, None, "no survey answer"),
    ({}, None, "no survey answer"),
    ({"eye": "", "eye_clinic": "brown"}, "dark", ""),
    ({"eye": "blue", "eye_clinic": "brown"}, "light", ""),
    ({"eye": "Blue"}, "light", ""),
    ({"eye": "BROWN+brown"}, "dark", ""),
])
def test_a_survey_answer_becomes_a_category_or_a_reason(row: dict, category: str | None, reason: str) -> None:
    survey = SurveyAnswer(columns=["eye", "eye_clinic"], separator="+", answers={"blue": "light", "gray": "light", "brown": "dark"})
    answer = survey_answer(survey, row)
    assert (answer.category, answer.reason) == (category, reason)


@pytest.mark.parametrize(("row", "category", "raw", "reason"), [
    ({"right": "blue", "left": "Blue"}, "light", "blue / Blue", ""),
    ({"right": "blue", "left": "grey"}, "light", "blue / grey", ""),
    ({"right": "blue", "left": "brown"}, None, "blue / brown", "survey answer names more than one compared category"),
    ({"right": "blue", "left": "same as the right one!"}, None, "blue / same as the right one!", "survey answer outside the compared categories"),
    ({"right": "brown", "left": ""}, "dark", "brown", ""),
    ({"right": "", "left": ""}, None, "", "no survey answer"),
])
def test_an_answer_read_from_every_question_needs_one_category_between_them(row: dict, category: str | None, raw: str, reason: str) -> None:
    """A right and a left eye: with `read: first` the left eye's brown beside a blue right eye was never seen."""
    survey = SurveyAnswer(columns=["right", "left"], read="all", answers={"blue": "light", "grey": "light", "brown": "dark"})
    answer = survey_answer(survey, row)
    assert (answer.category, answer.raw, answer.reason) == (category, raw, reason)
    if row == {"right": "blue", "left": "brown"}:
        assert survey_answer(survey.model_copy(update={"read": "first"}), row).category == "light", "what `first` would say"


def test_an_unticked_condition_is_its_own_category_never_an_empty_cell() -> None:
    """The lactose question: 0 is "answered, not ticked"; an empty cell is "never asked"."""
    survey = next(t for t in TABLE.traits if t.id == "lactase_persistence").survey["pgp_hms"]
    assert survey_answer(survey, {"dx_lactose_intolerance": "0"}).category == "not_reported"
    assert survey_answer(survey, {"dx_lactose_intolerance": ""}).category is None


# --- the comparison on run folders written here ----------------------------------------------------------------------

MODULE = "test_ns__traits"
SITES = {"rs1": ("2", 1000, "G", "A"), "rs2": ("16", 500, "C", "T"), "rs3": ("16", 600, "C", "T")}
ONE = Trait(id="one_site", title="t", rule="r", limits="l",
            survey={"pgp_hms": SurveyAnswer(columns=["q"], answers={"yes": "has", "no": "lacks"})},
            result=GenotypeResult(kind="genotype", module="test-ns/traits", rsid="rs1",
                                  categories={"A/A": "has", "A/G": None, "G/G": "lacks"}))
COUNT = Trait(id="two_sites", title="t", rule="r", limits="l",
              survey={"pgp_hms": SurveyAnswer(columns=["hair"], answers={"red": "red", "brown": "not_red"})},
              result=AlleleCountResult(kind="allele_count", module="test-ns/traits", at_least=2, met="red", unmet="not_red",
                                       sites=[{"rsid": "rs2", "allele": "T"}, {"rsid": "rs3", "allele": "T"}]))


def _write_module(modules_dir: Path) -> None:
    folder = modules_dir / MODULE
    folder.mkdir(parents=True)
    lead, notes = [], []
    for rsid, (chrom, start, ref, alt) in SITES.items():
        for genotype in ([ref, ref], sorted([ref, alt]), [alt, alt]):
            lead.append({"rsid": rsid, "chrom": chrom, "start": start, "ref": ref, "alts": [alt], "genotype": genotype})
            notes.append({"rsid": rsid, "genotype": "/".join(genotype), "phenotype": f"{rsid}: {genotype.count(alt)} {alt}"})
    pl.DataFrame(lead, schema_overrides={"start": pl.UInt32}).write_parquet(folder / "weights.parquet")
    pl.DataFrame(notes).write_parquet(folder / "annotations.parquet")


def _write_run(instance: Instance, sample: str, rows: dict[str, tuple[str, str]], unread: dict[str, str], success: bool = True) -> None:
    """A finished run's folder: `rows` are positions with a module row (rsid to genotype and evidence), `unread`
    positions without one and the engine's reason."""
    folder = instance.sample_dir(v8.USER, sample) / "modules"
    folder.mkdir(parents=True)
    out = [{"chrom": SITES[r][0], "start": SITES[r][1], "genotype": g.split("/"), "module": MODULE, "variant_key": r,
            "conclusion": f"conclusion for {r} {g}", "genotype_evidence": how} for r, (g, how) in rows.items()]
    # A position the file called with a genotype the module has no row for stays in the output without module columns.
    out.append({"chrom": "2", "start": 7777, "genotype": ["C", "T"], "module": None, "variant_key": None, "conclusion": None,
                "genotype_evidence": None})
    pl.DataFrame(out, schema_overrides={"start": pl.UInt32, "module": pl.String, "variant_key": pl.String,
                                        "conclusion": pl.String, "genotype_evidence": pl.String}).write_parquet(folder / f"{MODULE}_weights.parquet")
    pl.DataFrame([{"chrom": SITES[r][0], "start": SITES[r][1], "reason": why} for r, why in unread.items()],
                 schema={"chrom": pl.String, "start": pl.UInt32, "reason": pl.String}).write_parquet(folder / f"{MODULE}_unread_sites.parquet")
    record = RunRecord(sample=sample, user=v8.USER, vcf=f"{sample}.vcf.gz", success=success,
                       sample_output_dir=str(folder.parent), error=None if success else "ValueError: not a VCF")
    path = instance.record_path(v8.USER, sample)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(record.model_dump_json(), encoding="utf-8")


@pytest.fixture
def cohort(tmp_path: Path) -> tuple[Instance, list[Person]]:
    instance = Instance(work_dir=tmp_path / "work")
    _write_module(instance.modules_dir)
    vcfs = tmp_path / "vcfs"
    vcfs.mkdir()
    people = []
    #        sample  survey   hair      rs1 row / unread reason                      rs2, rs3
    plan = [("p01", "yes", "red", {"rs1": ("A/A", "called"), "rs2": ("C/T", "called"), "rs3": ("C/T", "called")}, {}),
            ("p02", "no", "brown", {"rs1": ("A/A", "called"), "rs2": ("C/T", "called")}, {"rs3": "restoration_off"}),
            ("p03", "no", "brown", {"rs1": ("G/G", "restored_hom_ref"), "rs2": ("C/C", "restored_hom_ref"), "rs3": ("C/C", "called")}, {}),
            ("p04", "yes", "red", {"rs1": ("G/G", "restored_hom_ref"), "rs2": ("T/T", "called")}, {"rs3": "quality_filtered"}),
            ("p05", "no", "red", {}, {"rs1": "restoration_off", "rs2": "restoration_off", "rs3": "no_nearby_call"}),
            ("p06", "yes", "brown", {}, {"rs1": "no_nearby_call", "rs2": "other_genotype", "rs3": "restoration_off"}),
            ("p07", "no", "brown", {}, {"rs1": "quality_filtered", "rs2": "quality_filtered", "rs3": "quality_filtered"}),
            ("p08", "yes", "", {"rs1": ("A/G", "called"), "rs2": ("C/C", "called"), "rs3": ("C/C", "called")}, {}),
            ("p09", "", "grey", {"rs1": ("A/A", "called"), "rs2": ("C/C", "called"), "rs3": ("C/C", "called")}, {})]
    for sample, answer, hair, rows, unread in plan:
        vcf = vcfs / f"{sample}.vcf.gz"
        vcf.write_bytes(b"")
        _write_run(instance, sample, rows, unread)
        people.append(Person(sample, {"q": answer, "hair": hair}, vcf))
    broken = vcfs / "p10.vcf.gz"
    broken.write_bytes(b"")
    _write_run(instance, "p10", {}, {}, success=False)
    people.append(Person("p10", {"q": "yes", "hair": "red"}, broken))
    not_run = vcfs / "p11.vcf.gz"
    not_run.write_bytes(b"")
    people.append(Person("p11", {"q": "yes", "hair": "red"}, not_run))
    people.append(Person("p12", {"q": "yes", "hair": "red"}, None))
    return instance, people


def _outcomes(result: dict) -> dict[str, tuple]:
    return {p["participant"]: (p["outcome"], p.get("evidence"), p.get("reason"), p.get("if_absent_reference")) for p in result["people"]}


def test_every_person_is_one_of_three_and_read_and_inferred_results_are_counted_apart(cohort) -> None:
    instance, people = cohort
    result = v8.compare_trait(ONE, people, instance, ModuleFiles(instance.modules_dir)).as_dict()
    got = _outcomes(result)
    assert got["p01"] == ("agrees", "read", None, None)
    assert got["p02"] == ("disagrees", "read", None, None)
    assert got["p03"] == ("agrees", "inferred", None, None)
    assert got["p04"] == ("disagrees", "inferred", None, None)
    assert got["p05"] == ("not_assessed", None, "position not read: restoration_off", "agrees")
    assert got["p06"] == ("not_assessed", None, "position not read: no_nearby_call", "disagrees")
    # A call the quality filter dropped is a record the file holds: never read as reference.
    assert got["p07"] == ("not_assessed", None, "position not read: quality_filtered", None)
    assert got["p08"] == ("not_assessed", None, "genotype A/G does not decide the trait", None)
    assert got["p09"] == ("not_assessed", None, "no survey answer", None)
    assert got["p10"] == ("not_assessed", None, "file not analysable", None)
    assert got["p11"] == ("not_assessed", None, "file not analysed yet", None)
    assert got["p12"] == ("not_assessed", None, "no file on disk", None)
    # The two numbers: of 10 people with a file and an answer, 4 got a result; an eleventh answered and has no file.
    assert (result["answered"], result["asked"], result["with_result"]) == (11, 10, 4)
    # Read results only in the headline tally; inferred ones in their own.
    assert (result["n"], result["agreeing"], result["disagreeing"]) == (2, 1, 1)
    assert (result["inferred"]["n"], result["inferred"]["agreeing"], result["inferred"]["disagreeing"]) == (2, 1, 1)
    assert result["unknown"] == len(people) - 4 == sum(result["not_assessed"].values())
    # The sensitivity analysis adds only the two positions the file has no record at.
    s = result["sensitivity"]
    assert (s["added"], s["n"], s["agreeing"], s["disagreeing"]) == (2, 6, 3, 3) and s["name"] == v8.SENSITIVITY_NAME
    # Every disagreement is listed with what a reader needs to judge it by hand.
    assert [(d["participant"], d["survey"], d["genotype"], d["evidence"]) for d in result["disagreements"]] == [
        ("p02", "no", "A/A", "read"), ("p04", "yes", "G/G", "inferred")]
    assert result["disagreements"][0]["report_text"] == "rs1: 2 A | conclusion for rs1 A/A"


@pytest.mark.parametrize(("label", "outcome"), [(None, "not_assessed"), ("GRCh38", "agrees")])
def test_a_file_whose_assembly_nobody_named_is_never_compared(cohort, label: str | None, outcome: str) -> None:
    """One Harvard file has no header and is on hg19; the app read it as GRCh38, and its three "results" (blood
    group, eye colour, sex) all disagreed with the survey, each read at another position than the trait's."""
    instance, people = cohort
    facet = instance.sample_dir(v8.USER, "p01") / v8.FACET_NAME
    facet.write_text(json.dumps({"assembly_label": label, "absence_means": "weak_reference"}), encoding="utf-8")
    result = v8.compare_trait(ONE, people, instance, ModuleFiles(instance.modules_dir)).as_dict()
    row = next(p for p in result["people"] if p["participant"] == "p01")
    assert row["outcome"] == outcome
    assert (row.get("reason") == v8.ASSEMBLY_UNNAMED) == (label is None)
    assert result["with_result"] == (3 if label is None else 4) and result["asked"] == 10


def test_copies_are_added_over_positions_and_fewer_needs_every_position_read(cohort) -> None:
    instance, people = cohort
    result = v8.compare_trait(COUNT, people, instance, ModuleFiles(instance.modules_dir)).as_dict()
    got = _outcomes(result)
    assert got["p01"] == ("agrees", "read", None, None)            # one copy at each of two positions: red
    assert got["p03"] == ("agrees", "inferred", None, None)        # no copy, one position inferred: not red
    assert got["p04"] == ("agrees", "read", None, None)            # two copies at one position decide, the other unread
    # One copy read and one position with no record: not decided by the app, "not red" under the assumption.
    assert got["p02"] == ("not_assessed", None, "position not read: restoration_off (1 of 2 positions)", "agrees")
    assert got["p05"][0] == "not_assessed" and got["p05"][3] == "disagrees"   # says red, all reference under the assumption
    # A position with a call of another genotype is not absent: the assumption does not apply.
    assert got["p06"][0] == "not_assessed" and got["p06"][3] is None
    assert got["p07"][3] is None and got["p09"][2] == "survey answer outside the compared categories"
    assert (result["n"], result["agreeing"], result["inferred"]["n"]) == (2, 2, 1)
    assert (result["sensitivity"]["added"], result["sensitivity"]["n"], result["sensitivity"]["agreeing"]) == (2, 5, 4)


def test_the_written_table_keeps_both_numbers_and_every_disagreement(cohort) -> None:
    instance, people = cohort
    results = [v8.compare_trait(t, people, instance, ModuleFiles(instance.modules_dir)).as_dict() for t in (ONE, COUNT)]
    text = v8.markdown(results, TraitTable(traits=[ONE, COUNT], not_testable=[{"id": "x", "why": "no module"}]), "# V8", [])
    assert "| one_site | 11 | 10 | 4 | 1 / 2 |" in text and "| two_sites |" in text
    assert "| one_site | 10 | 6 | 2 | 3 / 6 |" in text, "the sensitivity table has its own row"
    assert "| one_site | p02 | no | A/A | read |" in text and "position not read: restoration_off: 1" in text
    assert "- **x**: no module" in text


def test_a_published_result_names_no_participant_unless_asked_to(cohort) -> None:
    """Three Genome in a Bottle rows went into a committed table with their codes while the cohort's terms read
    "not yet checked": a person's row is written only when the caller says it may be."""
    instance, people = cohort
    full = [v8.compare_trait(t, people, instance, ModuleFiles(instance.modules_dir)).as_dict() for t in (ONE, COUNT)]
    bare = v8.without_people(full)
    codes = {p.participant for p in people}
    assert all("people" not in r for r in bare) and all("people" in r for r in full)
    assert not any(code in json.dumps(bare) for code in codes), "no participant code anywhere in what is published"
    assert [len(r["disagreements"]) for r in bare] == [len(r["disagreements"]) for r in full] == [2, 0]
    assert bare[0]["disagreements"][0] == {"survey": "no", "genotype": "A/A", "evidence": "read",
                                           "report_text": "rs1: 2 A | conclusion for rs1 A/A"}
    for key in ("answered", "asked", "with_result", "n", "agreeing", "disagreeing", "not_assessed", "sensitivity"):
        assert [r[key] for r in bare] == [r[key] for r in full]
    text = v8.markdown(bare, TraitTable(traits=[ONE, COUNT]), "# V8", [])
    assert "| one_site | not written | no | A/A | read |" in text and not any(code in text for code in codes)
    assert "| one_site | p02 | no | A/A | read |" in v8.markdown(full, TraitTable(traits=[ONE, COUNT]), "# V8", [])


def test_an_unknown_trait_is_refused_by_name(cohort) -> None:
    instance, people = cohort
    with pytest.raises(ValueError, match="unknown trait.*nonsense"):
        v8.compare_cohort(TABLE, people, instance, ["nonsense"])


def test_one_person_with_two_files_is_read_once_from_the_newest_on_disk(tmp_path: Path) -> None:
    vcfs = tmp_path / "vcfs"
    vcfs.mkdir()
    for name in ("old.vcf.gz", "new.vcf.gz", "only.vcf.gz"):
        (vcfs / name).write_bytes(b"")
    (tmp_path / "survey.tsv").write_text("participant_id\tq\nhuB\tyes\nhuA\tno\nhuC\tyes\n", encoding="utf-8")
    (tmp_path / "samples.tsv").write_text(
        "participant_id\tkeepweb_url\tupload_date\n"
        "huB\thttps://example.org/_/only.vcf.gz\t2016-01-01\n"
        "huA\thttps://example.org/_/new.vcf.gz\t2016-09-28\n"
        "huA\thttps://example.org/_/old.vcf.gz\t2016-05-09\n"
        "huA\thttps://example.org/_/never_downloaded.vcf.gz\t2017-01-01\n"
        "huD\thttps://example.org/_/missing.vcf.gz\t2016-01-01\n", encoding="utf-8")
    people = v8.load_cohort(tmp_path / "survey.tsv", tmp_path / "samples.tsv", vcfs)
    assert [(p.participant, p.vcf.name if p.vcf else None, p.survey.get("q")) for p in people] == [
        ("huA", "new.vcf.gz", "no"), ("huB", "only.vcf.gz", "yes"), ("huD", None, None)]
    assert [p.participant for p in v8.shard_of(people, "1/2")] == ["huA", "huD"]
    assert [p.participant for p in v8.shard_of(people, "2/2")] == ["huB"]
    with pytest.raises(ValueError, match="shard"):
        v8.shard_of(people, "3/2")


# --- a synthetic cohort through the real annotation path -------------------------------------------------------------

LACTASE = next(t for t in TABLE.traits if t.id == "lactase_persistence")
#: What a synthetic person's file holds at the lactase position: a called genotype, an explicit reference call
#: (as an all-sites file writes it), or no record (as a variant-only file leaves a reference genotype).
HELD = ("A/A", "A/G", "G/G called", "G/G absent")
GT = {"A/A": "1/1", "A/G": "0/1", "G/G called": "0/0"}


def _write_person_vcf(path: Path, held: str, site: dict, rng: random.Random) -> None:
    """A GRCh38 VCF of a few unrelated calls on chr2, with the lactase position as `held` says."""
    records = [(pos, rng.choice("ACGT"), "0/1") for pos in sorted(rng.sample(range(1_000_000, 100_000_000), 30))]
    lines = ["##fileformat=VCFv4.2", "##contig=<ID=chr2,length=242193529,assembly=GRCh38>",
             "##contig=<ID=chr1,length=248956422,assembly=GRCh38>",  # named: a file of no named assembly is never compared
             '##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">', "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tS"]
    body = [(pos, f"chr2\t{pos}\t.\tN\t{alt}\t50\tPASS\t.\tGT\t{gt}") for pos, alt, gt in records]
    if held in GT:
        alt = "." if held == "G/G called" else "A"
        body.append((site["start"], f"chr2\t{site['start']}\trs4988235\t{site['ref']}\t{alt}\t50\tPASS\t.\tGT\t{GT[held]}"))
    with gzip.open(path, "wt", encoding="utf-8") as handle:
        handle.write("\n".join(lines + [line for _, line in sorted(body)]) + "\n")


def test_a_synthetic_cohort_through_the_real_annotation_path_finds_the_planted_disagreements(tmp_path: Path) -> None:
    """Six people with simulated genotypes at rs4988235 and a survey written to agree with them, three answers then
    flipped. The files go through the instance's worker and `run_annotation`; the comparison must find exactly the
    flipped people, as disagreements where the position was read and in the sensitivity analysis where the file
    has no record."""
    installed = _installed_modules_dir()
    module = local_module_name(LACTASE.result.module)
    if installed is None or not (installed / module).is_dir():
        pytest.skip(f"{module} is not installed here")
    site = ModuleFiles(installed).site(module, LACTASE.result.rsid)
    rng = random.Random(SEED)
    data = tmp_path / "data"
    (data / "cohort").mkdir(parents=True)
    # Every way a file can hold the position at least once, the rest drawn; one broken file on top.
    held = list(HELD) + [rng.choice(HELD) for _ in range(2)]
    rng.shuffle(held)
    truth = {"A/A": "0", "A/G": "0", "G/G called": "1", "G/G absent": "1"}   # the rule: carriers do not report intolerance
    flipped = {i for i, h in enumerate(held) if h in ("A/A", "G/G absent")} | {held.index("G/G called")}
    survey, samples = ["participant_id\tdx_lactose_intolerance"], ["participant_id\tfile"]
    for i, h in enumerate(held):
        _write_person_vcf(data / "cohort" / f"S{i}.vcf.gz", h, site, rng)
        answer = truth[h] if i not in flipped else str(1 - int(truth[h]))
        survey.append(f"hu{i}\t{answer}")
        samples.append(f"hu{i}\tS{i}.vcf.gz")
    (data / "cohort" / "S9.vcf.gz").write_bytes(gzip.compress(b"this is not a VCF\n"))
    survey.append("hu9\t0")
    samples.append("hu9\tS9.vcf.gz")
    (data / "survey.tsv").write_text("\n".join(survey) + "\n", encoding="utf-8")
    (data / "samples.tsv").write_text("\n".join(samples) + "\n", encoding="utf-8")

    instance = Instance(work_dir=tmp_path / "work")
    assert module in instance.install_modules(installed)
    people = v8.load_cohort(data / "survey.tsv", data / "samples.tsv", data / "cohort")
    v8.run_cohort(people, instance, [module])
    result = v8.compare_cohort(TABLE, people, instance, ["lactase_persistence"])[0]
    rows = {p["participant"]: p for p in result["people"]}

    assert rows["hu9"]["outcome"] == "not_assessed" and rows["hu9"]["reason"] == "file not analysable", rows["hu9"]
    for i, h in enumerate(held):
        row = rows[f"hu{i}"]
        if h == "G/G absent":
            # A small variant-only file: the app does not infer the reference genotype, and says why.
            assert row["outcome"] == "not_assessed" and row["reason"].startswith("position not read: "), row
            assert row["if_absent_reference"] == ("disagrees" if i in flipped else "agrees"), row
        else:
            assert row["genotype"] == h.split(" ")[0] and row["evidence"] == "read", row
            assert row["outcome"] == ("disagrees" if i in flipped else "agrees"), row
            assert row["report_text"].startswith("Lactase: "), "the module's own label for the genotype"
    read = [i for i, h in enumerate(held) if h != "G/G absent"]
    absent = [i for i, h in enumerate(held) if h == "G/G absent"]
    assert (result["asked"], result["with_result"], result["n"]) == (len(held) + 1, len(read), len(read))
    assert result["disagreeing"] == len(flipped & set(read)) > 0 and result["inferred"]["n"] == 0
    assert sorted(d["participant"] for d in result["disagreements"]) == sorted(f"hu{i}" for i in flipped & set(read))
    s = result["sensitivity"]
    assert (s["added"], s["n"]) == (len(absent), len(held)) and s["disagreeing"] == len(flipped)
    # A second invocation annotates nobody again: every record is already there.
    before = {p.name: p.stat().st_mtime_ns for p in (tmp_path / "work" / "runs" / v8.USER).iterdir()}
    v8.run_cohort(people, instance, [module])
    assert {p.name: p.stat().st_mtime_ns for p in (tmp_path / "work" / "runs" / v8.USER).iterdir()} == before
    # The checkout's own module list was never written to: the instance keeps its own.
    assert instance.modules_yaml.exists() and str(instance.modules_dir) in instance.modules_yaml.read_text(encoding="utf-8")


# --- the cohorts -----------------------------------------------------------------------------------------------------


def _touch(folder: Path, *names: str) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for name in names:
        (folder / name).write_bytes(b"")


def test_a_cohort_takes_the_callset_named_after_the_person_and_never_a_gvcf(tmp_path: Path) -> None:
    _touch(tmp_path, "HG002.vcf.gz", "HG002.g.vcf.gz", "HG003_ensembl116.vcf.gz", "HG0031.vcf.gz", "hg004.deepvariant.vcf",
           "HG005.vcf.gz.tbi", "HG006.g.vcf.gz")
    files = cohorts.files_by_participant(tmp_path, ["HG002", "HG003", "HG004", "HG005", "HG006", "HG007"])
    assert {k: v.name if v else None for k, v in files.items()} == {
        "HG002": "HG002.vcf.gz", "HG003": "HG003_ensembl116.vcf.gz", "HG004": "hg004.deepvariant.vcf",
        "HG005": None, "HG006": None, "HG007": None}
    # A code that is the beginning of another's is not that person's file.
    assert cohorts.files_by_participant(tmp_path, ["HG0031"])["HG0031"].name == "HG0031.vcf.gz"
    assert cohorts.files_by_participant(tmp_path / "absent", ["HG002"]) == {"HG002": None}


def test_two_callsets_of_one_person_are_refused_until_a_samples_table_names_one(tmp_path: Path) -> None:
    _touch(tmp_path, "uk1.old.vcf.gz", "uk1.new.vcf.gz", "uk2.vcf.gz")
    with pytest.raises(ValueError, match="uk1 has 2 files.*--samples"):
        cohorts.files_by_participant(tmp_path, ["uk1", "uk2"])
    table = tmp_path / "samples.tsv"
    table.write_text("participant_id\tfile\nuk1\tuk1.new.vcf.gz\nuk2\tnot_there.vcf.gz\n", encoding="utf-8")
    files = cohorts.files_by_participant(tmp_path, ["uk1", "uk2", "uk3"], table)
    assert {k: v.name if v else None for k, v in files.items()} == {"uk1": "uk1.new.vcf.gz", "uk2": None, "uk3": None}


UK_LISTING = [
    {"hex_id": "ukB", "data": {"wgs": [{"run_accession": "ERR2"}], "phenotype": [[[
        {"question": "Sex", "answer": "Female"}, {"question": "Blood Type", "answer": "A-"},
        {"question": "Hair Colour", "answer": "Brown, a dark mid brown a little grey"},
        {"question": "Right Eye Colour", "answer": "Blue"}, {"question": "Left Eye Colour", "answer": "blue"}]]]}},
    {"hex_id": "ukA", "data": {"wgs": [], "phenotype": [None]}},
    {"hex_id": "ukC", "data": {"phenotype": [[[{"question": "Sex", "answer": "Male"}, {"question": "Blood Type", "answer": "Don't know"},
                                              {"question": "Hair Colour", "answer": "Black"}, {"question": "Height", "answer": None},
                                              {"question": "Right Eye Colour", "answer": "brown"},
                                              {"question": "Left Eye Colour", "answer": "same as the right one!"}]],
                                            [[{"question": "Sex", "answer": "Male"}]]]}},
]


def test_the_uk_listing_becomes_one_row_of_answers_per_participant(tmp_path: Path) -> None:
    listing = tmp_path / "all_participants.json"
    listing.write_text("\n".join(json.dumps(entry) for entry in UK_LISTING) + "\n\n", encoding="utf-8")
    _touch(tmp_path / "vcf", "ukB.vcf.gz", "ukB.g.vcf.gz", "ukC.ensembl116.vcf.gz")
    described, people = cohorts.load("pgp_uk", tmp_path)
    assert described.survey_key == "pgp_uk" and described.terms == cohorts.TERMS_NOT_CHECKED
    # Everyone in the listing is a person of the cohort, sorted; one without answers has none, not a guess.
    assert [(p.participant, p.vcf.name if p.vcf else None) for p in people] == [
        ("ukA", None), ("ukB", "ukB.vcf.gz"), ("ukC", "ukC.ensembl116.vcf.gz")]
    by = {p.participant: p.survey for p in people}
    assert by["ukA"] == {} and by["ukC"]["Sex"] == "Male" and "Height" not in by["ukC"]
    traits = {t.id: t for t in TABLE.traits}
    read = {(pid, tid): survey_answer(traits[tid].survey["pgp_uk"], by[pid]).category
            for pid in by for tid in ("sex", "abo_o_blood_group", "eye_colour_blue_brown", "red_hair")}
    assert read == {
        ("ukA", "sex"): None, ("ukA", "abo_o_blood_group"): None, ("ukA", "eye_colour_blue_brown"): None, ("ukA", "red_hair"): None,
        ("ukB", "sex"): "female", ("ukB", "abo_o_blood_group"): "non_O", ("ukB", "eye_colour_blue_brown"): "blue",
        # A sentence about one's hair is not interpreted: only an answer that is one listed word is read.
        ("ukB", "red_hair"): None,
        ("ukC", "sex"): "male", ("ukC", "abo_o_blood_group"): None, ("ukC", "eye_colour_blue_brown"): None, ("ukC", "red_hair"): "not_red"}
    assert survey_answer(traits["abo_o_blood_group"].survey["pgp_uk"], by["ukC"]).reason == "survey answer outside the compared categories"
    assert "lactase_persistence" in v8.not_asked(TABLE, "pgp_uk") and v8.not_asked(TABLE, "pgp_hms") == []


AUSTRIA_PAGE = """Unser Genom
PGA 1: Männlich, etwa 50 Jahre alt

Laktose-Toleranz: rs4988235(C;T) braune Augen wahrscheinlich
PGA2: Weiblich
Haarfarbe: rs1805007(C;C), rote Haare unwahrscheinlich
PGA21: Männlich, etwa 25 Jahre alt, braune Haare
PGA23: Männlich, ca. 25 Jahre alt, volles braunes Haar, keine bekannten Krankheiten oder Allergien, blaue Augen
PGA24: kein Geschlecht angegeben, rote Haare
Siehe PGA 1: Männlich ist hier kein Anfang einer Zeile
"""


def test_only_the_heading_line_of_an_austrian_person_is_their_own_answer(tmp_path: Path) -> None:
    rows = cohorts.genom_austria_answers(AUSTRIA_PAGE)
    assert {k: {q: a for q, a in v.items() if q != "heading"} for k, v in rows.items()} == {
        "PGA1": {"Geschlecht": "Männlich"},
        # The project's reading of a genome under a person's heading (eye and hair lines) is not the person's answer.
        "PGA2": {"Geschlecht": "Weiblich"},
        "PGA21": {"Geschlecht": "Männlich", "Haare": "braun"},
        "PGA23": {"Geschlecht": "Männlich", "Haare": "braun", "Augen": "blau"},
        "PGA24": {"Haare": "rot"}}
    assert rows["PGA1"]["heading"] == "Männlich, etwa 50 Jahre alt"
    (tmp_path / "unser-genom.txt").write_text(AUSTRIA_PAGE, encoding="utf-8")
    _touch(tmp_path / "vcf", "PGA1.vcf.gz", "PGA21_b37.vcf.gz", "PGA2.g.vcf.gz")
    described, people = cohorts.load("genom_austria", tmp_path)
    assert [(p.participant, p.vcf.name if p.vcf else None) for p in people] == [
        ("PGA1", "PGA1.vcf.gz"), ("PGA2", None), ("PGA21", "PGA21_b37.vcf.gz"), ("PGA23", None), ("PGA24", None)]
    traits = {t.id: t.survey[described.survey_key] for t in TABLE.traits if described.survey_key in t.survey}
    by = {p.participant: p.survey for p in people}
    assert survey_answer(traits["sex"], by["PGA2"]).category == "female"
    assert survey_answer(traits["red_hair"], by["PGA23"]).category == "not_red"
    assert survey_answer(traits["red_hair"], by["PGA24"]).category == "red"
    assert survey_answer(traits["eye_colour_blue_brown"], by["PGA23"]).category == "blue"
    assert survey_answer(traits["eye_colour_blue_brown"], by["PGA1"]).reason == "no survey answer"
    assert sorted(v8.not_asked(TABLE, "genom_austria")) == ["abo_o_blood_group", "lactase_persistence"]


def test_the_genome_in_a_bottle_people_are_read_with_their_harvard_survey_rows(tmp_path: Path) -> None:
    survey = tmp_path / "catalog" / "traits.tsv"
    survey.parent.mkdir()
    survey.write_text("participant_id\tsex_at_birth\thr_blood_type\tdx_lactose_intolerance\n"
                      "huAA53E0\t\tB+\t0\nhu38168C\tFemale\tO+\t\nhuFFFFFF\tMale\tA+\t1\n", encoding="utf-8")
    _touch(tmp_path / "giab_grch38", "HG002.vcf.gz", "HG002.g.vcf.gz", "HG007.vcf.gz", "HG001.vcf.gz")
    described, people = cohorts.load("giab", tmp_path)
    assert described.survey_key == "pgp_hms", "their answers are in the Harvard survey's own columns"
    # HG001 is not a participant of the project, and a Harvard participant who is not one of the six is not read.
    assert [p.participant for p in people] == sorted(cohorts.GIAB_PARTICIPANTS) == ["HG002", "HG003", "HG004", "HG005", "HG006", "HG007"]
    by = {p.participant: p for p in people}
    assert by["HG002"].vcf.name == "HG002.vcf.gz" and by["HG003"].vcf is None and by["HG003"].survey == {}
    traits = {t.id: t.survey["pgp_hms"] for t in TABLE.traits}
    assert survey_answer(traits["abo_o_blood_group"], by["HG002"].survey).category == "non_O"
    assert survey_answer(traits["lactase_persistence"], by["HG002"].survey).category == "not_reported"
    assert survey_answer(traits["sex"], by["HG002"].survey).reason == "no survey answer"
    assert survey_answer(traits["sex"], by["HG007"].survey).category == "female"


def test_an_unknown_cohort_and_a_cohort_without_its_paths_are_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="unknown cohort 'nowhere'.*pgp_uk"):
        cohorts.load("nowhere", tmp_path)
    with pytest.raises(ValueError, match="--data-dir or --survey"):
        cohorts.load("pgp_uk", None)


def test_a_new_cohort_runs_on_synthetic_genomes_and_its_table_names_what_it_was_not_asked(tmp_path: Path) -> None:
    """The UK cohort end to end without the app: three people, finished runs written here, compared by the UK
    survey's own questions. Cohort tables carry the cohort's name and terms, and the traits it was not asked."""
    listing = tmp_path / "all_participants.json"
    listing.write_text("\n".join(json.dumps(entry) for entry in UK_LISTING) + "\n", encoding="utf-8")
    _touch(tmp_path / "vcf", "ukB.vcf.gz", "ukC.vcf.gz")
    described, people = cohorts.load("pgp_uk", tmp_path)
    instance = Instance(work_dir=tmp_path / "work")
    _write_module(instance.modules_dir)
    _write_run(instance, "ukB", {"rs1": ("A/A", "called")}, {})
    _write_run(instance, "ukC", {"rs1": ("A/A", "called")}, {})
    eyes = Trait(id="eyes", title="t", rule="r", limits="l",
                 survey={"pgp_uk": TABLE.traits[2].survey["pgp_uk"], "pgp_hms": TABLE.traits[2].survey["pgp_hms"]},
                 result=GenotypeResult(kind="genotype", module="test-ns/traits", rsid="rs1",
                                       categories={"A/A": "brown", "A/G": None, "G/G": "blue"}))
    asked_elsewhere = ONE   # mapped for the Harvard survey only
    table = TraitTable(traits=[eyes, asked_elsewhere])
    results = v8.compare_cohort(table, people, instance, survey_key=described.survey_key)
    assert [r["module"] for r in results] == ["eyes"] and v8.not_asked(table, "pgp_uk") == ["one_site"]
    got = _outcomes(results[0])
    assert got["ukA"][:3] == ("not_assessed", None, "no survey answer"), "no answer is said before no file"
    assert (results[0]["answered"], results[0]["asked"], results[0]["with_result"]) == (1, 1, 1)
    assert got["ukB"][:2] == ("disagrees", "read")           # says blue (both eyes), the row says brown
    assert got["ukC"][2] == "survey answer outside the compared categories"
    text = v8.markdown(results, table, f"# V8: {described.title}", [], v8.not_asked(table, "pgp_uk"))
    assert "Personal Genome Project UK" in text and "no question for: one_site" in text
    assert "| eyes | ukB | Blue / blue | A/A | read |" in text
