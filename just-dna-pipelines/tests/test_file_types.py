"""V9's comparison (RM17): three runs of one person, read from run folders written here."""

import json
from pathlib import Path

import polars as pl
import pytest

from just_dna_pipelines.validation import file_types as v9
from just_dna_pipelines.validation.instance import Instance, RunRecord

MODULE = "ns__traits"
GENES = "ns__genes"


def _write_run(instance: Instance, person: str, form: str, rows: dict[int, tuple[str, str]], genes: dict[str, tuple[str, str]],
               scores: list[dict], success: bool = True) -> None:
    sample = v9.sample_name(person, form)
    folder = instance.sample_dir(v9.USER, sample)
    (folder / "modules").mkdir(parents=True)
    (folder / "reports").mkdir()
    out = [{"chrom": "1", "start": start, "genotype": g.split("/"), "module": MODULE, "genotype_evidence": how} for start, (g, how) in rows.items()]
    out.append({"chrom": "1", "start": 999, "genotype": ["A", "C"], "module": None, "genotype_evidence": None})
    pl.DataFrame(out, schema_overrides={"start": pl.UInt32, "module": pl.String, "genotype_evidence": pl.String}).write_parquet(
        folder / "modules" / f"{MODULE}_weights.parquet")
    pl.DataFrame([{"gene": g, "status": s, "phenotype": p} for g, (s, p) in genes.items()],
                 schema={"gene": pl.String, "status": pl.String, "phenotype": pl.String}).write_parquet(folder / "modules" / f"{GENES}_phenotypes.parquet")
    (folder / "reports" / "report.manifest.json").write_text(json.dumps({"polygenic_scores": scores}), encoding="utf-8")
    (folder / "user_vcf_facet.json").write_text(json.dumps({"assembly_label": "GRCh38", "callset_type": form, "absence_means": "unknown"}), encoding="utf-8")
    (folder / "modules" / "manifest.json").write_text(json.dumps({"modules": [
        {"module": MODULE, "coverage": {"sites": 6, "read": len(rows), "called": sum(h == "called" for _, h in rows.values())}},
        {"module": GENES, "coverage": None}]}), encoding="utf-8")
    path = instance.record_path(v9.USER, sample)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(RunRecord(sample=sample, user=v9.USER, vcf=f"{sample}.vcf.gz", success=success, sample_output_dir=str(folder),
                              error=None if success else "boom").model_dump_json(), encoding="utf-8")


def _score(pgs_id: str, rate: float, percentile: str | None, module: str | None = None) -> dict:
    return {"pgs_id": pgs_id, "module": module, "status": "assessed" if percentile else "not_assessed", "match_rate": rate,
            "percentile": percentile, "reason": None if percentile else "match rate under the floor"}


@pytest.fixture
def three_runs(tmp_path: Path) -> Instance:
    instance = Instance(work_dir=tmp_path / "work")
    # genome: 4 positions (one inferred). exome: 2 of them, one stating another genotype. chip: 3, one of them
    # a reference genotype the genome only inferred, one the genome does not have at all.
    _write_run(instance, "P", "genome", {10: ("A/G", "called"), 20: ("C/C", "restored_hom_ref"), 30: ("T/T", "called"), 40: ("A/A", "called")},
               {"CYP2C19": ("called", "normal"), "APOE": ("called", "e3/e3")}, [_score("PGS000001", 0.99, "41"), _score("PGS000018", 0.97, "12", MODULE)])
    _write_run(instance, "P", "exome", {10: ("A/G", "called"), 30: ("C/T", "called")},
               {"CYP2C19": ("not_assessable", ""), "APOE": ("called", "e3/e3")}, [_score("PGS000001", 0.02, None), _score("PGS000018", 0.01, None, MODULE)])
    _write_run(instance, "P", "chip", {10: ("A/G", "called"), 20: ("C/C", "called"), 50: ("G/G", "called")},
               {"APOE": ("called", "e3/e3")}, [_score("PGS000001", 0.61, "44")])
    return instance


