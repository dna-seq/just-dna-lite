"""The run manifest beside each report (RM17; just-dna-curation's model reviewer, 2026-12-14)."""

import json
from pathlib import Path

import polars as pl
import pytest

from just_dna_pipelines.annotation import run_manifest
from just_dna_pipelines.annotation.module_prs import declared_scores, module_prs_view
from just_dna_pipelines.annotation.report_logic import _build_variant, apply_effect_bars
from just_dna_pipelines.annotation.run_manifest import build_run_manifest, run_manifest_path, write_run_manifest


def _row(rsid: str, genotype: list[str], *, size: float | None = 1.5, unit: str | None = "per copy of the effect allele",
         variant_key: str | None = None) -> dict:
    return {"rsid": rsid, "variant_key": variant_key or rsid, "gene": "G", "genotype": genotype, "module": "m",
            "weight": 0.0, "state": "significant", "direction": "risk", "effect_size": size, "effect_measure": "OR",
            "effect_allele": "T", "trait_efo_id": "MONDO_1", "effect_unit": unit, "phenotype": f"{rsid} result"}


def _section(variants: list[dict], uncovered: list[dict] | None = None) -> dict:
    apply_effect_bars(variants)
    return {"module_name": "m", "variants": variants, "uncovered": uncovered or []}


def test_each_shown_row_is_recorded_with_its_status_model_and_reason(tmp_path: Path) -> None:
    called = _build_variant(_row("rs1", ["C", "T"]), {})
    carrier = _build_variant(_row("rs2", ["C", "T"], unit=None), {})
    inferred = _build_variant(_row("rs3", ["C", "C"]), {})
    inferred["restored"] = True
    sizeless = _build_variant(_row("rs4", ["T", "T"], size=None), {})
    uncovered = {"chrom": "1", "start": 100, "rsids": ["rs5"], "gene": "G", "genotype": "A/G",
                 "module_genotypes": ["A/A", "G/G"]}
    report = tmp_path / "coronary_20261214_010155.html"
    manifest = build_run_manifest(
        report_path=report, sample_name="s",
        module_provenance=[{"name": "m", "version": "2.3.8", "digest": "sha256:ab", "source_url": "x",
                            "files_match": True, "coverage": {"sites": 9, "read": 4, "called": 3}}],
        registry_ids={"m": "ns/m@2.3.8"},
        sections=[_section([called, carrier, inferred, sizeless], [uncovered])],
    )
    assert manifest["modules"] == [{"name": "m", "registry_id": "ns/m@2.3.8", "version": "2.3.8",
                                    "digest": "sha256:ab", "source": "x", "files_match": True,
                                    "texts_version": None, "texts_digest": None, "texts_differ": None,
                                    "readme_sha256": None, "readme_matches": None,
                                    "coverage": {"sites": 9, "read": 4, "called": 3}}]
    by_rsid = {r["rsid"]: r for r in manifest["rows"]}
    # Every shown row and every uncovered call, nothing else.
    assert set(by_rsid) == {"rs1", "rs2", "rs3", "rs4", "rs5"}
    assert [by_rsid[k]["call_status"] for k in ("rs1", "rs3", "rs5")] == ["called", "inferred", "uncovered"]
    assert by_rsid["rs1"]["effect"]["model"] == "per_copy" and by_rsid["rs1"]["effect"]["missing"] is None
    assert by_rsid["rs2"]["effect"] == {"model": "as_reported", "text": "study figure: 1.5× the odds", "offset": None,
                                        "tone": None, "unit": None,
                                        "missing": "the structured study unit (effect_unit) is missing or does not say per copy",
                                        "study": "dot", "study_value": "1.5"}
    # An inferred genotype has its bar too (Anton, 2026-12-24), recorded as standing on an inference.
    assert by_rsid["rs3"]["effect"]["model"] == "per_copy" and by_rsid["rs3"]["effect"]["inferred"] is True
    assert by_rsid["rs3"]["effect"]["missing"] is None and by_rsid["rs1"]["effect"]["inferred"] is False
    assert by_rsid["rs4"]["effect"]["model"] is None and by_rsid["rs4"]["effect"]["missing"] == "no effect size"
    assert by_rsid["rs1"]["variant_key"] == "rs1" and by_rsid["rs1"]["result"] == "rs1 result"
    path = write_run_manifest(manifest, report)
    assert path == tmp_path / "coronary_20261214_010155.manifest.json" == run_manifest_path(report)
    assert json.loads(path.read_text(encoding="utf-8"))["rows"] == json.loads(json.dumps(manifest["rows"]))
    assert not list(tmp_path.glob("*.tmp"))