def test_positions_two_files_both_read_are_compared_and_what_a_file_lacks_is_counted(three_runs: Instance) -> None:
    person = v9.compare_person("P", three_runs, [MODULE, GENES])
    assert [m["module"] for m in person["modules"]] == [MODULE]
    module = person["modules"][0]
    assert module["read"] == {"genome": 4, "exome": 2, "chip": 3} and module["inferred"] == {"genome": 1, "exome": 0, "chip": 0}
    pairs = {p["pair"]: p for p in module["pairs"]}
    ge, gc, ec = pairs["genome against exome"], pairs["genome against chip"], pairs["exome against chip"]
    # Both read positions 10 and 30; at 30 the two files state another genotype, which is the finding.
    assert (ge["n"], ge["agreeing"], ge["disagreeing"]) == (2, 1, 1)
    assert ge["disagreements"] == [{"chrom": "1", "start": 30, "genome": ["T/T", "called"], "exome": ["C/T", "called"]}]
    assert (ge["only_genome"], ge["only_exome"]) == (2, 0)
    # An inferred reference genotype and the chip's called one are the same result.
    assert (gc["n"], gc["agreeing"], gc["disagreeing"], gc["only_genome"], gc["only_chip"]) == (2, 2, 0, 2, 1)
    assert (ec["n"], ec["agreeing"], ec["only_exome"], ec["only_chip"]) == (1, 1, 1, 2)
    # A row the position join kept without a module is not a position the module read.
    assert all(999 not in [d["start"] for d in p["disagreements"]] for p in module["pairs"])


def test_gene_calls_scores_and_the_runs_are_reported_per_file(three_runs: Instance) -> None:
    person = v9.compare_person("P", three_runs, [MODULE, GENES])
    calls = person["gene_calls"][0]["calls"]
    assert calls["genome"]["CYP2C19"] == ["called", "normal"] and calls["exome"]["CYP2C19"] == ["not_assessable", ""]
    assert "CYP2C19" not in calls["chip"]
    scores = {(s["pgs_id"], s["declared_by"]): s for s in person["scores"]}
    assert scores[("PGS000001", "requested")]["genome"]["percentile"] == "41"
    assert scores[("PGS000001", "requested")]["exome"] == {"status": "not_assessed", "match_rate": 0.02, "percentile": None,
                                                           "reason": "match rate under the floor"}
    assert scores[("PGS000018", MODULE)]["chip"] is None, "a score a file's report does not list is absent, not zero"
    assert person["runs"]["chip"]["coverage"] == {"sites": 6, "read": 3, "called": 3}
    text = v9.markdown([person], {}, "# V9")
    assert f"| {MODULE} | 4 | 2 | 3 | 2 | 1 | 2 | 0 | 1 | 0 |" in text
    assert '"start": 30' in text and "| P | PGS000018 | ns__traits | 0.970, percentile 12 | 0.010, no percentile (match rate under the floor) | not in the report |" in text
    assert "| P | ns__genes | CYP2C19 | called normal | not_assessable | no call |" in text


def test_scores_the_run_was_asked_for_are_read_and_a_percentile_s_move_is_measured(three_runs: Instance) -> None:
    """The run manifest lists the modules' scores only: the first real run reported "20 requested scores" and
    showed none of them. They are in the rows the report scored, kept beside the sample."""
    asked = {"genome": [("PGS000010", 1.0, 61.39), ("PGS000012", 1.0, None)], "exome": [("PGS000010", 1.0, 3.57), ("PGS000012", 0.999, None)],
             "chip": [("PGS000010", 1.0, 61.39)]}
    for form, rows in asked.items():
        folder = three_runs.sample_dir(v9.USER, v9.sample_name("P", form))
        (folder / v9.REQUESTED_PRS_FILENAME).write_text(json.dumps({"rows": [
            {"pgs_id": pgs_id, "match_rate": rate, "percentile": percentile, "percentile_caveat": "" if percentile else "no reference distribution"}
            for pgs_id, rate, percentile in rows]}), encoding="utf-8")
    person = v9.compare_person("P", three_runs, [MODULE, GENES])
    scores = {(s["pgs_id"], s["declared_by"]): s for s in person["scores"]}
    assert scores[("PGS000010", "requested")]["genome"] == {"status": "assessed", "match_rate": 1.0, "percentile": "61", "reason": None}
    assert scores[("PGS000010", "requested")]["exome"]["percentile"] == "4"
    assert scores[("PGS000012", "requested")]["exome"] == {"status": "not_assessed", "match_rate": 0.999, "percentile": None,
                                                           "reason": "no reference distribution"}
    assert scores[("PGS000012", "requested")]["chip"] is None
    # A score asked for replaces nothing a module declared, and the fixture's manifest rows are still there.
    assert ("PGS000018", MODULE) in scores
    shifts = {s["pair"]: s for s in v9.percentile_shifts([person])}
    # Same match rate, 57 points apart: the exome's percentile is not the genome's.
    assert shifts["genome against exome"] == {"pair": "genome against exome", "n": 1, "median": 57.0, "largest": 57.0, "over_10": 1}
    assert (shifts["genome against chip"]["n"], shifts["genome against chip"]["median"], shifts["genome against chip"]["largest"]) == (2, 1.5, 3.0)
    assert shifts["exome against chip"]["over_10"] == 1
    assert "| genome against exome | 1 | 57.0 | 57.0 | 1 |" in v9.markdown([person], {}, "# V9")


def test_a_file_that_was_not_analysed_is_never_compared_as_empty(tmp_path: Path) -> None:
    instance = Instance(work_dir=tmp_path / "work")
    _write_run(instance, "P", "genome", {10: ("A/G", "called")}, {}, [])
    _write_run(instance, "P", "exome", {10: ("A/G", "called")}, {}, [], success=False)
    person = v9.compare_person("P", instance, [MODULE])
    assert person["runs"]["exome"] == {"analysed": False, "error": "boom"} and person["runs"]["chip"]["error"] == "not run"
    module = person["modules"][0]
    assert module["read"] == {"genome": 1, "exome": None, "chip": None}
    assert all(p["n"] == 0 and p["unknown"] == 1 for p in module["pairs"])
    assert "module not read in the exome run" in module["pairs"][0]["not_assessed"]


def test_people_are_found_by_their_truth_files(tmp_path: Path) -> None:
    truth, exomes = tmp_path / "truth", tmp_path / "exomes"
    truth.mkdir()
    exomes.mkdir()
    for name in ("HG001_GRCh38_1_22_v4.2.1_benchmark.vcf.gz", "HG001_GRCh38_1_22_v4.2.1_benchmark.bed",
                 "HG002_GRCh38_1_22_v4.2.1_benchmark.vcf.gz", "HG002_GRCh38_1_22_v4.2.1_benchmark_noinconsistent.bed",
                 "HG003_GRCh38_1_22_v4.2.1_benchmark.vcf.gz"):
        (truth / name).write_bytes(b"")
    for name in ("HG001.novaseq.wes-idt.100x.gatk4.grch38.vcf.gz", "HG001.novaseq.wes-idt.100x.deepvariant-v1.0.grch38.vcf.gz"):
        (exomes / name).write_bytes(b"")
    people = v9.discover_people(truth, exomes)
    # HG003 has no confident-regions BED: without it no reference genotype can be stated, so it is left out.
    assert [(p.name, p.confident_bed.name.endswith(".bed"), p.real_exome.name if p.real_exome else None) for p in people] == [
        ("HG001", True, "HG001.novaseq.wes-idt.100x.deepvariant-v1.0.grch38.vcf.gz"), ("HG002", True, None)]