def test_a_modules_own_scores_are_recorded_as_its_section_showed_them(tmp_path: Path) -> None:
    pgs = pl.DataFrame({"pgs_id": ["PGS000018", "PGS003725", "PGS000999"],
                        "trait_efo_id": ["MONDO_0005010"] * 3, "training_ancestry": ["EUR", "multi", "EUR"],
                        "match_rate_floor": [0.5] * 3, "research_tier": ["research_only"] * 3})
    scored = [
        {"pgs_id": "PGS000018", "percentile": 43.2, "match_rate": 0.99, "variants_matched": 99, "variants_total": 100,
         "reference_panel_ancestry": "EUR", "trait_reported": "Coronary artery disease", "curation_status": "resolved",
         "higher_percentile_means": "Higher risk of coronary artery disease"},
        {"pgs_id": "PGS003725", "percentile": 60.0, "match_rate": 0.4, "variants_matched": 40, "variants_total": 100,
         "reference_panel_ancestry": "EUR", "trait_reported": "CAD", "curation_status": "in_review",
         "higher_percentile_means": "x"},
    ]
    section = {"module_name": "coronary", "variants": [],
               "pgs_scores": module_prs_view(declared_scores(pgs), scored, "AFR")}
    manifest = build_run_manifest(report_path=tmp_path / "r.html", sample_name="s", module_provenance=[],
                                  registry_ids={}, sections=[section, _section([])])
    by_id = {s["pgs_id"]: s for s in manifest["polygenic_scores"]}
    assert list(by_id) == ["PGS000018", "PGS003725", "PGS000999"]          # every declared score, file order
    assert {s["module"] for s in by_id.values()} == {"coronary"}
    assert (by_id["PGS000018"]["status"], by_id["PGS000018"]["percentile"]) == ("assessed", "43")
    assert by_id["PGS000018"]["higher_means"] == "Higher risk of coronary artery disease"
    assert by_id["PGS000018"]["ancestry_mismatch"] is True                   # trained in EUR, reader AFR
    assert (by_id["PGS003725"]["status"], by_id["PGS003725"]["percentile"]) == ("not_assessed", None)
    assert (by_id["PGS003725"]["match_rate"], by_id["PGS003725"]["match_rate_floor"]) == (0.4, 0.5)
    assert by_id["PGS003725"]["higher_means"] is None                        # in review: no direction recorded
    assert by_id["PGS000999"]["reason"] == "not scored for this file" and by_id["PGS000999"]["match_rate"] is None
    assert by_id["PGS000999"]["research_tier"] == "research_only"
    assert manifest["rows"] == []


def _git(tmp_path: Path, *, packed: bool) -> Path:
    git = tmp_path / ".git"
    (git / "refs" / "heads").mkdir(parents=True)
    (git / "HEAD").write_text("ref: refs/heads/main\n")
    sha = "a" * 40
    if packed:
        (git / "packed-refs").write_text(f"# pack-refs with: peeled\n{sha} refs/heads/main\n")
    else:
        (git / "refs" / "heads" / "main").write_text(sha + "\n")
    return git


@pytest.mark.parametrize("packed", [False, True], ids=["loose", "packed"])
def test_the_report_code_commit_is_read_from_the_checkout(tmp_path: Path, packed: bool) -> None:
    _git(tmp_path, packed=packed)
    assert run_manifest._checkout_commit(tmp_path) == "a" * 40


def test_a_worktree_reads_its_branch_through_the_common_directory(tmp_path: Path) -> None:
    main = tmp_path / "main"
    common = _git(main, packed=False)
    wt_git = common / "worktrees" / "wt"
    wt_git.mkdir(parents=True)
    (wt_git / "HEAD").write_text("ref: refs/heads/main\n")
    (wt_git / "commondir").write_text("../..\n")
    worktree = tmp_path / "wt"
    worktree.mkdir()
    (worktree / ".git").write_text(f"gitdir: {wt_git}\n")
    assert run_manifest._checkout_commit(worktree) == "a" * 40


def test_no_checkout_means_no_commit(tmp_path: Path) -> None:
    assert run_manifest._checkout_commit(tmp_path) is None
    assert run_manifest._checkout_commit(None) is None


def test_the_commit_is_the_checkout_the_code_runs_from_not_the_workspace_root(tmp_path: Path, monkeypatch) -> None:
    """A worktree's renders were recorded under the main clone's commit, since `$JUST_DNA_PIPELINES_ROOT` named the
    main clone (2026-12-22). The checkout is found above the running code's own file."""
    code = tmp_path / "wt" / "pkg" / "src" / "module.py"
    code.parent.mkdir(parents=True)
    code.write_text("")
    _git(tmp_path / "wt", packed=False)
    assert run_manifest._code_checkout(code) == tmp_path / "wt"
    monkeypatch.setenv("JUST_DNA_PIPELINES_ROOT", str(tmp_path / "elsewhere"))
    here = run_manifest._code_checkout()
    assert here is not None and Path(run_manifest.__file__).resolve().is_relative_to(here)


def test_how_common_each_table_s_condition_is_is_recorded_only_for_a_module_that_says_it(tmp_path: Path) -> None:
    group = lambda title, c: {"title": title, "variants": [], "commonness": c}  # noqa: E731
    told = {"found": True, "section": "Hip", "common": "12 in 100", "population": "Canada", "source": "", "pmids": ["1"]}
    row = _build_variant({"rsid": "rs1", "gene": "G", "genotype": ["A", "G"], "module": "m", "weight": 0.0}, {})
    with_table = {**_section([row]), "groups": [group("Hip", told), group("Knee", {"found": False})]}
    without = {**_section([row]), "groups": [group("Hip", None)]}
    assert run_manifest._label_records("m", with_table, "commonness") == [
        {"module": "m", "table": "Hip", **told}, {"module": "m", "table": "Knee", "found": False}]
    assert run_manifest._label_records("m", without, "commonness") == []
